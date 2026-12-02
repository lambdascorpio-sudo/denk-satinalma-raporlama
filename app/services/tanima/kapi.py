"""K9 — güvenlik kapısı (Tur 14G). Yapay zekâ / model YOK.

Önce dene (ve Uygula) anında dosyanın eşlenmiş ölçüleri, AYNI PROFİLİN önceki başarılı (gerçek, hatasız) yüklemesiyle
karşılaştırılır: ortalama birim fiyat, ortalama miktar, toplam tutar, kalem sayısı. Oran eşiği (`ORAN_ESIGI`, ×10 ya da
1/10) aşılırsa ya da kontrol toplamı (dosyanın toplam satırı) kayıtların toplamıyla tutmuyorsa UYARI. KESİN eşleme bile
bu kapıdan geçer. Uyarı varken gerçek uygulama gerekçe ister (router: boşsa 400; gerekçe yönetim denetim kaydına).

"Aynı profil" = aynı veri türünde aynı kayıtlı eşleme (K2 profil = `import_templates`, `sablon_id`) ile yapılmış önceki
gerçek yükleme. Profil yoksa karşılaştırma yoktur ("karşılaştırılacak önceki yükleme yok"); kontrol toplamı yine bakılır.
Ölçüler yalnız profilli gerçek uygulamada `import_runs.esleme` JSON'una (`sablon_id`, `kapi_olculeri`) yazılır — yeni
sütun yok; profilsiz yüklemenin kaydı değişmez; bu sürümden önceki yüklemelerin ölçüsü olmadığından karşılaştırılamaz."""
from __future__ import annotations

import json
from collections import defaultdict
from statistics import median
from typing import Any, Dict, Iterable, List, Optional

from app.services.tanima.profil import ornek_satirlar, profil_cikar, sayi, tarih as _tarih
from app.services.tanima import kisit as _kisit
from app.services.importer import _norm_words, veri_turu
from app.services.kimlik import numara_anahtari

ORAN_ESIGI = 10.0

OLCULER = (  # anahtar, etiket, alan adayları (veri türüne göre ilk eşlenen)
    ("ort_birim_fiyat", "ortalama birim fiyat", ("unit_price", "price")),
    ("ort_miktar", "ortalama miktar", ("quantity",)),
    ("toplam_tutar", "toplam tutar", ("amount_excl_tax", "amount_incl_tax", "balance")),
    ("kalem", "kalem sayısı", ()),
)
ETIKET = {k: e for k, e, _ in OLCULER}
YOK_METNI = "Karşılaştırılacak önceki yükleme yok"


def _sutun(mapping: Dict[str, Any], alanlar) -> Optional[int]:
    for a in alanlar:
        c = (mapping or {}).get(a)
        if isinstance(c, int) and not isinstance(c, bool):
            return c
    return None


def olculer(rows: Iterable[List[Any]], mapping: Dict[str, Any]) -> Dict[str, Any]:
    """Eşlenmiş sütunlardan ölçüler. Eşlenmemiş ölçü None ('veri yok', 0 değil). kalem = eşlenmiş sütunlardan en az
    biri dolu satır sayısı."""
    eslenen = sorted({c for c in (mapping or {}).values() if isinstance(c, int) and not isinstance(c, bool)})
    cols = {k: _sutun(mapping, alanlar) for k, _, alanlar in OLCULER if alanlar}
    top = {k: 0.0 for k in cols}
    say = {k: 0 for k in cols}
    kalem = 0
    for r in rows:
        if not any(c < len(r) and r[c] is not None and str(r[c]).strip() != "" for c in eslenen):
            continue
        kalem += 1
        for k, c in cols.items():
            if c is None or c >= len(r):
                continue
            x = sayi(r[c])
            if x is not None:
                top[k] += x
                say[k] += 1
    out: Dict[str, Any] = {"kalem": kalem}
    for k in cols:
        if cols[k] is None or not say[k]:
            out[k] = None
        elif k == "toplam_tutar":
            out[k] = round(top[k], 2)
        else:
            out[k] = round(top[k] / say[k], 6)
    return out


# ─── Tur 17A K2: satır düzeyi denetim (profil gerekmez) ───────────────────────────────────────────────────────────
# Ortalama/toplam karşılaştırması miktar ↔ birim fiyat yer değişimini göremez (ortalamalar birbirine yakın olabilir;
# profil yoksa hiç çalışmaz). İki satır düzeyi denetim eklenir — ikisi de tanıma kısıtlarını (kisit.py / atama.py)
# YENİDEN KULLANIR:
# 1) Tutarlılık: miktar × birim fiyat ≈ tutar (kisit.yakin: ±%1, en az 0,02 mutlak pay). KDV dahil tutar yalnız
#    eşlenmişse (hariç eşlenmemiş) kisit.KDV_CARPANLARI ile de sınanır. İskonto/yuvarlama satırı tutarsız sayılır ama
#    kapı ancak tutarsız satır oranı TUTARSIZ_ESIGI'ni (%10 = 1 − kisit.ESIK) aşınca uyarır: tanıma da çarpım
#    ilişkisini satırların ≥%90'ında arar; aynı eşik. Tutar eşlenmemişse "yapılamadı" (sessiz geçmez).
# 2) Rol: çarpım değişmeli olduğundan (m × f = f × m) SAF yer değişimini 1) yakalayamaz. Hangi sütunun miktar olduğu
#    tanımanın KESİN kısıtıyla sınanır: gelen miktar ≤ miktar (kisit.gelen_miktar_iliskileri). Kısıt yalnız birim fiyat
#    olarak eşlenen sütunda tutuyorsa uyarı. Tanımanın ikinci sezgisi (tamsayı oranı, atama._yonlendir) KAPIDA
#    KULLANILMAZ: küsuratlı miktar (kg/lt) + yuvarlak fiyat dosyası, yer değiştirmiş dosyayla aynı görünür → yanlış
#    alarm (17A ek ölçümü). Kısıt kurulamazsa rol denetimi "yapılamadı" der (sessiz geçmez).
TUTARSIZ_ESIGI = round(1 - _kisit.ESIK, 4)
ASGARI_SATIR = 5                     # kisit: çarpım ilişkisi en az 5 ortak satırla sınanır


def satir_denetimi(headers: List[Any], rows: List[List[Any]], mapping: Dict[str, Any],
                   gecmis: Optional[Dict[str, float]] = None) -> Optional[Dict[str, Any]]:
    """Miktar VE birim fiyat eşlenmişse {tutarlilik: {durum, n, tutarsiz, oran, esik, metin}, rol: {durum, metin} |
    None, fiyat_kararliligi: {...}, fiyat_gecmisi: {...}, uyarilar: [...]} — durum: tamam | uyari | yapilamadi.
    İkisinden biri eşlenmemişse None (denetim bu dosyaya uygulanmaz: talep/teklif/cari ya da miktarsız döküm).
    17E: `gecmis` = {ürün anahtarı: DB'deki ortanca birim fiyat} (`gecmis_fiyatlar`); None → geçmiş denetimi yapılamadı."""
    m = mapping or {}
    q, p = _sutun(m, ("quantity",)), _sutun(m, ("unit_price",))
    if q is None or p is None or q == p:
        return None
    th, td = _sutun(m, ("amount_excl_tax",)), _sutun(m, ("amount_incl_tax",))
    t = th if th is not None else td
    uyarilar: List[Dict[str, Any]] = []
    if t is None:
        tut = {"durum": "yapilamadi", "n": 0, "tutarsiz": None, "oran": None, "esik": TUTARSIZ_ESIGI,
               "metin": "Satır tutarlılığı (miktar × birim fiyat ≈ tutar) yapılamadı: tutar sütunu eşlenmemiş"}
    else:
        carpanlar = (1.0,) if th is not None else _kisit.KDV_CARPANLARI
        n = tutarsiz = 0
        for r in rows:
            if max(q, p, t) >= len(r):
                continue
            x, y, z = sayi(r[q]), sayi(r[p]), sayi(r[t])
            if not x or not y or not z:              # boş / sıfır satır sınanmaz (kisit ile aynı)
                continue
            n += 1
            if not any(_kisit.yakin(x * y * k, z) for k in carpanlar):
                tutarsiz += 1
        if n < ASGARI_SATIR:
            tut = {"durum": "yapilamadi", "n": n, "tutarsiz": tutarsiz, "oran": None, "esik": TUTARSIZ_ESIGI,
                   "metin": f"Satır tutarlılığı yapılamadı: miktar, birim fiyat ve tutarı dolu satır {n} "
                            f"(en az {ASGARI_SATIR})"}
        else:
            oran = round(tutarsiz / n, 4)
            uyari = oran > TUTARSIZ_ESIGI
            tut = {"durum": "uyari" if uyari else "tamam", "n": n, "tutarsiz": tutarsiz, "oran": oran,
                   "esik": TUTARSIZ_ESIGI,
                   "metin": (f"{_sayi_metni(tutarsiz)}/{_sayi_metni(n)} satırda miktar × birim fiyat tutarı tutmuyor "
                             f"(%{_sayi_metni(round(100 * oran, 1))}; eşik %{_sayi_metni(round(100 * TUTARSIZ_ESIGI))}"
                             f", satır başı ±%1) — miktar, birim fiyat ya da tutar yanlış sütuna eşlenmiş olabilir")
                   if uyari else f"Miktar × birim fiyat ≈ tutar: {_sayi_metni(n - tutarsiz)}/{_sayi_metni(n)} satır"}
            if uyari:
                uyarilar.append({"olcu": "satir_tutarlilik", "onceki": None, "simdi": tutarsiz, "oran": oran,
                                 "metin": tut["metin"]})
    rol = None
    ornek = ornek_satirlar(list(rows))
    if len(ornek) >= ASGARI_SATIR:
        P = profil_cikar(headers, ornek)
        if max(q, p) < len(P):
            tutar = tuple(c for c in (th, td) if c is not None)
            gq = _kisit.gelen_miktar_iliskileri(P, q, tutar + (p,))
            gp = _kisit.gelen_miktar_iliskileri(P, p, tutar + (q,))
            if gp and not gq:
                metin = (f"Miktar ile birim fiyat yer değiştirmiş olabilir: birim fiyat olarak eşlenen "
                         f"'{P[p].baslik}' miktar gibi görünüyor ('{P[gp[0].roller['gelen']].baslik}' ≤ "
                         f"'{P[p].baslik}', gelen miktar)")
                rol = {"durum": "uyari", "metin": metin}
                uyarilar.append({"olcu": "miktar_fiyat_rolu", "onceki": None, "simdi": None, "oran": None,
                                 "metin": metin})
            elif gq and not gp:
                rol = {"durum": "tamam", "metin": f"Miktar sütunu içerikle uyumlu ('{P[gq[0].roller['gelen']].baslik}'"
                                                  f" ≤ '{P[q].baslik}', gelen miktar)"}
            else:
                rol = {"durum": "yapilamadi",
                       "metin": "Miktar/birim fiyat yer değişimi denetlenemedi: gelen miktar ≤ miktar ilişkisi kurulamadı"}
    kar = fiyat_kararliligi(rows, m)
    gec = fiyat_gecmisi(rows, m, gecmis)
    for olcu, d in (("miktar_fiyat_kararliligi", kar), ("miktar_fiyat_gecmisi", gec)):
        if d["durum"] == "uyari":
            uyarilar.append({"olcu": olcu, "onceki": None, "simdi": None, "oran": None, "metin": d["metin"]})
    return {"tutarlilik": tut, "rol": rol, "fiyat_kararliligi": kar, "fiyat_gecmisi": gec, "uyarilar": uyarilar}


# ─── Tur 17E K2: yer değişimini profil ve gelen miktar OLMADAN yakalayan iki kanıt ──────────────────────────────
# (a) Dosya içi: aynı ürün birden çok satırda geçtiğinde birim fiyat ürün içinde KARARLI, miktar OYNAKTIR (sipariş
#     büyüklüğü değişir, liste fiyatı değişmez). Ölçü: ürünün satırları tarihe göre (tarih eşlenmemişse dosya sırası)
#     dizilir, ARDIŞIK iki satır arası göreli değişim |a − b| / max(a, b); ürün başına ortanca, sonra ürünler üzerinden
#     ortanca (aykırı satır/ürün ölçüyü çevirmez). Ardışık ölçülür çünkü fiyat yıllar içinde (kur/enflasyon) KAYAR ama
#     iki sipariş arasında çoğunlukla aynı kalır — ortancadan sapma ölçüsü 3 yıllık dökümde fiyatı da "oynak" gösterir
#     (demo 01: sapma fiyat %17,7 / miktar %36,8 → ayırt edemez; ardışık %5,1 / %43,3). "Birim fiyat" olarak eşlenen
#     sütunun değişimi SAPMA_TABAN'dan büyük VE "miktar" sütununun SAPMA_KAT katından büyükse uyarı. Satır ≥ URUN_ASGARI_SATIR olan ürün
#     < KARARLILIK_ASGARI_URUN ise "yapılamadı" (sessiz geçmez). Miktar satırların ≥%90'ında 1 ise (hizmet / tek adet
#     dökümü) yapılamadı: orada miktar da doğal olarak kararlıdır, karşılaştırma bilgi taşımaz.
# (b) DB geçmişi: ürünün DB'deki ortanca birim fiyatı H varken dosyadaki birim fiyat H'den ≥ GECMIS_KAT kat sapıyor VE
#     dosyadaki miktar H'nin YAKIN_KAT katı içindeyse satır "yer değişmiş gibi"; fiyat H'ye yakın, miktar uzaksa
#     "uyumlu". Karar satırı (ikisinin toplamı) ≥ GECMIS_ASGARI ve ≥ GECMIS_ORAN'ı yer değişmiş gibiyse uyarı; karar
#     satırı azsa "yapılamadı".
# Eşik gerekçesi (RAPOR-17E ölçümü, demo 01/01b/11/12): normal dosyada fiyat değişimi %4–5, miktar %42–45 (≈9 kat);
# taban %10 + 3 kat iki yönde de geniş pay bırakır. Geçmişte 3 kat + %50 satır: tek tük fiyat sıçraması uyarı değildir.
URUN_ASGARI_SATIR = 3
KARARLILIK_ASGARI_URUN = 5
SAPMA_TABAN = 0.10
SAPMA_KAT = 3.0
GECMIS_KAT = 3.0
YAKIN_KAT = 1.5
GECMIS_ASGARI = 5
GECMIS_ORAN = 0.5


def urun_anahtari(kod: Any, ad: Any) -> Optional[str]:
    """Ürün karşılaştırma anahtarı: kod doluysa kod anahtarı (kimlik.numara_anahtari), yoksa ad (sözcük normu)."""
    k = numara_anahtari(kod) if kod is not None and str(kod).strip() else None
    if k:
        return "K:" + k
    a = _norm_words(ad) if ad is not None else ""
    return "A:" + a if a else None


def _urun_sutunlari(m: Dict[str, Any]):
    return _sutun(m, ("product_code",)), _sutun(m, ("product_name",))


def _satir_anahtari(r: List[Any], kc: Optional[int], ac: Optional[int]) -> Optional[str]:
    kod = r[kc] if kc is not None and kc < len(r) else None
    ad = r[ac] if ac is not None and ac < len(r) else None
    return urun_anahtari(kod, ad)


def _cift(r: List[Any], q: int, p: int):
    if max(q, p) >= len(r):
        return None
    x, y = sayi(r[q]), sayi(r[p])
    return (x, y) if x and y and x > 0 and y > 0 else None


def _ardisik_degisim(gruplar: List[List[float]]) -> float:
    """Ürün başına ardışık satırlar arası ortanca göreli değişim; ürünler üzerinden ortanca."""
    return round(median(median(abs(a - b) / max(a, b) for a, b in zip(v, v[1:])) for v in gruplar), 4)


def _yuzde(x: float) -> str:
    return _sayi_metni(round(100 * x, 1))


def fiyat_kararliligi(rows: List[List[Any]], m: Dict[str, Any]) -> Dict[str, Any]:
    """(a) dosya içi kanıt — bkz. yukarıdaki açıklama. {durum, urun, sapma_fiyat, sapma_miktar, esik, kat, metin}."""
    q, p = _sutun(m, ("quantity",)), _sutun(m, ("unit_price",))
    kc, ac = _urun_sutunlari(m)
    tc = _sutun(m, ("approval_date", "request_date"))
    out: Dict[str, Any] = {"durum": "yapilamadi", "urun": 0, "sapma_fiyat": None, "sapma_miktar": None,
                           "esik": SAPMA_TABAN, "kat": SAPMA_KAT, "sira": "tarih" if tc is not None else "dosya"}
    if kc is None and ac is None:
        return {**out, "metin": "Ürün içi fiyat kararlılığı yapılamadı: malzeme kodu/adı eşlenmemiş"}
    grup: Dict[str, List[tuple]] = defaultdict(list)
    for i, r in enumerate(rows):
        c = _cift(r, q, p)
        k = _satir_anahtari(r, kc, ac) if c else None
        if k:
            t = (_tarih(r[tc]) if tc is not None and tc < len(r) and r[tc] is not None else None) or ""
            grup[k].append((t, i) + c)
    coklu = [[(x, y) for _, _, x, y in sorted(v)] for v in grup.values() if len(v) >= URUN_ASGARI_SATIR]
    out["urun"] = len(coklu)
    if len(coklu) < KARARLILIK_ASGARI_URUN:
        return {**out, "metin": f"Ürün içi fiyat kararlılığı yapılamadı: en az {URUN_ASGARI_SATIR} satırda geçen ürün "
                                f"{_sayi_metni(len(coklu))} (en az {KARARLILIK_ASGARI_URUN})"}
    tum = [x for v in coklu for x, _ in v]
    if sum(abs(x - 1) < 1e-9 for x in tum) >= 0.9 * len(tum):
        return {**out, "metin": "Ürün içi fiyat kararlılığı yapılamadı: miktar satırların ≥%90'ında 1"}
    sm = _ardisik_degisim([[x for x, _ in v] for v in coklu])
    sf = _ardisik_degisim([[y for _, y in v] for v in coklu])
    out.update(sapma_fiyat=sf, sapma_miktar=sm)
    if sf >= SAPMA_TABAN and sf >= SAPMA_KAT * sm:
        return {**out, "durum": "uyari",
                "metin": f"Miktar ile birim fiyat yer değiştirmiş olabilir: aynı ürünün satırlarında birim fiyat olarak "
                         f"eşlenen sütun oynak (ardışık satırlar arası ortanca değişim %{_yuzde(sf)}), miktar olarak eşlenen kararlı "
                         f"(%{_yuzde(sm)}) — birim fiyat ürün içinde kararlı olmalı ({_sayi_metni(len(coklu))} ürün; "
                         f"eşik: fiyat değişimi ≥%{_yuzde(SAPMA_TABAN)} ve miktarınkinin ≥{_sayi_metni(SAPMA_KAT)} katı)"}
    return {**out, "durum": "tamam",
            "metin": f"Birim fiyat ürün içinde kararlı: ardışık değişim %{_yuzde(sf)}, miktar %{_yuzde(sm)} "
                     f"({_sayi_metni(len(coklu))} ürün)"}


def gecmis_fiyatlar(conn, rows: List[List[Any]], mapping: Dict[str, Any]) -> Optional[Dict[str, float]]:
    """(b) için: DB sipariş kalemlerinden, dosyada geçen ürünlerin ortanca birim fiyatı {ürün anahtarı: ortanca}.
    Miktar / birim fiyat / ürün eşlenmemişse None (denetim uygulanmaz). Anahtar dosyayla aynı kural (kod, yoksa ad)."""
    m = mapping or {}
    q, p = _sutun(m, ("quantity",)), _sutun(m, ("unit_price",))
    kc, ac = _urun_sutunlari(m)
    if q is None or p is None or q == p or (kc is None and ac is None):
        return None
    istenen = {k for r in rows if (k := _satir_anahtari(r, kc, ac))}
    if not istenen:
        return {}
    fiyat: Dict[str, List[float]] = defaultdict(list)
    for kod, ad, bf in conn.execute(
            "SELECT p.code, p.name, oi.unit_price FROM order_items oi JOIN products p ON p.id = oi.product_id "
            "WHERE oi.unit_price > 0"):
        k = urun_anahtari(kod if kc is not None else None, ad)
        if k in istenen:
            fiyat[k].append(float(bf))
    return {k: median(v) for k, v in fiyat.items()}


def fiyat_gecmisi(rows: List[List[Any]], m: Dict[str, Any], gecmis: Optional[Dict[str, float]]) -> Dict[str, Any]:
    """(b) DB geçmişi kanıtı. {durum, n, yer_degismis, kat, yakin_kat, oran_esigi, metin}."""
    q, p = _sutun(m, ("quantity",)), _sutun(m, ("unit_price",))
    kc, ac = _urun_sutunlari(m)
    out: Dict[str, Any] = {"durum": "yapilamadi", "n": 0, "yer_degismis": 0, "kat": GECMIS_KAT,
                           "yakin_kat": YAKIN_KAT, "oran_esigi": GECMIS_ORAN}
    if gecmis is None:
        return {**out, "metin": "Geçmiş fiyat karşılaştırması yapılamadı: malzeme kodu/adı eşlenmemiş"}
    n = yer = uyumlu = 0
    for r in rows:
        c = _cift(r, q, p)
        h = gecmis.get(_satir_anahtari(r, kc, ac)) if c else None
        if not h:
            continue
        x, y = c
        n += 1
        fiyat_yakin, miktar_yakin = h / YAKIN_KAT <= y <= h * YAKIN_KAT, h / YAKIN_KAT <= x <= h * YAKIN_KAT
        if (y >= GECMIS_KAT * h or y <= h / GECMIS_KAT) and miktar_yakin:
            yer += 1
        elif fiyat_yakin and not miktar_yakin:
            uyumlu += 1
    # karar satırları: yer değişmiş gibi + geçmişle uyumlu. İkisine de uymayan satır (fiyat geçmişten orta düzeyde
    # sapmış ya da miktar ile fiyat aynı büyüklükte) belirsizdir, oranı sulandırmaz.
    out.update(n=n, yer_degismis=yer, uyumlu=uyumlu)
    if yer + uyumlu < GECMIS_ASGARI:
        return {**out, "metin": f"Geçmiş fiyat karşılaştırması yapılamadı: kayıtlı geçmiş fiyatla karşılaştırılabilen "
                                f"satır {_sayi_metni(yer + uyumlu)} (en az {GECMIS_ASGARI})"}
    if yer >= GECMIS_ORAN * (yer + uyumlu):
        return {**out, "durum": "uyari",
                "metin": f"Miktar ile birim fiyat yer değiştirmiş olabilir: {_sayi_metni(yer)}/{_sayi_metni(yer + uyumlu)} "
                         f"karşılaştırılabilen satırda "
                         f"birim fiyat ürünün geçmiş fiyatından ≥{_sayi_metni(GECMIS_KAT)} kat sapıyor, miktar ise "
                         f"geçmiş fiyata yakın (±{_sayi_metni(YAKIN_KAT)} kat)"}
    return {**out, "durum": "tamam",
            "metin": f"Birim fiyat geçmişle uyumlu: {_sayi_metni(uyumlu)}/{_sayi_metni(yer + uyumlu)} satır"}


def _oran(onceki: Optional[float], simdi: Optional[float]) -> Optional[float]:
    if onceki is None or simdi is None:
        return None
    if onceki == 0:
        return None if simdi == 0 else float("inf")
    return simdi / onceki


def _sayi_metni(x: float) -> str:
    s = f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return s[:-3] if s.endswith(",00") else s


def _kat(o: float) -> str:
    if o == float("inf"):
        return "sıfırdan büyüdü"
    if o >= 1:
        return f"{_sayi_metni(round(o, 1))}× arttı"
    return f"1/{_sayi_metni(round(1 / o, 1))}'e düştü" if o > 0 else "sıfıra düştü"


def onceki_bul(conn, data_type: str, sablon_id: Optional[int]) -> Optional[Dict[str, Any]]:
    """Aynı profilin (sablon_id) en son GERÇEK ve HATASIZ yüklemesi — ölçüsü olan. Profil yoksa None."""
    if sablon_id is None:
        return None
    rows = conn.execute(
        "SELECT id, ts, esleme FROM import_runs WHERE data_type=? AND dry_run=0 AND COALESCE(hata,0)=0 "
        "AND esleme LIKE '%kapi_olculeri%' ORDER BY id DESC LIMIT 500", (veri_turu(data_type),)).fetchall()
    for r in rows:
        try:
            e = json.loads(r["esleme"] or "{}")
        except (TypeError, ValueError):
            continue
        ol = e.get("kapi_olculeri")
        if not isinstance(ol, dict):
            continue
        if e.get("sablon_id") != sablon_id:
            continue
        return {"run_id": r["id"], "ts": r["ts"], "olculer": ol}
    return None


def karsilastir(onceki: Optional[Dict[str, Any]], simdi: Dict[str, Any],
                kontrol: Optional[Dict[str, Any]] = None, satir: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """17A: `satir` (satir_denetimi sonucu) uyarıları profil olmasa da eklenir; 'yapılamadı' metni sonuca yazılır."""
    k = _karsilastir(onceki, simdi, kontrol)
    k["satir_denetimi"] = satir
    if satir:
        k["uyarilar"].extend(satir["uyarilar"])
        rol_kanitlari = [d for d in (satir.get("rol"), satir.get("fiyat_kararliligi"), satir.get("fiyat_gecmisi")) if d]
        notlar = [satir["tutarlilik"]["metin"]] if satir["tutarlilik"]["durum"] == "yapilamadi" else []
        if rol_kanitlari and all(d["durum"] == "yapilamadi" for d in rol_kanitlari):     # 17E: üçü de yapılamadıysa
            notlar += [d["metin"] for d in rol_kanitlari]
        if satir["uyarilar"] or notlar:
            n = len(k["uyarilar"])
            bas = (YOK_METNI + (f" — {n} uyarı" if n else "") if not onceki else
                   f"{n} uyarı — önceki yükleme #{onceki['run_id']} ile karşılaştırıldı" if n else
                   f"Önceki yükleme #{onceki['run_id']} ile uyumlu")
            k["metin"] = " · ".join([bas] + notlar)
    return k


def _karsilastir(onceki: Optional[Dict[str, Any]], simdi: Dict[str, Any],
                 kontrol: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """{onceki_run_id, onceki_ts, olculer: [{olcu, etiket, onceki, simdi, oran}], uyarilar: [{olcu, onceki, simdi,
    oran, metin}], esik, metin}. Kontrol toplamı eşitsizliği profil olmasa da uyarıdır."""
    uyarilar: List[Dict[str, Any]] = []
    satirlar: List[Dict[str, Any]] = []
    if onceki:
        po = onceki["olculer"]
        for k, etiket, _ in OLCULER:
            o, s = po.get(k), simdi.get(k)
            oran = _oran(o, s)
            satirlar.append({"olcu": k, "etiket": etiket, "onceki": o, "simdi": s,
                             "oran": None if oran in (None, float("inf")) else round(oran, 4)})
            if oran is None:
                continue
            if oran >= ORAN_ESIGI or oran <= 1 / ORAN_ESIGI:
                uyarilar.append({"olcu": k, "onceki": o, "simdi": s,
                                 "oran": None if oran == float("inf") else round(oran, 4),
                                 "metin": f"{etiket[0].upper() + etiket[1:]} {_kat(oran)} "
                                          f"({_sayi_metni(o)} → {_sayi_metni(s)})"})
        bf = next((u for u in uyarilar if u["olcu"] == "ort_birim_fiyat"), None)
        mk = next((u for u in uyarilar if u["olcu"] == "ort_miktar"), None)
        if bf and mk and bf["oran"] and mk["oran"] and (bf["oran"] > 1) != (mk["oran"] > 1):
            bf["metin"] += " — miktar ile birim fiyat yer değiştirmiş olabilir"
    if kontrol and kontrol.get("esit") is False:
        bozuk = [s for s in kontrol.get("sutunlar") or [] if not s.get("esit")]
        s0 = bozuk[0] if bozuk else {}
        uyarilar.append({"olcu": "kontrol_toplami", "onceki": s0.get("dosya_toplami"), "simdi": s0.get("kayit_toplami"),
                         "oran": _yuvarla(_oran(s0.get("dosya_toplami"), s0.get("kayit_toplami"))),
                         "metin": kontrol.get("uyari") or "Kayıtların toplamı dosyadaki toplam satırıyla tutmuyor"})
    return {
        "onceki_run_id": onceki["run_id"] if onceki else None,
        "onceki_ts": onceki["ts"] if onceki else None,
        "olculer": satirlar, "simdi": simdi, "uyarilar": uyarilar, "esik": ORAN_ESIGI,
        "metin": (YOK_METNI + (f" — {len(uyarilar)} uyarı" if uyarilar else "") if not onceki else
                  f"{len(uyarilar)} uyarı — önceki yükleme #{onceki['run_id']} ile karşılaştırıldı" if uyarilar else
                  f"Önceki yükleme #{onceki['run_id']} ile uyumlu"),
    }


def _yuvarla(o: Optional[float]) -> Optional[float]:
    return None if o in (None, float("inf")) else round(o, 4)
