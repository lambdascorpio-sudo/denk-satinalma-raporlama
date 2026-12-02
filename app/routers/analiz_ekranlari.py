"""
Analizler merkezi ekran uçları (Tur 5 E2a) — Fiyat · Tedarikçi portföyü · Nakit ve vade.
Tasarım: docs/tasarim/donusler/mesaj7/{fiyat,tedarikci-portfoy,nakit}-1440-r2.dc.html (X1–X7).

ORTAK KURALLAR (ihlal = ret):
- Kapsam: firma/yıl + alan süzgeci (`?f=`) + FİRMA YETKİSİ `po_filter` ile (app/filters.py — değiştirilmez); bağlantı
  gölge görünümlüdür (database.get_db), yetki dışı satır hiçbir toplama girmez.
- Para: TL toplamı kur çevrimli (metrikler.spend_sql); kur yoksa kalem HARİÇ ve "kur yok N" sayılır — 0 sayılmaz.
  Yardımcılar içgörü motorundan YENİDEN kullanılır (icgoru._tl_topla, _etki, _supheli, _ort, _artis_hizi, vade_gun …).
- Fiyat karşılaştırması TEK kural (X6): aynı dönem, aynı ürün kodu, aynı para birimi (+ ölçü birimi anahtarı —
  birim bilinmiyorsa aynı kod = aynı birim). Oran >10× ya da <1/10 → birim/kayıt şüphesi: farka/toplama girmez.
- Dönem dili (X4): "dönem (N ay)"; aylık oranlar "/ay", yıllık değer üretilmez.
- X1/X2: önceki yıl verisi yoksa karşılaştırma üretilmez (`karsilastirma.onceki_yil_verisi` = false).
- X5: eşikler Ayarlar'dan (metrikler.ayar); kullanılan değer ve anahtarı basis'te.
- Hesaplanamayan değer null + neden; 0 yalnız gerçek sıfırdır. Her blok kaç kayıttan hesaplandığını (records) döner.
"""
import math
import re
from collections import defaultdict
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Query

from app.auth import get_current_user, kapsam_disi_durumu, tesis_suzgeci_denetle, yonetici_mi
from app.database import get_db, tesis_kismi_kimlikler
from app.filters import DONEM_KURALI, AlanSuzgeci, alan_suzgec_ozeti, aralik_coz, po_filter, secimde_suzgecsiz, talep_bag_join, talep_eden_sql
from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M
from app.routers import quotes as Q
from app.services import capabilities as CAP
from app.services.tesis import (ATANMAMIS_ETIKET, KARISIK_ETIKET, etiket_sozlugu, kirilim_satiri, kirilim_sirala,
                                tesis_alanlari)

router = APIRouter()

AY_ADLARI = ["Oca", "Şub", "Mar", "Nis", "May", "Haz", "Tem", "Ağu", "Eyl", "Eki", "Kas", "Ara"]
ISI_SATIR = 12            # ısı haritası: harcamaya göre ilk N ürün
ISI_MIN_AY = 3            # ısı haritasına girmek için en az farklı alım ayı
FIRSAT_ILK = 5            # konsolidasyon: ilk N ürün + "diğer"
KARDES_ILK = 8
LISTE_TAVAN = 30          # anomali / şüphe listeleri
ARTIS_ILK = 6
ARTIS_MIN_URUN = 2        # artış hızı sıralamasına girmek için en az ürün (tek ürünlü uç değer listeyi ele geçirmesin)
KAZANIM_ILK = 10
ORTAK_ILK = 6
PESIN_ILK = 5
VADE_ILK = 5
YAS_KOVALARI = [("0-30", 0, 30), ("31-90", 31, 90), ("91-180", 91, 180), ("180+", 181, None)]
KART_KURALI = I.KART_KURALI
TAM_TESLIM_ADI = "Tam teslim"
TAM_TESLIM_KURALI = ("tam teslim kalem (|gelen − sipariş| ÷ sipariş ≤ miktar toleransı) ÷ teslim durumu bilinen kalem · "
                     "termine BAKMAZ (termin sütunu yoksa tek teslim ölçüsü budur) · iptal kalem ve sipariş miktarı "
                     "≤0 kalem paydada değil · miktar boşsa teslim durumu 'OK' esas (filters.otif_sql; Tur 47 B)")
FATURALI_TESLIMSIZ = "fatura durumu 'OK' ya da 'Kısmen', teslim durumu 'Hiç' olan kalem"


# ─── Ortak veri ────────────────────────────────────────────────────────────────────────────────

def _kalemler(conn, year, company_id):
    """Süzgeçteki (firma/yıl/alan + yetki) tüm kalemler — içgörü motorunun kalem sorgusuyla AYNI sütunlar."""
    return I.kapsam_kalemleri(conn, year, company_id)


def _donem(ks):
    ds = sorted(k["donem_tarihi"][:10] for k in ks if k["donem_tarihi"])
    if not ds:
        return {"baslangic": None, "bitis": None, "ay": None, "gun": None, "aylar": [], "metin": "veri yok"}
    a, b = ds[0], ds[-1]
    gun = I._gun(a, b) + 1
    ay = max(1, round(gun / I.AY_GUN))
    aylar, y, m = [], int(a[:4]), int(a[5:7])
    while (y, m) <= (int(b[:4]), int(b[5:7])):
        aylar.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return {"baslangic": a, "bitis": b, "ay": ay, "gun": gun, "aylar": aylar,
            "metin": f"dönem ({ay} ay): {I._tarih(a)} – {I._tarih(b)}"}


def _ay_etiketi(ym: str) -> str:
    return AY_ADLARI[int(ym[5:7]) - 1]


def _karsilastirma(conn, year, company_id):
    """X1/X2: önceki yıl verisi var mı (aynı firma + alan süzgeci). Yoksa hiçbir fark/karşılaştırma üretilmez."""
    flt, fp = po_filter(None, company_id)
    yillar = sorted(r[0] for r in conn.execute(
        f"SELECT DISTINCT strftime('%Y', po.donem_tarihi) FROM purchase_orders po "
        f"WHERE po.donem_tarihi IS NOT NULL {flt}", fp) if r[0])
    hedef = year or (int(yillar[-1]) if yillar else None)
    var = hedef is not None and str(hedef - 1) in yillar
    return {"onceki_yil_verisi": var, "yil": hedef,
            "not": None if var else "önceki yıl verisi yok · karşılaştırma ve fark çizilmez"}


def _ortak_basis(conn, year, company_id, ks, aralik=None, yil_yok=None):
    """`aralik` (Tur 40 R2, yalnız Fiyat ucu): dönem tarih aralığı yıl YERİNE — dayanakta yazılır; önceki yıl
    karşılaştırması aralıkta yapılmaz (aralığın "önceki yılı" tanımlı değil). Aralık yoksa dayanak birebir eski."""
    if aralik is None:
        return {"period": {"year": year, "company_id": company_id}, "donem": _donem(ks),
                "karsilastirma": _karsilastirma(conn, year, company_id), "kur_kurali": M.KUR_KURALI,
                "alan_suzgeci": alan_suzgec_ozeti(), "kalem": len(ks)}
    return {"period": {"year": None, "company_id": company_id, "bas": aralik[0], "bit": aralik[1],
                       "yil_yok_sayildi": yil_yok, "donem_kurali": DONEM_KURALI},
            "donem": _donem(ks),
            "karsilastirma": {"onceki_yil_verisi": False, "yil": None,
                              "not": "tarih aralığında önceki yıl karşılaştırması yapılmaz · fark çizilmez"},
            "kur_kurali": M.KUR_KURALI, "alan_suzgeci": alan_suzgec_ozeti(), "kalem": len(ks)}


def _adlar(conn, tablo, ids):
    ids = sorted({i for i in ids if i is not None})
    out = {}
    for i in range(0, len(ids), 900):
        part = ids[i:i + 900]
        for r in conn.execute(f"SELECT id, name FROM {tablo} WHERE id IN ({','.join('?' * len(part))})", part):
            out[r["id"]] = r["name"]
    return out


def _yuvarla(v, n=2):
    return None if v is None else round(v, n)


def _pay(a, b):
    return round(a / b * 100, 2) if (a is not None and b) else None


# ═══ FİYAT ════════════════════════════════════════════════════════════════════════════════════

def _anahtar(k):
    return (k["product_id"], k["cur"], k["ukey"])


def _supheli_ayir(grup):
    """Ürün anahtarı başına 10× şüphesi — TEK kural icgoru.suphe_siniflari (I._ayir; içgörü _k_anomali ile aynı):
    ≥3 alımlı grupta medyana göre 10×'u aşan kalem şüpheli; <3 alımlı grupta en yüksek/en düşük 10×'u aşarsa grubun
    TÜM kalemleri belirsiz (hangisi yanlış bilinemez). Şüpheli ve belirsiz kalem endeks/ısı/fırsat/kardeşten hariç.
    Anomali (3×, en az 3 alım) temiz kalemlerin medyanına göre. (temiz, şüpheliler, anomaliler, medyanlar, belirsizler)
    Şüpheli listesinde gösterilen medyan = SINIFLAMADA kullanılan medyan (KAPI g5 B4; eskiden temiz medyan
    gösteriliyordu, kalem gösterilen medyana 7,8× iken "10×'u aşan" listesinde duruyordu)."""
    temiz, suphe, anomali, medyan, belirsiz = {}, [], [], {}, []
    for key, ks in grup.items():
        tk, sp, bl, sinif_med = I._ayir_medyanli(ks)
        temiz[key] = tk
        belirsiz += bl
        # medyansız grupta (3'ten az gerçek alım) şüpheli yalnız iptal kalemdir: oranı gerçek alımların medyanına göre
        ref = sinif_med if sinif_med is not None else I._medyan([x["unit_price"] for x in ks if not I.iptal_kalem(x)])
        suphe += [(x, ref) for x in sp]
        gercek = [x for x in tk if not I.iptal_kalem(x)]       # iptal kalem anomali medyanına ve listesine girmez
        med = I._medyan([x["unit_price"] for x in gercek])
        if sum(not I.iptal_kalem(x) for x in ks) < 3 or med is None:
            continue
        medyan[key] = med
        for x in gercek:
            oran = x["unit_price"] / med
            if oran >= I.ANOMALI_KAT or oran <= 1 / I.ANOMALI_KAT:
                anomali.append((x, med))
    return temiz, suphe, anomali, medyan, belirsiz


def _aylik_fiyat(ks):
    """{YYYY-MM: miktar ağırlıklı ortalama birim fiyat} (içgörü motorunun _ort kuralı). İptal kalem fiyat ayı açmaz: endeks ve
    ısı haritası gerçek alımdan (Tur 79; iptal 900 TL, "Urun Bir %775 arttı" satırı doğuruyordu)."""
    ay = defaultdict(list)
    for x in ks:
        if not I.iptal_kalem(x):
            ay[x["donem_tarihi"][:7]].append(x)
    return {m: I._ort(xs)[0] for m, xs in ay.items()}


def _endeks(temiz, aylar):
    """Para birimi başına zincir endeks (Jevons): ardışık iki ayda da alınan ürünlerin fiyat oranlarının geometrik
    ortalaması; ilk alım ayı = 100. Bir ayda eşleşen ürün yoksa zincir KOPAR — sonraki aylar null (taşınmaz)."""
    fiyat = {key: _aylik_fiyat(ks) for key, ks in temiz.items() if ks}
    seriler = []
    for cur in sorted({key[1] for key in fiyat}):
        anahtarlar = [k for k in fiyat if k[1] == cur]
        ilk = next((m for m in aylar if any(m in fiyat[k] for k in anahtarlar)), None)
        if ilk is None:
            continue
        deger, esles, kullanilan, suphe, kopuk = [], [], set(), 0, False
        for i, m in enumerate(aylar):
            if aylar.index(ilk) > i:
                deger.append(None)
                esles.append(None)
                continue
            if m == ilk:
                deger.append(100.0)
                esles.append(None)
                continue
            onceki = aylar[i - 1]
            oranlar = []
            for k in anahtarlar:
                a, b = fiyat[k].get(onceki), fiyat[k].get(m)
                if a is None or b is None:
                    continue
                if I._supheli(b, a):
                    suphe += 1
                    continue
                oranlar.append(b / a)
                kullanilan.add(k)
            esles.append(len(oranlar))
            if kopuk or not oranlar or deger[-1] is None:
                kopuk = True
                deger.append(None)
                continue
            deger.append(round(deger[-1] * math.exp(sum(math.log(r) for r in oranlar) / len(oranlar)), 4))
        # hiç eşleşme yoksa (tek aylık seri) değişim YOK — "%0" değil veri yok
        son = next((v for v in reversed(deger) if v is not None), None) if kullanilan else None
        seriler.append({"currency": cur, "baz_ay": ilk, "degerler": deger, "eslesen_urun": esles,
                        "urun": len(kullanilan), "son": son, "zincir_koptu": kopuk,
                        "degisim_pct": _yuvarla(son - 100, 2) if son is not None and deger[-1] is not None else None,
                        "suphe_disi": suphe})
    return seriler


def _isi_haritasi(temiz, aylar, adlar):
    """Harcamaya göre ilk ürünlerde ilk alım ayına göre % değişim; alım olmayan ay null (taralı)."""
    adaylar = []
    for key, ks in temiz.items():
        f = _aylik_fiyat(ks)
        if len(f) < ISI_MIN_AY:
            continue
        tl, _, _ = I._tl_topla(ks)
        adaylar.append((key, f, tl))
    adaylar.sort(key=lambda t: (t[2] is None, -(t[2] or 0), t[0][0]))
    satirlar = []
    for key, f, tl in adaylar[:ISI_SATIR]:
        baz_ay = min(f)
        baz = f[baz_ay]
        hucre = []
        for m in aylar:
            v = f.get(m)
            if v is None or m < baz_ay:
                hucre.append(None)
            elif I._supheli(v, baz):
                hucre.append(None)
            else:
                hucre.append(round((v / baz - 1) * 100, 2))
        satirlar.append({"product_id": key[0], "product_name": adlar.get(key[0]), "currency": key[1],
                         "unit": key[2] or None, "baz_ay": baz_ay, "spend_try": _yuvarla(tl), "degisim_pct": hucre})
    return satirlar, len(adaylar)


def _onceki_alim(conn, fiyatli_grup, year):
    """Önceki alıma göre pahalı kalemler — kural icgoru.onceki_alim (TEK KAYNAK) DÖNEM İÇİ anlamıyla (X6, KAPI Tur 6
    denetim düzeltmesi Y1): yıl seçiliyse önceki alım da o yılın içinde olmalı; yıl seçili değilse verinin tamamı (sipariş
    listesinin dönemden bağımsız "son alım"ıyla aynı sayı). Toplam icgoru.onceki_alim_pahali_toplami (Bulgular ile AYNI,
    tek yuvarlama noktası); |%| ≤ %2 nötr (sınır dahil), üstü pahalı (icgoru.son_alim_tonu)."""
    year = year or None                     # po_filter ile aynı: 0/boş = yıl süzgeci yok
    # Tur 40 R2: `year` (bas, bit) tarih aralığı da olabilir — önceki alım da aralığın içinde (I.donem_siniri)
    harita = I.onceki_alim_haritasi(conn, donem=year)
    t = I.onceki_alim_pahali_toplami(harita, (x for ks in fiyatli_grup.values() for x in ks))
    esik = M.tr_sayi(M.SAPMA_NOTR_PCT, 0)
    return t | {"donem": year if not isinstance(year, tuple) else {"bas": year[0], "bit": year[1]},
                "donem_kurali": I.donem_anlami(year),
                "kural": (f"{I.donem_anlami(year)} · aynı firmada aynı ürünün önceki alımına göre > %{esik} pahalı (±%"
                          f"{esik} sınır dahil nötr; aynı gün birden çok önceki alım varsa o günün miktar ağırlıklı "
                          "ortalaması) · TL etkisi = fark × miktar × kur")}


def _kons_tesis(soz, kova) -> list:
    """Hep-en-ucuz farkının tesis başına payı, farkı doğuran kalemin tesisinde; `etki_try` satıra toplanır."""
    return kirilim_sirala(kirilim_satiri(soz, t, {"etki_try": round(v, 2)}) for t, v in kova.items())


def _konsolidasyon(temiz, adlar, tam=False, soz=None):
    """Hep en ucuz tedarikçiden alınsaydı: anahtar başına tedarikçinin dönem ortalaması (miktar ağırlıklı); ortalaması en
    düşük tedarikçi dışındaki her kalem için (fiyat − en ucuz ortalama) × miktar × kur. Üst sınırdır.
    `tam=True` (Tur 36-D2, Bulgular kanıtı): ilk FIRSAT_ILK değil TÜM ürün satırları, "diğer" yok."""
    urun = defaultdict(float)
    urun_tesis = defaultdict(lambda: defaultdict(float))
    kalem, kursuz, miktarsiz, suphe, anahtar_n, iptal = 0, 0, 0, 0, 0, 0
    for key, ks in temiz.items():
        # Tur 41 D: iptal kalem tedarikçi kümesine/ortalamaya/farka girmez; pahalı tedarikçinin iptal kalemi yalnız
        # `iptal` sayacına (15H: kalem = hesaplanan + kur_yok + miktar_yok + iptal korunur)
        ted, ted_iptal = defaultdict(list), defaultdict(list)
        for x in ks:
            if x["supplier_id"] is not None:
                (ted_iptal if I.iptal_kalem(x) else ted)[x["supplier_id"]].append(x)
        if len(ted) < 2:
            continue
        anahtar_n += 1
        ort = {s: I._ort(xs)[0] for s, xs in ted.items()}
        en_s = min(ort, key=lambda s: (ort[s], s))
        en = ort[en_s]
        for s, xs in ted.items():
            if s == en_s:
                continue
            for x in xs + ted_iptal.get(s, []):
                if x["unit_price"] <= en:
                    continue
                if I.iptal_kalem(x):
                    iptal += 1
                    continue
                if I._supheli(x["unit_price"], en):
                    suphe += 1
                    continue
                e = I._etki(x["unit_price"] - en, x["quantity"], x["kur"])
                if e is None:
                    kursuz += M.kur_yok_kalem(x)              # Tur 15B: iptal kalem kur yok sayılmaz (tek tanım)
                    miktarsiz += x["kur"] is not None
                    continue
                kalem += 1
                urun[key[0]] += e
                if soz:                                       # kapı kapalıyken tesis okunmaz
                    urun_tesis[key[0]][x["tesis_id"]] += e
    sirali = sorted(urun.items(), key=lambda t: (-t[1], t[0]))
    # neden (B6): hiç ≥2 tedarikçili anahtar yok → "kalem_yok" (null) · fark var ama hepsi kursuz/miktarsız →
    # "kur_yok" (null, sayaçla) · fark hesaplanan kalem yok → "fark_yok" (gerçek sıfır)
    neden = None if urun else ("kalem_yok" if not anahtar_n else ("kur_yok" if kursuz + miktarsiz else "fark_yok"))
    toplam = sum(urun.values()) if urun else (0.0 if neden == "fark_yok" else None)
    ilk = None if tam else FIRSAT_ILK
    diger = sirali[ilk:] if ilk is not None else []
    return {"toplam_try": _yuvarla(toplam), "neden": neden, "kalem": kalem, "urun": len(urun), "anahtar": anahtar_n,
            "kur_yok": kursuz, "miktar_yok": miktarsiz, "iptal": iptal, "suphe_disi": suphe,
            "satirlar": [{"product_id": p, "product_name": adlar.get(p), "etki_try": round(v, 2),
                          **({"tesis_kirilimi": _kons_tesis(soz, urun_tesis[p])} if soz else {})}
                         for p, v in (sirali if ilk is None else sirali[:ilk])],
            "diger": {"urun": len(diger), "etki_try": round(sum(v for _, v in diger), 2)} if diger else None,
            "kural": ("aynı ürün kodu + para birimi + birimde en az 2 tedarikçi; tedarikçinin dönem ortalaması (miktar "
                      "ağırlıklı) en düşük olana göre fark × miktar × kur · teslim süresi, vade, kalite ve kapasite "
                      "hesaba girmez — üst sınır")}


def kardes_tesis_kirilimi(soz, ys, etki=None) -> list:
    """Kardeş satırlarının TEK kırılımı (`_kardes` ve yönetici pazarlık `ekler.kardes`): tesis başına son kalem; `alim` ve
    `etki` verilmişse `etki_try` toplanır. Kapı kapalıyken `[]`."""
    if not soz:
        return []
    tesisler = defaultdict(list)
    for x in ys:
        tesisler[x["tesis_id"]].append(x)
    satirlar = []
    for t, xs in tesisler.items():
        son = max(xs, key=I._sira)
        olcu = {"son_fiyat": M.fiyat_yuvarla(son["unit_price"]), "son_tarih": str(son["donem_tarihi"])[:10], "alim": len(xs)}
        if etki is not None:
            olcu["etki_try"] = round(etki.get(t, 0.0), 2)
        satirlar.append(kirilim_satiri(soz, t, olcu))
    return kirilim_sirala(satirlar)


def _kardes_satir_tesisi(soz, kirilim) -> dict:
    """Satırın kendi alanı: tek kovada o tesis, birden çokta `Karışık` (kimlik NULL), kapı kapalıyken boş."""
    if not soz or not kirilim:
        return tesis_alanlari({}, None)
    if len(kirilim) > 1:
        return {"tesis_id": None, "tesis": KARISIK_ETIKET}
    return tesis_alanlari(soz, kirilim[0]["tesis_id"])


def _kardes(temiz, adlar, firma_ad, ilk=KARDES_ILK, soz=None):
    """`ilk` = döndürülen satır sayısı (None = hepsi); `satir_toplam` her zaman GERÇEK satır sayısı (Tur 35-D).
    Kardeş firma farkı: aynı anahtarı ≥2 firma aldıysa firma ortalamaları (miktar ağırlıklı). Etki iki sınırla:
    grup en ucuzuna çekilse (üst) · grup ortalamasına çekilse (alt)."""
    satirlar, top_ucuz, top_ort, kursuz, anahtar_n, hesaplanan, iptal = [], 0.0, 0.0, 0, 0, 0, 0
    for key, ks in temiz.items():
        firma, firma_iptal = defaultdict(list), defaultdict(int)
        for x in ks:
            if I.iptal_kalem(x):                      # Tur 41 D: iptal kalem firma kümesine/ortalamaya girmez
                firma_iptal[x["company_id"]] += 1
            else:
                firma[x["company_id"]].append(x)
        if len(firma) < 2:
            continue
        ort = {c: I._ort(xs)[0] for c, xs in firma.items()}
        lo_c = min(ort, key=lambda c: (ort[c], c))
        hi_c = max(ort, key=lambda c: (ort[c], -c))
        if I._supheli(ort[hi_c], ort[lo_c]):
            continue
        anahtar_n += 1
        grup_ort = I._ort([x for xs in firma.values() for x in xs])[0]
        e_ucuz, e_ort = 0.0, 0.0
        tesis_etki = defaultdict(float)
        for c, xs in firma.items():
            iptal += firma_iptal.get(c, 0)                # Tur 15H: iptal ayrı sayılır (kaybolmaz), hesaba girmez
            for x in xs:
                if x["kur"] is None:
                    kursuz += M.kur_yok_kalem(x)              # Tur 15B: iptal kalem kur yok sayılmaz (tek tanım)
                    continue
                q = x["quantity"] if x["quantity"] and x["quantity"] > 0 else None
                if q is None:
                    continue
                hesaplanan += 1
                if ort[c] > ort[lo_c]:
                    e_ucuz += (ort[c] - ort[lo_c]) * q * x["kur"]
                    if soz:                                   # kapı kapalıyken tesis okunmaz (`_liste` ile aynı kural)
                        tesis_etki[x["tesis_id"]] += (ort[c] - ort[lo_c]) * q * x["kur"]
                if ort[c] > grup_ort:
                    e_ort += (ort[c] - grup_ort) * q * x["kur"]
        top_ucuz += e_ucuz
        top_ort += e_ort
        kirilim = kardes_tesis_kirilimi(soz, [x for xs in firma.values() for x in xs], tesis_etki)
        satirlar.append({"product_id": key[0], "product_name": adlar.get(key[0]), "currency": key[1],
                         # Tur 41 B: ölçü birimi (anahtarın parçası) + pahalı/ucuz firmanın dönem miktarı (iptal dışı;
                         # birim bilinmiyor ya da miktarı boş kalem varsa null — toplanmaz)
                         "unit": key[2] or None, "pahali_miktar": _firma_miktari(firma[hi_c], key[2]),
                         "ucuz_miktar": _firma_miktari(firma[lo_c], key[2]),
                         "pahali_firma_id": hi_c, "pahali_firma": firma_ad.get(hi_c),
                         "ucuz_firma_id": lo_c, "ucuz_firma": firma_ad.get(lo_c),
                         "fark_pct": round((ort[hi_c] / ort[lo_c] - 1) * 100, 2), "firma": len(firma),
                         "etki_try": round(e_ucuz, 2), **_kardes_satir_tesisi(soz, kirilim),
                         **({"tesis_kirilimi": kirilim} if soz else {})})
    satirlar.sort(key=lambda r: (-r["etki_try"], -r["fark_pct"], r["product_id"]))
    # neden (B6): anahtar yok → "kalem_yok" · anahtar var ama hiçbir kalem hesaplanamadı (kursuz) → "kur_yok"; ikisinde
    # de etki null (0 değil)
    neden = "kalem_yok" if not anahtar_n else (None if hesaplanan else ("kur_yok" if kursuz else "miktar_yok"))
    var = anahtar_n and hesaplanan
    return {"anahtar": anahtar_n, "etki_ucuza_try": round(top_ucuz, 2) if var else None,
            "etki_ortalamaya_try": round(top_ort, 2) if var else None, "kur_yok": kursuz, "iptal": iptal,
            "neden": neden,
            "satirlar": satirlar if ilk is None else satirlar[:ilk], "satir_toplam": len(satirlar),
            "kural": ("aynı anahtarı en az 2 firma aldı; firma ortalaması (miktar ağırlıklı) · üst sınır: her firma grubun "
                      "en ucuz firma ortalamasına çekilse · alt sınır: grup ortalamasının üstündekiler ortalamaya çekilse · "
                      "firma ortalamaları 10× farklıysa (birim şüphesi) ürün hariç")}


def _firma_miktari(xs, birim):
    """Tur 41 B: firmanın anahtardaki (aynı ürün · para birimi · birim) iptal dışı kalem miktarı toplamı. Birim
    bilinmiyorsa ya da miktarı boş/≤0 kalem varsa None (eksik toplam gerçek sayı gibi gösterilmez)."""
    aktif = [x for x in xs if x.get("line_status") != M.IPTAL_DEGERI]
    if not birim or not aktif or any(not (x["quantity"] and x["quantity"] > 0) for x in aktif):
        return None
    return round(sum(x["quantity"] for x in aktif), 6)


def _liste(xs, adlar, firma_ad, ted_ad, soz):
    xs = sorted(xs, key=lambda t: (-abs(math.log(t[0]["unit_price"] / t[1])), t[0]["id"]))
    return [{"item_id": x["id"], "order_id": x["order_id"], "order_no": x["order_no"], "product_id": x["product_id"],
             "product_name": adlar.get(x["product_id"]), "company": firma_ad.get(x["company_id"]),
             **tesis_alanlari(soz, x["tesis_id"] if soz else None),
             "supplier": ted_ad.get(x["supplier_id"]), "unit_price": x["unit_price"], "currency": x["cur"],
             "quantity": x.get("quantity"), "unit": x.get("ukey") or None,  # Tur 41 B: kalemin miktarı + birimi
             "medyan": M.fiyat_yuvarla(med), "oran": round(x["unit_price"] / med, 2), "date": x["donem_tarihi"][:10]}
            for x, med in xs[:LISTE_TAVAN]]


def fiyat(conn, year: Optional[int], company_id: Optional[int], aralik=None) -> dict:
    """Fiyat ekranı hesabı — Özet, Fiyat ve Bulgular aynı çağrı. Önbellekli (T17D hız): anahtar veri sürümü + yetki +
    süzgeç, sonuç kopya döner. Tur 40 R2: `aralik` (bas, bit) — Ürünler'in fiyat kartları; yıl YERİNE geçer, önceki alım
    da aralığın içinde (yılın dönem içi anlamı); anahtarda. Aralık yoksa (Fiyat ekranı, Özet, Bulgular) birebir eski."""
    if aralik is None:
        return I.onbellekli("fiyat", I.suzgec_anahtari(year, company_id), lambda: _fiyat_hesapla(conn, year, company_id))
    return I.onbellekli("fiyat", I.suzgec_anahtari(None, company_id, ("aralik",) + tuple(aralik), ("yil_yok", year)),
                        lambda: _fiyat_hesapla(conn, None, company_id, aralik=aralik, yil_yok=year))


def _fiyat_gruplari(ks):
    fiyatli = [k for k in ks if I._fiyatli(k)]
    grup = defaultdict(list)
    for k in fiyatli:
        grup[_anahtar(k)].append(k)
    for v in grup.values():
        v.sort(key=I._sira)
    return fiyatli, grup


def _kural_suz(conn, ks):
    """Tur 63-F (Mesaj 41 G): kalıcı hariç tutma kuralı fiyat hesabından çıkarır (kopya liste; veri değişmez). Kural
    yoksa liste ve yanıt birebir eski (kapsam None)."""
    from app.services import haric_tutma as HT
    kurallar = HT.etkin_kurallar(conn)
    if not kurallar:
        return ks, None
    kalan, sayac = HT.kalemleri_suz(kurallar, ks)
    return kalan, HT.kapsam_bilgisi(kurallar, sayac, len(kalan), conn)


def fiyat_firsat_tam(conn, year: Optional[int], company_id: Optional[int]) -> dict:
    """Tur 36-D2 (DENETIM-36D B4): Bulgular'ın hep-en-ucuz / kardes-firma kanıtı için Fiyat ekranının AYNI hesabı, ilk-N
    kesmesi olmadan (konsolidasyon tüm ürünler, kardeş tüm anahtarlar). Fiyat ekranı yanıtı değişmez."""
    ks, _ = _kural_suz(conn, _kalemler(conn, year, company_id))
    fiyatli, grup = _fiyat_gruplari(ks)
    temiz = _supheli_ayir(grup)[0]
    adlar = _adlar(conn, "products", {k[0] for k in grup})
    firma_ad = _adlar(conn, "companies", {k["company_id"] for k in fiyatli})
    return {"konsolidasyon": _konsolidasyon(temiz, adlar, tam=True), "kardes": _kardes(temiz, adlar, firma_ad, ilk=None, soz=etiket_sozlugu(conn))}


def _fiyat_hesapla(conn, year: Optional[int], company_id: Optional[int], aralik=None, yil_yok=None) -> dict:
    ks = _kalemler(conn, year, company_id) if aralik is None else I.kapsam_kalemleri(conn, None, company_id, aralik)
    ks, kural_kapsam = _kural_suz(conn, ks)
    basis = _ortak_basis(conn, year, company_id, ks, aralik=aralik, yil_yok=yil_yok)
    if kural_kapsam is not None:      # Tur 63-F: kapsam satırı "2 ürün kural gereği hariç" + KPI "N kalemden"
        basis["kalici_kural"] = kural_kapsam
    aylar = basis["donem"]["aylar"]
    fiyatli, grup = _fiyat_gruplari(ks)
    temiz, suphe, anomali, _, belirsiz = _supheli_ayir(grup)
    adlar = _adlar(conn, "products", {k[0] for k in grup})
    firma_ad = _adlar(conn, "companies", {k["company_id"] for k in fiyatli})
    ted_ad = _adlar(conn, "suppliers", {x["supplier_id"] for x, _ in suphe + anomali})
    isi, isi_aday = _isi_haritasi(temiz, aylar, adlar)
    anomali_tl, anomali_kursuz, _ = I._tl_topla([x for x, _ in anomali])
    suphe_tl, suphe_kursuz, _ = I._tl_topla([x for x, _ in suphe])
    belirsiz_tl, belirsiz_kursuz, _ = I._tl_topla(belirsiz)
    basis.update({
        "karsilastirma_kurali": I.KARSILASTIRMA_KURALI,
        "karsilastirma_kurali_metni": ("aynı dönem, aynı ürün kodu, aynı para birimi; ölçü birimi bilinmiyorsa aynı kod = "
                                        "aynı birim varsayılır"),
        "suphe_kurali": I.SUPHE_KURALI, "birim_kurali": M.BIRIM_KURALI,
        "fiyatli_kalem": len(fiyatli), "fiyatsiz_kalem": len(ks) - len(fiyatli),
        "birim_bilinmeyen_kalem": sum(1 for k in fiyatli if not k["ukey"]), "anahtar": len(grup),
    })
    return {
        "endeks": {"aylar": aylar, "etiketler": [_ay_etiketi(m) for m in aylar], "seriler": _endeks(temiz, aylar),
                   "kural": ("zincir endeks (Jevons): ardışık iki ayda da alınan aynı anahtarlı ürünlerin fiyat oranlarının "
                             "geometrik ortalaması; ilk alım ayı = 100; aylık fiyat miktar ağırlıklı ortalama; para birimleri "
                             "birleştirilmez; eşleşen ürün olmayan ayda zincir kopar (null)")},
        "isi_haritasi": {"aylar": aylar, "etiketler": [_ay_etiketi(m) for m in aylar], "satirlar": isi,
                         "aday": isi_aday,
                         "kural": (f"en az {ISI_MIN_AY} farklı ayda alınan ürünler, harcamaya (TL) göre ilk {ISI_SATIR}; "
                                   "ilk alım ayının fiyatına göre % değişim; alım olmayan ay boş (taralı)")},
        "onceki_alim": _onceki_alim(conn, grup, year if aralik is None else aralik),
        "konsolidasyon": _konsolidasyon(temiz, adlar, soz=etiket_sozlugu(conn)),
        "kardes": _kardes(temiz, adlar, firma_ad, ilk=KARDES_ILK, soz=etiket_sozlugu(conn)),
        "anomali": {"kalem": len(anomali), "tutar_try": _yuvarla(anomali_tl), "kur_yok": anomali_kursuz,
                    "liste": _liste(anomali, adlar, firma_ad, ted_ad, etiket_sozlugu(conn)),
                    "kural": "ürün medyanının 1/3'ünden az ya da 3 katından fazla (en az 3 alım) · tutarlara dahil, işaretli"},
        "suphe": {"kalem": len(suphe), "tutar_try": _yuvarla(suphe_tl), "kur_yok": suphe_kursuz,
                  "iptal": sum(1 for x, _ in suphe if I.iptal_kalem(x)),      # kalem sayar, tutar saymaz (_tl_topla)
                  "liste": _liste(suphe, adlar, firma_ad, ted_ad, etiket_sozlugu(conn)),
                  "kural": "ürün medyanına oran > 10× ya da < 1/10 · endeks, ısı haritası, fırsat ve kardeş farkından hariç"},
        "belirsiz": {"kalem": len(belirsiz), "tutar_try": _yuvarla(belirsiz_tl), "kur_yok": belirsiz_kursuz,
                     "kural": ("3'ten az pozitif fiyatlı alımı olan üründe en yüksek/en düşük fiyat 10×'u aşar: hangisi "
                               "yanlış bilinemez — "
                               "tüm kalemleri 10× belirsiz (az örnek) · endeks, ısı haritası, fırsat ve kardeş farkından "
                               "hariç")},
        "basis": basis,
    }


# ═══ TEDARİKÇİ PORTFÖYÜ ═══════════════════════════════════════════════════════════════════════

# "Stratejik" TEK tanım (KAPI B2): metrikler.tedarikci_segmentleri — Tedarikçiler sekmesi ve /analytics/supplier-segments
# ile aynı fonksiyon. Ayrı bir Kraljic "stratejik" hesabı YOK; tek kaynak riski segment satırında sayaç olarak durur.
SEGMENT_SIRASI = ("strategic", "important", "transactional", "routine")
TEK_KAYNAK_NOTU = "tek kaynaklı: en az bir tek kaynak ürününün tek tedarikçisi (tek kaynak tanımı, eşikler Ayarlar'dan)"


def _kok_haritasi(conn):
    """(ebeveyn, kok) — kategori kök grubu (HHI, cüzdan payı ve kilit kişi aynı kök tanımını kullanır)."""
    ebeveyn = {r["id"]: (r["parent_id"], r["name"]) for r in conn.execute(
        "SELECT id, parent_id, name FROM product_categories")}

    def kok(cid):
        seen = set()
        while cid in ebeveyn and ebeveyn[cid][0] is not None and cid not in seen:
            seen.add(cid)
            cid = ebeveyn[cid][0]
        return cid
    return ebeveyn, kok


def _kok_grup_harcama(conn, flt, fp):
    """Kategori kök grubu × tedarikçi kur çevrimli harcama — HHI ve cüzdan payı TEK kaynağı. (grup {kök: {tedarikçi: TL}},
    ebeveyn, kategorisiz kalem, tedarikçisiz kalem, kur yok kalem, tedarikçi başına kategorisiz kalem)"""
    ebeveyn, kok = _kok_haritasi(conn)

    rows = conn.execute(f"""
        SELECT p.category_id AS cid, po.supplier_id AS sid, SUM({M.spend_sql()}) AS tl, COUNT(oi.id) AS n,
               SUM(CASE WHEN {M.rate_missing_sql()} THEN 1 ELSE 0 END) AS kursuz
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN products p ON p.id = oi.product_id
        WHERE {M.IPTAL_DISI} {flt} GROUP BY 1, 2""", fp).fetchall()   # Tur 41 D: iptal kalem portföyde yok
    grup = defaultdict(lambda: defaultdict(float))
    kategorisiz = tedarikcisiz = kursuz = 0
    ted_kategorisiz = defaultdict(int)
    for r in rows:
        kursuz += r["kursuz"] or 0
        if r["cid"] is None or r["cid"] not in ebeveyn:
            kategorisiz += r["n"]
            ted_kategorisiz[r["sid"]] += r["n"]
            continue
        if r["sid"] is None:
            tedarikcisiz += r["n"]
            continue
        if r["tl"] is not None and r["tl"] > 0:
            grup[kok(r["cid"])][r["sid"]] += r["tl"]
    return grup, ebeveyn, kategorisiz, tedarikcisiz, kursuz, ted_kategorisiz


def _hhi(conn, flt, fp, esik):
    """Kategori kök grubuna göre HHI = Σ (tedarikçi payı %)². Tedarikçisi ya da kategorisi boş kalem HHI'ye girmez, sayılır."""
    grup, ebeveyn, kategorisiz, tedarikcisiz, kursuz, _ = _kok_grup_harcama(conn, flt, fp)
    out = []
    for g, ted in grup.items():
        top = sum(ted.values())
        if top <= 0:
            continue
        hhi = M.hhi_degeri(ted.values())        # firma yoğunlaşmasıyla (icgoru.firma_profili) AYNI formül
        out.append({"grup_id": g, "grup": ebeveyn[g][1], "hhi": round(hhi), "tedarikci": len(ted),
                    "en_buyuk_pay_pct": round(max(ted.values()) / top * 100, 2), "harcama_try": round(top, 2),
                    "baskin_tedarikci_id": max(ted, key=lambda t: (ted[t], -t)),
                    "yogun": hhi > esik})
    out.sort(key=lambda r: (-r["harcama_try"], r["grup_id"]))
    return {"satirlar": out, "esik": esik, "kategorisiz_kalem": kategorisiz, "tedarikcisiz_kalem": tedarikcisiz,
            "kur_yok": kursuz,
            "kural": ("kategori kök grubu başına HHI = Σ (tedarikçinin gruptaki harcama payı, %)² · 0–10.000 · eşik "
                      "(Ayarlar) üstü yoğun · kur çevrimli harcama; kategorisi ya da tedarikçisi boş kalem hariç")}


def _kazanim(conn, year, company_id, min_talep, esik_pct):
    """Teklif kazanım oranı (toplu) — TEK KAZANAN TANIMI (Tur 7 KAPI): quotes.compute_comparisons grupları (firma +
    talep no + ürün) ve quotes.kazanim_tablosu sonuçları; tedarikçi Teklifler listesi ve içgörü `teklif_kazanim` ile
    AYNI sayı. `talep` alanı oran paydasıdır (Kazandı + Elendi + Bölündü grup; ad web uyumu için korunur), `grup` tüm
    teklif grupları. Alan süzgeci ve yıl kuralı teklif karşılaştırmasınınki (grup ilk teklif tarihinin yılı)."""
    kd = kapsam_disi_durumu("teklif")
    if kd:   # sütun kuralı teklifleri gizler: kazanım bilinmiyor — sayaç/liste None (0/boş değil) + kapsam_disi (Tur 5 F)
        return {"satirlar": None, "tedarikci": None, "hic_kazanamayan": None, "esik_ustu": None, "min_talep": min_talep,
                "esik_pct": esik_pct, "teklif_satiri": None, "grup": None, "sonucu_bilinmeyen": None,
                "kapsam_disi": kd, "kural": f"{Q.ORAN_KURALI} · {kd['neden']}"}
    groups, qb = Q.compute_comparisons(conn, year, company_id, ayrinti=True)
    tablo = Q.kazanim_tablosu(groups)
    uygun = [(s, c) for s, c in tablo.items() if c["payda"] >= min_talep]
    ad = _adlar(conn, "suppliers", [s for s, _ in uygun])
    satir = []
    for s, c in uygun:
        satir.append({"supplier_id": s, "supplier": ad.get(s), "talep": c["payda"], "kazanilan": c["kazandi"],
                      "oran_pct": c["oran_pct"], "esik_ustu": c["oran_pct"] >= esik_pct, "grup": c["tumu"],
                      "elendi": c["elendi"], "bolundu": c["bolundu"], "belirsiz": c["belirsiz"],
                      "baglanamadi": c["baglanamadi"], "sonucu_bilinmeyen": c["sonucu_bilinmeyen"]})
    satir.sort(key=lambda r: (-r["talep"], -r["oran_pct"], r["supplier_id"]))
    return {"satirlar": satir[:KAZANIM_ILK], "tedarikci": len(satir),
            "hic_kazanamayan": sum(1 for r in satir if r["kazanilan"] == 0),
            "esik_ustu": sum(1 for r in satir if r["esik_ustu"]), "min_talep": min_talep, "esik_pct": esik_pct,
            "teklif_satiri": qb["quotes_total"], "grup": len(groups),
            "sonucu_bilinmeyen": sum(c["sonucu_bilinmeyen"] for _, c in uygun),
            "kural": (f"{Q.ORAN_KURALI} · {Q.SONUC_KURALI} · `talep` = sonucu belli grup (oran paydası) · yalnız en az "
                      f"{min_talep} sonucu belli teklif grubu olan tedarikçiler (Ayarlar) · yıl süzgeci grubun ilk "
                      "teklif tarihine uygulanır")}


def _artis(conn, ks):
    """Fiyat artış hızı (içgörü çekmecesinin kuralı, toplu): tedarikçi + ürün anahtarı başına (son/ilk)^(30,4/gün) − 1,
    ilk ve son alım arası ≥ 30 gün; tedarikçi değeri ürün oranlarının medyanı · grup = tüm çiftlerin medyanı."""
    grup = defaultdict(list)
    for x in ks:
        if I._fiyatli(x) and x["supplier_id"] is not None:
            grup[(x["supplier_id"],) + _anahtar(x)].append(x)
    ted, hepsi, suphe = defaultdict(list), [], 0
    for g, xs in grup.items():
        xs.sort(key=I._sira)
        h, s = I._artis_hizi(xs)
        suphe += s
        if h is not None:
            ted[g[0]].append(h)
            hepsi.append(h)
    satir = [{"supplier_id": s, "supplier": None, "aylik_pct": round(I._medyan(hs), 3), "urun": len(hs)}
             for s, hs in ted.items()]
    satir.sort(key=lambda r: (-r["aylik_pct"], r["supplier_id"]))
    ilk = [r for r in satir if r["urun"] >= ARTIS_MIN_URUN][:ARTIS_ILK]
    adlar = _adlar(conn, "suppliers", [r["supplier_id"] for r in ilk])
    for r in ilk:
        r["supplier"] = adlar.get(r["supplier_id"])
    gmed = I._medyan(hepsi)
    return {"satirlar": ilk, "tedarikci": len(satir), "grup_medyan_pct": _yuvarla(gmed, 3), "cift": len(hepsi),
            "suphe_disi": suphe, "min_ara_gun": I.MIN_ARA_GUN, "liste_min_urun": ARTIS_MIN_URUN,
            "kural": (f"aynı ürün (kod + para birimi + birim), aynı tedarikçi, ilk ve son alım arası ≥ {I.MIN_ARA_GUN} gün; "
                      "(son/ilk)^(30,4/gün) − 1 aylık oran; tedarikçi değeri ürünlerin medyanı; 10× şüpheli çift hariç · "
                      f"sıralı listeye en az {ARTIS_MIN_URUN} ürünü hesaplanan tedarikçi girer")}


def portfoy(conn, year: Optional[int], company_id: Optional[int]) -> dict:
    # Tur 37-H: tutar/pay/HHI kalem kapsamlı (kalem düzeyi süzgeçte yalnız eşleşen kalem — Özet ile aynı küme);
    # sipariş/firma SAYAN sorgular sipariş düzeyinde (kalem satırı yok; süzgece uyan kalemi olan sipariş zaten seçili)
    flt, fp = po_filter(year, company_id, kalem=None)
    kflt, kfp = po_filter(year, company_id, kalem="oi")
    ks = _kalemler(conn, year, company_id)
    basis = _ortak_basis(conn, year, company_id, ks)
    seg, genel = M.tedarikci_segmentleri(conn, kflt, kfp)
    siparis = {r[0]: r[1] for r in conn.execute(
        f"SELECT po.supplier_id, COUNT(DISTINCT po.id) FROM purchase_orders po WHERE po.supplier_id IS NOT NULL "
        f"AND {M.siparis_iptal_degil_sql()} {flt} GROUP BY 1", fp)}         # Tur 41 D: tamamı iptal sipariş sayılmaz
    firma_n = conn.execute(f"SELECT COUNT(DISTINCT po.company_id) FROM purchase_orders po "
                           f"WHERE {M.siparis_iptal_degil_sql()} {flt}", fp).fetchone()[0]
    tk = M.tek_kaynak(conn, year, company_id, suzgecli=True)
    riskli = {r["supplier_id"] for r in tk["rows"]}
    _, kur_yok, _ = I._tl_topla(ks)
    # Segmentler (tek tanım: metrikler.tedarikci_segmentleri)
    sg = {v: {"segment": v, "tedarikci": 0, "harcama_try": 0.0, "tek_kaynakli": 0} for v in SEGMENT_SIRASI}
    for sid, v in seg.items():
        k = sg[v["segment"]]
        k["tedarikci"] += 1
        k["harcama_try"] += v["spend"]
        k["tek_kaynakli"] += sid in riskli
    for k in sg.values():
        k["harcama_try"] = round(k["harcama_try"], 2)
        k["pay_pct"] = _pay(k["harcama_try"], genel)
    tedarikcisiz = (genel - sum(v["spend"] for v in seg.values())) if genel else None
    # Kuyruk
    bas = [s for s, v in seg.items() if v["segment"] in ("strategic", "important")]
    kuyruk = [s for s, v in seg.items() if v["segment"] not in ("strategic", "important")]
    k_tl = sum(seg[s]["spend"] for s in kuyruk)
    k_sip = sum(siparis.get(s, 0) for s in kuyruk)
    # Ortak tedarikçi
    fr = conn.execute(f"""
        SELECT po.supplier_id AS sid, po.company_id AS cid, SUM({M.spend_sql()}) AS tl
        FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id
        WHERE po.supplier_id IS NOT NULL {kflt} GROUP BY 1, 2""", kfp).fetchall()
    firmalar = defaultdict(dict)
    for r in fr:
        firmalar[r["sid"]][r["cid"]] = r["tl"]
    soz = etiket_sozlugu(conn)
    tesis_tl = defaultdict(lambda: defaultdict(list))       # eski sorgu aynı kalır; kırılım yalnız kapı açıkken ikinci sorgu
    if soz:
        for r in conn.execute(f"""
            SELECT po.supplier_id AS sid, po.company_id AS cid, oi.tesis_id AS tesis_id, SUM({M.spend_sql()}) AS tl
            FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id
            WHERE po.supplier_id IS NOT NULL {kflt} AND {M.IPTAL_DISI} GROUP BY 1, 2, 3""", kfp):
            tesis_tl[r["sid"]][r["cid"]].append({"tesis_id": r["tesis_id"], "tl": r["tl"]})
    ortak = [s for s, cs in firmalar.items() if len(cs) >= 2]
    ortak.sort(key=lambda s: (-(sum(v for v in firmalar[s].values() if v) or 0), s))
    ilk_ortak = ortak[:ORTAK_ILK]
    ted_ad = _adlar(conn, "suppliers", ilk_ortak)
    firma_ad = _adlar(conn, "companies", {c for s in ilk_ortak for c in firmalar[s]})
    esik = M.ayar(conn, "analiz_hhi_yogun_esik")
    basis.update({"segment_kurali": M.SEGMENT_KURALI, "tek_kaynak_notu": TEK_KAYNAK_NOTU, "tek_kaynak": tk["basis"],
                  "kur_yok": kur_yok, "kur_yok_kurali": "kur yok kalem segment, kuyruk ve HHI tutarlarına girmez",
                  "settings_keys": ["analiz_hhi_yogun_esik", "analiz_kazanim_min_talep", "analiz_kazanim_esik_pct",
                                    "analiz_tek_kaynak_esik_tl", "analiz_tek_kaynak_min_siparis",
                                    "analiz_tek_kaynak_pencere_ay"],
                  "genel_toplam_try": _yuvarla(genel), "tedarikcisiz_try": _yuvarla(tedarikcisiz)})
    _tesis_kurali_ekle(basis, soz)
    return {
        "ozet": {"tedarikci": len(siparis), "harcamali_tedarikci": len(seg), "firma": firma_n,
                 "genel_toplam_try": _yuvarla(genel)},
        "segmentler": {"satirlar": [sg[k] for k in SEGMENT_SIRASI], "riskli_tedarikci": len(riskli),
                       "kur_yok": kur_yok, "kural": M.SEGMENT_KURALI, "tek_kaynak_notu": TEK_KAYNAK_NOTU},
        "hhi": _hhi(conn, kflt, kfp, esik),
        "kazanim": _kazanim(conn, year, company_id, M.ayar(conn, "analiz_kazanim_min_talep"),
                            M.ayar(conn, "analiz_kazanim_esik_pct")),
        "artis": _artis(conn, ks),
        "kuyruk": {"bas_tedarikci": len(bas), "bas_pay_pct": _pay(sum(seg[s]["spend"] for s in bas), genel),
                   "kuyruk_tedarikci": len(kuyruk), "kuyruk_pay_pct": _pay(k_tl, genel),
                   "kuyruk_harcama_try": round(k_tl, 2) if kuyruk else None,
                   "tek_siparisli": sum(1 for s in kuyruk if siparis.get(s, 0) == 1),
                   "ortalama_siparis_try": round(k_tl / k_sip, 2) if k_sip else None, "kur_yok": kur_yok,
                   "kural": "baş: stratejik + önemli segmenti (segment kuralı); kuyruk: işlemsel + rutin"},
        "ortak": {"tedarikci": len(ortak),
                  "satirlar": [{"supplier_id": s, "supplier": ted_ad.get(s),
                                "firmalar": sorted(({"company_id": c, "company": firma_ad.get(c), "harcama_try": _yuvarla(v),
                                                     "tesis_kirilimi": _tesis_kirilimi(soz, tesis_tl[s][c], _tesis_tl_olcu)}
                                                    for c, v in firmalar[s].items()),
                                                   key=lambda f: (-(f["harcama_try"] or 0), f["company_id"])),
                                "tesis_kirilimi": _tesis_kirilimi(soz, [y for ys in tesis_tl[s].values() for y in ys],
                                                                  _tesis_tl_olcu)}
                               for s in ilk_ortak],
                  "kural": "en az 2 firmaya satan tedarikçi (süzgeç kapsamında); harcamaya göre sıralı"},
        "basis": basis,
    }


# ═══ TEDARİKÇİ ÇEKMECESİ — fiyat endeksi (M4), teklif özeti ve zenginlik (M5) · Tur 7 ═══════════════════════════════

ENDEKS_MIN_CIFT = 3
SEPET_KURALI = ("sepet zincir endeksi: ilk alım ayı = 100; her ay, referans ayda (değeri olan son ay) ve bu ayda alınmış aynı "
                "anahtarlı (ürün kodu + para birimi + ölçü birimi) ürünlerin fiyat oranı; ağırlık = ürünün iki aydaki TL "
                "tutarının ortalaması (kur çevrimli; TL tutarı bilinmeyen çift hariç, sayılır); ln endeks = Σ w·ln(oran) ÷ Σ w · "
                f"en az {ENDEKS_MIN_CIFT} ürün çifti — azsa ay null, köprülenmez; sonraki ay değeri olan son aya bağlanır · "
                "aylık fiyat miktar ağırlıklı ortalama · 10× şüpheli/belirsiz kalem (ürün grubunda, tüm tedarikçiler — "
                "icgoru.suphe_siniflari) ve 10×'u aşan ay oranı hariç · farklı para birimli ürün kendi fiyat oranıyla girer, "
                "kura çevrilmez")
GRUP_ENDEKS_KURALI = "grup endeksi: aynı ürün anahtarları, süzgeç kapsamındaki TÜM tedarikçilerin alımları (aynı kural)"
ELENME_KOVALARI = [("≤ %2", None, 2), ("%2–5", 2, 5), ("%5–10", 5, 10), ("%10–20", 10, 20), ("> %20", 20, None)]
URUN_DEGISIM_ILK = 10


def sepet_endeksi(temiz, aylar, adlar=None, min_cift=ENDEKS_MIN_CIFT) -> dict:
    """Tutar ağırlıklı aylık zincir endeksi (SEPET_KURALI). `temiz`: {anahtar: 10× temiz kalemler}."""
    adlar = adlar or {}
    fiyat = {k: _aylik_fiyat(ks) for k, ks in temiz.items() if ks}
    tutar = {}
    for k, ks in temiz.items():
        t = defaultdict(float)
        for x in ks:
            if x["tl"] is not None:
                t[x["donem_tarihi"][:7]] += x["tl"]
        tutar[k] = t
    deger, cift, katki = [], [], []
    ref, suphe, tutarsiz = None, 0, 0
    for i, m in enumerate(aylar):
        if ref is None:
            ilk = any(m in f for f in fiyat.values())
            deger.append(100.0 if ilk else None)
            cift.append(None)
            katki.append(None)
            ref = i if ilk else None
            continue
        r_ay, parca = aylar[ref], []
        for k, f in fiyat.items():
            a, b = f.get(r_ay), f.get(m)
            if a is None or b is None:
                continue
            if I._supheli(b, a):
                suphe += 1
                continue
            w = (tutar[k].get(r_ay, 0.0) + tutar[k].get(m, 0.0)) / 2
            if w <= 0:
                tutarsiz += 1
                continue
            parca.append((k, b / a, w))
        cift.append(len(parca))
        if len(parca) < min_cift:
            deger.append(None)
            katki.append(None)
            continue
        W = sum(w for _, _, w in parca)
        deger.append(round(deger[ref] * math.exp(sum(w * math.log(r) for _, r, w in parca) / W), 4))
        k, r, w = max(parca, key=lambda t: (abs(t[2] * math.log(t[1])), str(t[0])))
        katki.append({"product_id": k[0], "urun": adlar.get(k[0]), "para_birimi": k[1], "referans_ay": r_ay,
                      "degisim_pct": round((r - 1) * 100, 2), "agirlik_pct": round(w / W * 100, 2)})
        ref = i
    hesaplanan = sum(1 for c in cift if c is not None and c >= min_cift)
    son = next((v for v in reversed(deger) if v is not None), None) if hesaplanan else None
    out = {"degerler": deger, "cift": cift, "en_buyuk_katki": katki, "hesaplanan_ay": hesaplanan,
           "son": son, "degisim_pct": _yuvarla(son - 100, 2) if son is not None else None,
           "urun": len(fiyat), "suphe_disi_oran": suphe, "tutar_bilinmeyen_cift": tutarsiz,
           "durum": "hesaplandi" if hesaplanan else ("veri_yok" if not fiyat else "yetersiz"),
           "en_cok_cift": max((c for c in cift if c is not None), default=0)}
    if not hesaplanan and fiyat:
        # çift yetersiz: endeks çizilmez; ürün başına ilk → son ay değişimi (10×'u aşan hariç) — tahmin değil, ham oran
        dg = []
        for k, f in fiyat.items():
            ms = sorted(f)
            if len(ms) >= 2 and not I._supheli(f[ms[-1]], f[ms[0]]):
                dg.append({"product_id": k[0], "urun": adlar.get(k[0]), "para_birimi": k[1], "ilk_ay": ms[0],
                           "son_ay": ms[-1], "degisim_pct": round((f[ms[-1]] / f[ms[0]] - 1) * 100, 2)})
        dg.sort(key=lambda d: (-abs(d["degisim_pct"]), str(d["product_id"])))
        out["urun_degisimleri"] = dg[:URUN_DEGISIM_ILK]
    return out


def _ted_fiyatli_gruplar(conn, sid, year, company_id):
    """(kapsamdaki kalemler, tedarikçinin ürün anahtarları, o anahtarların tüm tedarikçili fiyatlı grupları)"""
    ks = _kalemler(conn, year, company_id)
    fiyatli = [k for k in ks if I._fiyatli(k)]
    anahtarlar = {_anahtar(k) for k in fiyatli if k["supplier_id"] == sid}
    grup = defaultdict(list)
    for k in fiyatli:
        if _anahtar(k) in anahtarlar:
            grup[_anahtar(k)].append(k)
    for v in grup.values():
        v.sort(key=I._sira)
    return ks, anahtarlar, grup


def tedarikci_fiyat_endeksi(conn, sid, year, company_id) -> dict:
    """M4: tedarikçi sepet endeksi + aynı ürünlerde grup endeksi (aynı aylar, aynı kural)."""
    ks, anahtarlar, grup = _ted_fiyatli_gruplar(conn, sid, year, company_id)
    temiz, suphe, _, _, belirsiz = _supheli_ayir(grup)
    ted = {k: [x for x in v if x["supplier_id"] == sid] for k, v in temiz.items()}
    ted = {k: v for k, v in ted.items() if v}
    aylar = _donem(ks)["aylar"]
    adlar = _adlar(conn, "products", {k[0] for k in grup})
    basis = _ortak_basis(conn, year, company_id, ks)
    basis.update({"kural": SEPET_KURALI, "grup_kurali": GRUP_ENDEKS_KURALI, "min_cift": ENDEKS_MIN_CIFT,
                  "suphe_kurali": I.SUPHE_KURALI,
                  "ted_suphe_disi_kalem": sum(1 for x, _ in suphe if x["supplier_id"] == sid),
                  "ted_belirsiz_kalem": sum(1 for x in belirsiz if x["supplier_id"] == sid)})
    return {"aylar": aylar, "etiketler": [_ay_etiketi(m) for m in aylar], "urun_anahtari": len(anahtarlar),
            "tedarikci": sepet_endeksi(ted, aylar, adlar), "grup": sepet_endeksi(temiz, aylar, adlar), "basis": basis}


def teklif_ozeti(rows) -> dict:
    """Tedarikçi teklif satırlarından (quotes.tedarikci_sonucu) M3/M5 özetleri: kazanım sayacı, elenme farkı dağılımı,
    rakip medyanı, teklif → sipariş fiyat sadakati. Hepsi AYNI satırlardan — oran ile liste aynı sayıyı söyler."""
    say = Q.kazanim_sayaci(rows)
    elenen = [r for r in rows if r["sonuc"] == "elendi"]
    farklar = [r["fark_pct"] for r in elenen if r["fark_pct"] is not None]
    kovalar = [{"aralik": ad, "grup": sum(1 for f in farklar if f >= 0 and (a is None or f > a) and (b is None or f <= b))}
               for ad, a, b in ELENME_KOVALARI]
    hesaplanmayan = defaultdict(int)
    for r in elenen:
        if r["fark_pct"] is None:
            hesaplanmayan[r["fark_neden"]] += 1
    kaz = [r for r in rows if r["sonuc"] == "kazandi"]
    olculen, fiyatla, suphe, sapan = [], 0, 0, []
    for r in kaz:
        if r["eslesme"] != "supplier" or r["siparis_birim_fiyati"] is None or r["fiyat"] is None:
            fiyatla += 1
            continue
        if I._supheli(r["siparis_birim_fiyati"], r["fiyat"]):
            suphe += 1
            continue
        olculen.append(r)
    ayni = [r for r in olculen if Q._close(r["siparis_birim_fiyati"], r["fiyat"])]
    for r in olculen:
        if not Q._close(r["siparis_birim_fiyati"], r["fiyat"]):
            sapan.append({"key": r["key"], "tarih": r["tarih"], "product_name": r["product_name"],
                          "para_birimi": r["para_birimi"], "teklif_fiyati": r["fiyat"],
                          "siparis_birim_fiyati": r["siparis_birim_fiyati"],
                          "fark_pct": round((r["siparis_birim_fiyati"] / r["fiyat"] - 1) * 100, 2)})
    sapan.sort(key=lambda d: (-abs(d["fark_pct"]), d["key"]))
    return {
        "kazanim": {**say, "kural": Q.ORAN_KURALI},
        "elenme_farki": {"elenen_grup": len(elenen), "hesaplanan": len(farklar),
                         "medyan_pct": _yuvarla(I._medyan(farklar), 2), "kovalar": kovalar,
                         "kazanandan_ucuz": sum(1 for f in farklar if f < 0), "hesaplanmayan": dict(hesaplanmayan),
                         "neden": dict(Q.ELENME_NEDENI), "kural": Q.FARK_KURALI},
        "rakip": {"medyan": I._medyan([r["rakip"] for r in rows]), "grup": len(rows),
                  "kural": "rakip = grupta geçerli teklif veren diğer tedarikçi sayısı (her para birimi)"},
        "sadakat": {"kazanilan_grup": len(kaz), "olculen": len(olculen), "teklif_fiyatiyla": len(ayni),
                    "teklif_ustu": sum(1 for d in sapan if d["fark_pct"] > 0),
                    "teklif_alti": sum(1 for d in sapan if d["fark_pct"] < 0), "sapanlar": sapan[:20],
                    "olculemeyen": {"fiyatla_eslesen": fiyatla, "suphe_10x": suphe},
                    "kural": (f"sipariş birim fiyatı kazanan teklifle %{Q.PRICE_MATCH_TOL * 100:g} içinde = teklif fiyatıyla · "
                              "yalnız kimlikle kazanılan grup ölçülür: fiyatla eşleşen grupta sipariş fiyatı tanım gereği "
                              "teklife eşittir (ölçülemez) · 10×'u aşan fark birim şüphesi, hariç")},
    }


def tedarikci_zenginlik(conn, sid, year, company_id) -> dict:
    """M5: kardeş firmaya farklı fiyat, cüzdan payı (sipariş) + elenme farkı dağılımı ve sadakat (teklif). Veri yoksa
    blok `durum` = hesaplanamaz | kilitli (katalog anahtarı) | kapsam_disi — 0 yazılmaz."""
    ks, _, grup = _ted_fiyatli_gruplar(conn, sid, year, company_id)
    ted_ks = [k for k in ks if k["supplier_id"] == sid]
    out = {}
    # Kardeş firmaya farklı fiyat — Fiyat ekranının _kardes kuralı, yalnız bu tedarikçinin alımları
    tg = defaultdict(list)
    for v in grup.values():
        for x in v:
            if x["supplier_id"] == sid:
                tg[_anahtar(x)].append(x)
    temiz, _, _, _, _ = _supheli_ayir(tg)
    if not ted_ks:
        out["kardes"] = {"durum": "hesaplanamaz", "neden": I._siparis_yok(
            "dönemde bu tedarikçiden alım yok", "veri yetkinizde dönemde bu tedarikçiden alım yok (sütun kuralı)")}
    else:
        kd = _kardes(temiz, _adlar(conn, "products", {k[0] for k in tg}),
                     _adlar(conn, "companies", {x["company_id"] for x in ted_ks}), ilk=None,
                     soz=etiket_sozlugu(conn))   # çekmece: tümü (35-D)
        out["kardes"] = {**kd, "durum": "hesaplandi" if kd["anahtar"] else "hesaplanamaz",
                         "neden": None if kd["anahtar"] else "aynı ürünü en az 2 firma bu tedarikçiden almadı"}
    # Cüzdan payı — HHI ile aynı kategori kök grubu ve harcama (tek kaynak _kok_grup_harcama); kalem kapsamlı (37-H)
    flt, fp = po_filter(year, company_id, kalem="oi")
    kg, ebeveyn, _, _, _, ted_kat = _kok_grup_harcama(conn, flt, fp)
    satir = []
    for g, ted in kg.items():
        if ted.get(sid):
            top = sum(ted.values())
            satir.append({"grup_id": g, "grup": ebeveyn[g][1], "pay_pct": _pay(ted[sid], top),
                          "harcama_try": round(ted[sid], 2), "grup_harcama_try": round(top, 2),
                          "alternatif_tedarikci": len(ted) - 1})
    satir.sort(key=lambda r: (-r["harcama_try"], r["grup_id"]))
    if satir:
        out["cuzdan_payi"] = {"durum": "hesaplandi", "satirlar": satir, "kategorisiz_kalem": ted_kat.get(sid, 0)}
    elif ted_kat.get(sid):
        out["cuzdan_payi"] = {"durum": "kilitli", "anahtar": "kategori", "kategorisiz_kalem": ted_kat[sid],
                              "neden": "tedarikçinin kalemlerinde kategori yok"}
    else:
        out["cuzdan_payi"] = {"durum": "hesaplanamaz", "neden": I._siparis_yok(
            "dönemde TL tutarı bilinen alım yok", "veri yetkinizde dönemde TL tutarı bilinen alım yok (sütun kuralı)")}
    out["cuzdan_payi"]["kural"] = ("kategori kök grubunda (HHI ile aynı) tedarikçinin kur çevrimli harcama payı · kur yok "
                                   "ve kategorisiz kalem hariç · alternatif = aynı grupta harcaması olan diğer tedarikçi")
    # Teklif dayanaklı bloklar
    kdt = kapsam_disi_durumu("teklif")
    if kdt:
        # teklif kayıtları görünmez: değerler None (0 değil) + kapsam_disi — detektör açık listesi (test_firma_yetki)
        out["elenme_farki"] = {"durum": "kapsam_disi", "kapsam_disi": kdt, "medyan_pct": None, "hesaplanan": None}
        out["sadakat"] = {"durum": "kapsam_disi", "kapsam_disi": kdt, "olculen": None, "kazanilan_grup": None}
    elif not conn.execute("SELECT 1 FROM quotes LIMIT 1").fetchone():
        for ad in ("elenme_farki", "sadakat"):
            out[ad] = {"durum": "kilitli", "anahtar": "teklif", "neden": "teklif dökümü yüklenmedi"}
    else:
        rows = Q.tedarikci_teklif_satirlari(conn, sid, year, company_id)[0]
        oz = teklif_ozeti(rows)
        if not rows:
            for ad in ("elenme_farki", "sadakat"):
                out[ad] = {"durum": "hesaplanamaz", "neden": "bu tedarikçinin süzgeç kapsamında teklif grubu yok"}
        else:
            out["elenme_farki"] = {**oz["elenme_farki"],
                                   "durum": "hesaplandi" if oz["elenme_farki"]["hesaplanan"] else "hesaplanamaz"}
            out["sadakat"] = {**oz["sadakat"], "durum": "hesaplandi" if oz["sadakat"]["olculen"] else "hesaplanamaz"}
    out["kilitli"] = [dict(Q.ELENME_NEDENI, baslik="Elenme nedeni")]
    out["basis"] = _ortak_basis(conn, year, company_id, ks)
    return out


# ═══ NAKİT VE VADE ════════════════════════════════════════════════════════════════════════════

def _pesin_kart_olcu(xs, gizli):
    """Peşin/kart ölçüsü. Yetki maskesi ödeme alanını sildiği kalem (`gizli` sipariş) harcamada kalır; payda, peşin, kart
    ve okunamayan vade sayacına girmez, `gizli` sayılır. Gerçekten boş ödeme alanlı, maskesiz kalem paydada kalır."""
    f = {"toplam": 0.0, "pesin": 0.0, "kart": 0.0, "kalem": 0, "payda": 0.0, "gizli": 0, "vadesiz": 0}
    for x in xs:
        f["toplam"] += x["tl"]
        f["kalem"] += 1
        if x["order_id"] in gizli:
            f["gizli"] += 1
            continue
        f["payda"] += x["tl"]
        v = I.kalem_vadesi(x)
        f["vadesiz"] += v is None
        if v == 0:
            f["pesin"] += x["tl"]
        if I.kart_odeme(x):
            f["kart"] += x["tl"]
    return f


def _pesin_kart(ks, firma_ad, soz, gizli):
    kalemler = defaultdict(list)
    kursuz = 0
    for x in ks:
        if I.iptal_kalem(x):                      # Tur 41 D: iptal kalem harcama/vade sayacına girmez
            continue
        if x["tl"] is None:
            kursuz += 1
            continue
        kalemler[x["company_id"]].append(x)
    firma = {c: _pesin_kart_olcu(xs, gizli) for c, xs in kalemler.items()}
    payda = sum(f["payda"] for f in firma.values())

    def oranlar(fs):
        p = sum(f["payda"] for f in fs)
        return {"harcama_try": round(sum(f["toplam"] for f in fs), 2), "pesin_pct": _pay(sum(f["pesin"] for f in fs), p),
                "kart_pct": _pay(sum(f["kart"] for f in fs), p), "odeme_gizli_kalem": sum(f["gizli"] for f in fs)}

    def satir(ad, cs, cid=None, n=None):
        xs = [x for c in cs for x in kalemler[c]]
        return {"company_id": cid, "company": ad, "firma": n, **oranlar([firma[c] for c in cs]),
                "tesis_kirilimi": _tesis_kirilimi(soz, xs, lambda ys: oranlar([_pesin_kart_olcu(ys, gizli)]))}

    sirali = sorted(firma.items(), key=lambda t: (-t[1]["toplam"], t[0]))
    rows = [satir(firma_ad.get(c), [c], c) for c, _ in sirali[:PESIN_ILK]]
    kalan = [c for c, _ in sirali[PESIN_ILK:]]
    gizli_kalem = sum(f["gizli"] for f in firma.values())
    kural = f"peşin: {I.VADE_KURALI} · kart: {KART_KURALI} · pay paydası firmanın kur çevrimli harcaması"
    if gizli_kalem:
        kural += f" · {gizli_kalem} kalemin ödeme alanı yetki kapsamı nedeniyle görünmüyor: harcamada var, pay paydasında yok"
    return {"satirlar": rows,
            "diger": satir(None, kalan, None, len(kalan)) if kalan else None,
            "grup_pesin_pct": _pay(sum(f["pesin"] for f in firma.values()), payda),
            "grup_kart_pct": _pay(sum(f["kart"] for f in firma.values()), payda),
            "kur_yok": kursuz, "vade_okunamayan_kalem": sum(f["vadesiz"] for f in firma.values()),
            "odeme_gizli_kalem": gizli_kalem, "kural": kural}


def _vade_farki(ks, donem, firma_ad, conn, soz):
    """Aynı tedarikçi, farklı firmalar: firma başına sipariş vadesinin medyanı. Her firmanın vadesi o tedarikçide grubun
    en uzun vadesine çekilse işletme sermayesi etkisi = (firmanın o tedarikçiye günlük harcaması) × (en uzun − firma vadesi)."""
    gun = donem["gun"]
    siparis = {}
    ks = [x for x in ks if not I.iptal_kalem(x)]  # Tur 41 D: iptal kalem vade/harcama kaynağı değil
    for x in ks:
        siparis.setdefault(x["order_id"], x)
    # Tur 77: yetki maskesi vadesini sildiği karışık sipariş etki harcamasına girmez; kısıtsızda küme boş, sonuç aynı
    kismi = tesis_kismi_kimlikler(conn, "siparis", siparis)
    gizli = {oid for oid, s in siparis.items() if oid in kismi and I.kalem_vadesi(s) is None}
    vade = defaultdict(lambda: defaultdict(list))
    for s in siparis.values():
        v = I.kalem_vadesi(s)
        if s["supplier_id"] is not None and v is not None:
            vade[s["supplier_id"]][s["company_id"]].append(v)
    harcama = defaultdict(float)
    kursuz = 0
    for x in ks:
        if x["tl"] is None:
            kursuz += 1
        elif x["supplier_id"] is not None and x["order_id"] not in gizli:
            harcama[(x["supplier_id"], x["company_id"])] += x["tl"]
    nokta_kalem = defaultdict(list)
    for x in ks:
        nokta_kalem[(x["supplier_id"], x["company_id"])].append(x)

    def kova_olcu(ys):      # medyan kovanın kendi siparişlerinden, toplanmaz; karışık sipariş her tesisinde sayılır
        # Tur 77: sayım yalnız okunur vade (`icgoru._vade_tesis_kovalari` ile aynı); yalnız maskeli kova satır vermez
        ids = {y["order_id"] for y in ys} - gizli   # maskeli sipariş sayılmaz, vadesi okunmuyor
        vs = [v for v in (I.kalem_vadesi(siparis[i]) for i in ids) if v is not None]
        return {"gun": I._medyan(vs) if vs else None, "siparis": len(vs)}
    satir, toplam, gun_agirlik, tl_agirlik = [], 0.0, 0.0, 0.0
    for sid, fs in vade.items():
        if len(fs) < 2:
            continue
        med = {c: I._medyan(vs) for c, vs in fs.items()}
        en_uzun = max(med.values())
        etki = 0.0
        for c, v in med.items():
            if v < en_uzun and gun:
                h = harcama.get((sid, c), 0.0)
                etki += h / gun * (en_uzun - v)
                gun_agirlik += h * (en_uzun - v)
                tl_agirlik += h
        toplam += etki
        satir.append({"supplier_id": sid, "etki_try": round(etki, 2), "en_uzun_gun": en_uzun,
                      "en_kisa_gun": min(med.values()),
                      "noktalar": sorted(({"company_id": c, "gun": v} for c, v in med.items()),
                                         key=lambda n: (n["gun"], n["company_id"]))})
    satir.sort(key=lambda r: (-r["etki_try"], r["supplier_id"]))
    ilk = satir[:VADE_ILK]
    ted_ad = _adlar(conn, "suppliers", [r["supplier_id"] for r in ilk])
    fad = _adlar(conn, "companies", {n["company_id"] for r in ilk for n in r["noktalar"]})
    for r in ilk:
        r["supplier"] = ted_ad.get(r["supplier_id"])
        for n in r["noktalar"]:
            n["company"] = fad.get(n["company_id"])
            okunur = [y for y in nokta_kalem[(r["supplier_id"], n["company_id"])]
                      if I.kalem_vadesi(siparis[y["order_id"]]) is not None]
            n["tesis_kirilimi"] = _tesis_kirilimi(soz, okunur, kova_olcu)
    farkli = [r for r in satir if r["en_uzun_gun"] > r["en_kisa_gun"]]
    return {"satirlar": ilk, "tedarikci": len(satir), "farkli_vadeli": len(farkli),
            "etki_try": round(toplam, 2) if farkli and gun else (0.0 if satir else None),
            "ortalama_ek_gun": round(gun_agirlik / tl_agirlik, 1) if tl_agirlik else None, "donem_gun": gun,
            "kur_yok": kursuz, "vade_gizli_siparis": len(gizli),
            "kural": (f"{I.VADE_KURALI} · firma başına sipariş vadesinin medyanı · en az 2 firmanın okunur vadesi olan "
                      "tedarikçi · etki = firmanın o tedarikçiye dönem harcaması / dönem gün sayısı × (grubun en uzun "
                      "vadesi − firma vadesi) · varsayım: vade sipariş kaydındaki koşuldur, gerçek ödeme tarihi yok"
                      + (f" · vadesi yetki maskesiyle okunamayan {len(gizli)} sipariş etki harcamasına girmedi"
                         if gizli else ""))}


def _doviz(conn, flt, fp):
    rows = conn.execute(f"""
        SELECT {M.para_birimi_sql()} AS cur, SUM(oi.amount_excl_tax) AS tutar, SUM({M.spend_sql()}) AS tl,
               COUNT(oi.id) AS kalem, SUM(CASE WHEN {M.rate_missing_sql()} THEN 1 ELSE 0 END) AS kursuz,
               SUM(CASE WHEN oi.amount_excl_tax IS NULL THEN 1 ELSE 0 END) AS tutarsiz
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        WHERE 1=1 {flt} GROUP BY 1""", fp).fetchall()
    toplam = sum(r["tl"] for r in rows if r["tl"] is not None)
    out = [{"currency": r["cur"], "tutar": _yuvarla(r["tutar"]), "tutar_try": _yuvarla(r["tl"]),
            "pay_pct": _pay(r["tl"], toplam), "kalem": r["kalem"], "kur_yok": r["kursuz"], "tutar_yok": r["tutarsiz"]}
           for r in rows]
    out.sort(key=lambda r: (r["tutar_try"] is None, -(r["tutar_try"] or 0), r["currency"]))
    doviz = sum(r["tutar_try"] for r in out if r["currency"] != "TL" and r["tutar_try"] is not None)
    return {"satirlar": out, "doviz_pay_pct": _pay(doviz, toplam) if out else None,
            "kur_yok": sum(r["kur_yok"] for r in out),
            # T27A: hariç kalan tutar kendi para biriminde (Özet dayanağıyla AYNI yardımcı)
            "kur_yok_tutar": M.kur_yok_tutar(conn, f"FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                                                   f"WHERE 1=1 {flt}", fp),
            "kural": ("TL karşılığı kalemin kendi kuruyla, yalnız pay hesabı için; her para birimi kendi tutarıyla; tutarlar "
                      "toplanmaz · " + M.KUR_KURALI)}


def _yaslandirma(ks, ref):
    """Kapsamda hiç kalem yoksa tutarlar null (veri yok); kalem var ama faturasız yoksa 0 (gerçek sıfır)."""
    bos = not ks
    xs = [x for x in ks if I._faturasiz(x)]
    kova = {ad: [] for ad, _, _ in YAS_KOVALARI}
    tarihsiz = []
    for x in xs:
        yas = I._gun(x["stock_entry_date"], ref) if ref and x["stock_entry_date"] else None
        if yas is None or yas < 0:
            tarihsiz.append(x)
            continue
        for ad, a, b in YAS_KOVALARI:
            if yas >= a and (b is None or yas <= b):
                kova[ad].append(x)
                break

    def ozet(ad, ys):
        tl, kursuz, tutarsiz = I._tl_topla(ys)
        return {"kova": ad, "kalem": len(ys), "tutar_try": _yuvarla(tl) if ys else (None if bos else 0.0),
                "kur_yok": kursuz, "tutar_yok": tutarsiz}

    kovalar = [ozet(ad, kova[ad]) for ad, _, _ in YAS_KOVALARI]
    tl, kursuz, _ = I._tl_topla(xs)
    otuz = [x for ad, _, _ in YAS_KOVALARI[1:] for x in kova[ad]]
    otl, _, _ = I._tl_topla(otuz)
    return {"kovalar": kovalar, "tarih_yok": ozet("tarih yok", tarihsiz), "kalem": len(xs), "veri_yok": bos,
            "toplam_try": _yuvarla(tl) if xs else (None if bos else 0.0),
            "otuz_ustu_try": _yuvarla(otl) if otuz else (None if bos else 0.0),
            "kur_yok": kursuz, "reference_date": ref, "reference_rule": M.REF_KURALI,
            "kural": f"{M.TANIM_FATURASIZ} · yaş = veri tarihi − stok giriş tarihi (gün)"}


def _faturali_teslimsiz(ks):
    bos = not ks
    # T13D2: iptal kalem teslim beklemez — faturalı teslimsiz sayılmaz (TEK iptal tanımı: icgoru.iptal_kalem)
    xs = [x for x in ks if x["invoice_status"] in ("OK", "Kısmen") and x["delivery_status"] == "Hiç"
          and not I.iptal_kalem(x)]
    pesin = [x for x in xs if I.kalem_vadesi(x) == 0]
    diger = [x for x in xs if I.kalem_vadesi(x) != 0]

    def ozet(ys):
        tl, kursuz, tutarsiz = I._tl_topla(ys)
        return {"kalem": len(ys), "tutar_try": _yuvarla(tl) if ys else (None if bos else 0.0), "kur_yok": kursuz,
                "tutar_yok": tutarsiz}

    return {**ozet(xs), "veri_yok": bos, "pesin": ozet(pesin), "vadeli_ya_da_bilinmeyen": ozet(diger), "kural": FATURALI_TESLIMSIZ}


def nakit(conn, year: Optional[int], company_id: Optional[int]) -> dict:
    flt, fp = po_filter(year, company_id, kalem="oi")       # Tur 37-H: döviz dağılımı kalem toplar (_doviz `oi`)
    ks = _kalemler(conn, year, company_id)
    basis = _ortak_basis(conn, year, company_id, ks)
    firma_ad = _adlar(conn, "companies", {k["company_id"] for k in ks})
    soz = etiket_sozlugu(conn)
    pk = _pesin_kart(ks, firma_ad, soz, tesis_kismi_kimlikler(conn, "siparis", {x["order_id"] for x in ks}))
    kd = kapsam_disi_durumu("cari")     # sütun kuralı cari kayıtlarını gizler: "tablo boş" / 0 DEĞİL (Tur 5 F)
    cari = None if kd else conn.execute("SELECT COUNT(*) FROM ledger_balances").fetchone()[0]
    basis["vade_kurali"] = I.VADE_KURALI
    _tesis_kurali_ekle(basis, soz)
    return {
        "pesin_kart": pk,
        "vade": _vade_farki(ks, basis["donem"], firma_ad, conn, soz),
        "doviz": _doviz(conn, flt, fp),
        "yaslandirma": _yaslandirma(ks, M.ref_date_firma(conn, company_id)),
        "faturali_teslimsiz": _faturali_teslimsiz(ks),
        # `tur`: kilidin dayandığı kayıt türü (auth.KAPSAM_DISI_TURLER; sipariş sütunu ise None) — ekran kilidi
        # yanıttaki `kapsam_disi.tur` ile eşleştirir, türü kendisi bilmez (Tur 5 entegre, KAPI)
        "kilitli": [
            {"key": "odeme_tarihi", "sutun": "gerçek ödeme tarihi", "tur": None,
             "neden": "Gerçek DPO, erken/geç ödeme ve erken ödeme iskontosu fırsatı için gerekli."},
            *([] if cari else [{"key": "cari_bakiye", "sutun": "tedarikçi bakiye dökümü", "tur": "cari",
                                "neden": kd["neden"] + " — borç yaşlandırma ve vade uyumu hesaplanmaz." if kd else
                                "Borç yaşlandırma ve vade uyumu için gerekli; tablo hazır, bugün boş."}]),
        ],
        "cari_kayit": cari,
        "basis": basis,
    } | ({"kapsam_disi": kd} if kd else {})


# ─── Uçlar ───────────────────────────────────────────────────────────────────────────────────

def _calistir(fn, year, company_id):
    conn = get_db()
    try:
        return fn(conn, year, company_id)
    finally:
        conn.close()


@router.get("/fiyat")
def analiz_fiyat(year: Optional[int] = None, company_id: Optional[int] = None,
                 # Annotated: Python varsayılanı None kalır — export.fiyat_excel bu fonksiyonu doğrudan (year, company_id) çağırır
                 bas: Annotated[Optional[str], Query(max_length=10, description="Tarih aralığı başlangıcı YYYY-AA-GG (dönem tarihi, dahil); `bit` ile birlikte. Yıl yerine geçer (Tur 40 R2 — Ürünler fiyat kartları)")] = None,
                 bit: Annotated[Optional[str], Query(max_length=10, description="Tarih aralığı bitişi YYYY-AA-GG (dahil); `bas` ile birlikte")] = None):
    """Fiyat ekranı: zincir fiyat endeksi, ısı haritası, önceki alıma göre pahalı, konsolidasyon fırsatı, kardeş firma
    farkı, anomali ve birim şüphesi. Tek karşılaştırma kuralı (X6) basis'te.
    Tur 40 R2: `bas`/`bit` (Ürünler tarih aralığı) — aralık yıl YERİNE geçer; yoksa yanıt birebir eski. Geçersiz → 400."""
    aralik = aralik_coz(bas, bit)
    year, company_id = secimde_suzgecsiz(year, company_id)               # 18G: seçim süzgeçten bağımsız
    if aralik is None:
        return _calistir(fiyat, year, company_id)
    conn = get_db()
    try:
        return fiyat(conn, year, company_id, aralik=aralik)
    finally:
        conn.close()


@router.get("/portfoy")
def analiz_portfoy(year: Optional[int] = None, company_id: Optional[int] = None):
    """Tedarikçi portföyü: segmentler (Tedarikçiler sekmesiyle tek tanım), HHI (kategori kök grubu), kazanım oranı, fiyat artış hızı, kuyruk harcama,
    firmalar arası ortak tedarikçi."""
    return _calistir(portfoy, *secimde_suzgecsiz(year, company_id))        # 18G: seçim süzgeçten bağımsız


@router.get("/nakit")
def analiz_nakit(year: Optional[int] = None, company_id: Optional[int] = None):
    """Nakit ve vade: peşin/kart payı, aynı tedarikçide firmalara göre vade + işletme sermayesi etkisi, döviz payı,
    faturası gelmemiş yaşlandırma, faturalı-teslimsiz; ödeme tarihi / cari döküm kilitli."""
    return _calistir(nakit, *secimde_suzgecsiz(year, company_id))          # 19A2: seçim süzgeçten bağımsız (18G kuralı)


# ═══ TUR 7 · RİSK YAPISAL TÜRLERİ (M9) · ÖZET EK (M10) · BULGU AİLELERİ (M11) ══════════════════════════════
# Türler ASLA toplanmaz: her tür kendi biriminde (firma × kategori, sipariş, ürün). Üst çubuk Risk sayacı bu türleri
# SAYMAZ (KAPI kararı mesaj9/PUAN.md 2): sayaç /api/analytics/risk'in eski türlerinden kalır.
# Hesaplar mevcut yardımcılardan: _hhi (portföy), metrikler.tek_kaynak, icgoru._bekleyen/_tl_topla/_gun/_ayir,
# uyum.teklif_durumlu_kalemler/_siparisler/_yer_tutucu/onaylari_ayir, tasarruf.tasarruf, fiyat() endeksi, _doviz.

TAAHHUT_KOVALARI = [("0-30", 0, 30), ("31-60", 31, 60), ("61-90", 61, 90), ("90+", 91, None)]
ACIK_TAAHHUT_KURALI = (M.TANIM_BEKLEYEN + " (Risk 'Gecikmiş' ile aynı kalem kuralı) · tutar = kalemin tamamı (kısmen teslimde kalan miktar bilinmiyor) · TRY kur çevrimli, "
                       "kur yok hariç + sayılır · yaş = veri tarihi − sipariş dönem tarihi (sipariş tarihi, yoksa onay tarihi)")
TL_YIL_KURALI = "TL-yıl = açık taahhüt (TRY, kur çevrimli) × yaş (gün) ÷ 365 · faiz varsayılmaz · para ailelerine eklenmez"
KUR_SAPMA_KURALI = ("dövizli siparişin kuru, aynı para birimindeki siparişlerin kur medyanından 10×'tan fazla sapıyor "
                    "(icgoru.suphe_siniflamasi — tek 10× kuralı) · kur boş ya da ≤1,0 zaten 'kur yok' · tutar yeniden hesaplanmaz")
TED_EKLERI = {"as", "anonim", "sirketi", "sirket", "sti", "ltd", "limited", "san", "sanayi", "tic", "ticaret", "ve",
              "ith", "ihr", "ithalat", "ihracat", "paz", "pazarlama", "ltdsti", "inc", "co", "gmbh", "a", "s"}
TED_TEKRAR_KURALI = ("aynı normalleştirilmiş ad (Türkçe küçük harf, aksan katlama, noktalama ve şirket türü ekleri — A.Ş., "
                     "Ltd. Şti., San. Tic. … — atılır) taşıyan ayrı tedarikçi kayıtları (vergi no şemada tekil: aynı vkn iki kayıtta "
                     "olamaz, ölçüt yalnız ad) · "
                     "yalnız seçimdeki siparişlerde geçen tedarikçiler · kayıt sayar, tutar değil")


def _yas_kovasi(yas, kovalar):
    for ad, a, b in kovalar:
        if yas >= a and (b is None or yas <= b):
            return ad
    return None


def _hhi_kovalari(conn, flt, fp, esik, firmalar):
    """`{(firma, kök grup): [kova]}`: HHI toplanmaz, her tesis kendi kalemleriyle yeniden hesaplanır (aynı `_hhi`). Kapı kapalı
    ya da görünür tesis yoksa ek sorgu yok; yalnız yanıta giren (yoğun satırlı) firmalar hesaplanır."""
    kova = defaultdict(list)
    soz = etiket_sozlugu(conn)
    if not soz:
        return kova
    for cid in sorted(firmalar):
        ts = [r[0] for r in conn.execute(
            f"SELECT DISTINCT oi.tesis_id FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id "
            f"WHERE po.company_id = ? {flt}", [cid] + list(fp))]
        for t in _kova_sirasi(soz, ts):
            h = _hhi(conn, flt + " AND po.company_id = ? AND oi.tesis_id IS ?", list(fp) + [cid, t], esik)
            for r in h["satirlar"]:
                kova[(cid, r["grup_id"])].append(
                    {**_tesis_basligi(soz, t), **{k: r[k] for k in ("hhi", "tedarikci", "en_buyuk_pay_pct", "harcama_try",
                                                                    "baskin_tedarikci_id", "yogun")}})
    return kova


def _liste_gruplari(conn, liste):
    """Tur 90-A2: alan süzgecine uyan alımı olan (firma, kategori kök grubu) çiftleri — yoğunlaşma / kilit kişi LİSTESİ
    bununla daraltılır, HESAP hiçbir alan süzgeci olmadan (Tur 90, M.KAPSAM_HESAP_KURALI). liste=None → süzgeç yok (daraltma yok)."""
    if liste is None:
        return None
    ebeveyn, kok = _kok_haritasi(conn)
    lf, lp = liste
    return {(r[0], kok(r[1])) for r in conn.execute(
        f"SELECT DISTINCT po.company_id, p.category_id FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
        f"LEFT JOIN products p ON p.id = oi.product_id WHERE po.company_id IS NOT NULL {lf}", lp)
        if r[1] is not None and r[1] in ebeveyn}


def _firma_hhi(conn, flt, fp, esik, liste=None):
    """Yoğunlaşma: firma × kategori kök grubu HHI — portföy ekranının _hhi'si firma başına çağrılır (kopya yok).
    Tur 90: `flt`/`fp` HESAP kümesi (firma/yıl + yetki; alan süzgeci yok); `liste` (alan süzgeçli flt, fp) yalnız hangi firma × grup
    satırlarının listeleneceğini belirler — hiçbir alan süzgeci kategorinin öbür tedarikçilerini gizleyip sahte
    yoğunlaşma üretmesin."""
    gorunen = _liste_gruplari(conn, liste)
    # kalem satırıyla (LEFT JOIN): kalem kapsamlı süzgeç (`oi`) burada da geçerli; sipariş düzeyinde sonuç aynı
    firmalar = sorted(r[0] for r in conn.execute(
        f"SELECT DISTINCT po.company_id FROM purchase_orders po LEFT JOIN order_items oi ON oi.order_id = po.id "
        f"WHERE po.company_id IS NOT NULL {flt}", fp))
    if gorunen is not None:
        firmalar = [c for c in firmalar if any(c == g[0] for g in gorunen)]
    ad = _adlar(conn, "companies", firmalar)
    satir, kategorisiz, tedarikcisiz, kursuz = [], 0, 0, 0
    kural = None
    for cid in firmalar:
        h = _hhi(conn, flt + " AND po.company_id = ?", list(fp) + [cid], esik)
        if gorunen is not None:
            h["satirlar"] = [r for r in h["satirlar"] if (cid, r["grup_id"]) in gorunen]
        kural = h["kural"]
        kategorisiz += h["kategorisiz_kalem"]
        tedarikcisiz += h["tedarikcisiz_kalem"]
        kursuz += h["kur_yok"]
        satir += [{**r, "company_id": cid, "company_name": ad.get(cid)} for r in h["satirlar"]]
    yogun = sorted((r for r in satir if r["yogun"] and r["tedarikci"] >= 2), key=lambda r: (-r["hhi"], -r["harcama_try"], r["company_id"]))
    kova = _hhi_kovalari(conn, flt, fp, esik, {r["company_id"] for r in yogun})
    for r in yogun:
        r["tesis_kirilimi"] = kova.get((r["company_id"], r["grup_id"]), [])
    adli = satir + [y for ys in kova.values() for y in ys]
    ted = _adlar(conn, "suppliers", {r["baskin_tedarikci_id"] for r in adli})
    for r in adli:
        r["baskin_tedarikci"] = ted.get(r["baskin_tedarikci_id"])
    return {"sayi": len(yogun) if satir else None, "birim": "firma × kategori", "veri_yok": not satir,
            "satirlar": yogun, "hesaplanan_grup": len(satir), "esik": esik, "ayar": "analiz_hhi_yogun_esik",
            "kategorisiz_kalem": kategorisiz, "tedarikcisiz_kalem": tedarikcisiz, "kur_yok": kursuz,
            "kural": "firma başına " + (kural or "kategori kök grubu HHI") + " · en az 2 tedarikçi (tek tedarikçi = Tek kaynak türü, burada sayılmaz)"
                     + (" · " + M.KAPSAM_HESAP_KURALI if gorunen is not None else "")}


def dovizli_taahhut(conn, flt, fp):
    """Dövizli açık taahhüt: teslim bekleyen, para birimi TL olmayan kalemler. Para birimi AYRI (tutarlar toplanmaz);
    her para biriminde TRY karşılığı kur çevrimli, kur yok sayılır."""
    rows = conn.execute(f"""
        SELECT po.id AS order_id, po.company_id, oi.tesis_id, {M.para_birimi_sql()} AS cur, oi.amount_excl_tax AS tutar,
               {M.kalem_tl_sql()} AS tl, CASE WHEN {M.rate_missing_sql()} THEN 1 ELSE 0 END AS kursuz
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        WHERE {M.BEKLEYEN_KALEM} AND {M.yerel_degil_sql()} {flt}""", fp).fetchall()
    pb = defaultdict(lambda: {"tutar": 0.0, "tl": 0.0, "tl_var": 0, "kur_yok": 0, "tutar_yok": 0, "kalem": 0,
                              "siparis": set()})
    firma = defaultdict(lambda: defaultdict(float))
    firma_sip = defaultdict(set)
    for r in rows:
        g = pb[r["cur"]]
        g["kalem"] += 1
        g["siparis"].add(r["order_id"])
        firma_sip[r["company_id"]].add(r["order_id"])
        if r["tutar"] is None:
            g["tutar_yok"] += 1
        else:
            g["tutar"] += r["tutar"]
            firma[r["company_id"]][r["cur"]] += r["tutar"]
        if r["kursuz"]:
            g["kur_yok"] += 1
        elif r["tl"] is not None:
            g["tl"] += r["tl"]
            g["tl_var"] += 1
    ad = _adlar(conn, "companies", firma_sip)
    para = [{"currency": c, "tutar": _yuvarla(g["tutar"]), "tutar_try": _yuvarla(g["tl"]) if g["tl_var"] else None,
             "kur_yok": g["kur_yok"], "tutar_yok": g["tutar_yok"], "kalem": g["kalem"], "siparis": len(g["siparis"])}
            for c, g in pb.items()]
    para.sort(key=lambda r: (-(r["tutar_try"] or 0), r["currency"]))
    soz = etiket_sozlugu(conn)

    def olcu(ys):                   # para birimi başına Σ dolu tutar; karışık sipariş her tesisinde: Σ siparis firmayı aşabilir
        t = defaultdict(float)
        for y in ys:
            if y["tutar"] is not None:
                t[y["cur"]] += y["tutar"]
        return {"siparis": len({y["order_id"] for y in ys}), "tutarlar": {c: _yuvarla(v) for c, v in t.items()}}

    firma_kalem = defaultdict(list)
    for r in rows:
        firma_kalem[r["company_id"]].append(r)
    firmalar = [{"company_id": cid, "company_name": ad.get(cid), "siparis": len(s),
                 "tutarlar": {c: _yuvarla(v) for c, v in firma[cid].items()},
                 "tesis_kirilimi": _tesis_kirilimi(soz, firma_kalem[cid], olcu)} for cid, s in firma_sip.items()]
    firmalar.sort(key=lambda r: (-r["siparis"], r["company_id"] or 0))
    return {"sayi": len({r["order_id"] for r in rows}), "birim": "sipariş", "para_birimleri": para, "firmalar": firmalar,
            "tesis_kirilimi": _tesis_kirilimi(soz, rows, olcu), "kur_yok": sum(p["kur_yok"] for p in para),
            "kural": ("teslim bekleyen, para birimi TL olmayan kalemler · para birimi başına ayrı tutar; tutarlar para "
                      "birimleri arasında TOPLANMAZ · TRY karşılığı kalemin kendi kuruyla, kur yok hariç + sayılır")}


def _kilit_kisi(conn, flt, fp, admin, pay_esik, min_sip, liste=None):
    """Firma × kategori kök grubunda siparişlerin pay_esik'ten fazlası tek onaylayana ya da tek talep edene bağlı.
    Tur 90: `flt`/`fp` HESAP kümesi (firma/yıl + yetki; alan süzgeci yok); `liste` (alan süzgeçli) yalnız listelenecek firma × grubu
    belirler — hiçbir alan süzgeci grubun öbür onaylayan/talep edenini gizleyip sahte kilit kişi üretmesin."""
    gorunen = _liste_gruplari(conn, liste)
    from app.services.analytics import uyum as U
    ebeveyn, kok = _kok_haritasi(conn)
    kaynak = f"""FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN products p ON p.id = oi.product_id {talep_bag_join()} WHERE 1=1 {flt}"""
    rows = conn.execute(f"""
        SELECT DISTINCT po.id AS order_id, po.company_id, oi.tesis_id, po.approval_info, {talep_eden_sql(tj="tj")} AS requestor,
               p.category_id AS cid
        {kaynak}""", fp).fetchall()
    siparis, grup = {}, defaultdict(set)
    soz = etiket_sozlugu(conn)
    grup_kalem = defaultdict(list)
    # Tur 79: yalnız iptal kalemli tesis kovası açılmaz; firma × kategori satırı ve karışık kovanın sayacı aynı kalır (pay toplanmaz)
    gercek_kova = {(r["company_id"], kok(r["cid"]), r["tesis_id"]) for r in conn.execute(
        f"SELECT DISTINCT po.company_id AS company_id, p.category_id AS cid, oi.tesis_id AS tesis_id {kaynak} AND {M.IPTAL_DISI}", fp
    ) if r["cid"] is not None and r["cid"] in ebeveyn} if soz else set()

    def kilit_olcu(ys, rol, kisi):      # pay kovanın kendi paydasıyla, toplanmaz; firma satırındaki aynı kişi her tesiste sayılır
        bil = [i for i in {y["order_id"] for y in ys} if siparis[i][rol]]
        m = sum(1 for i in bil if kisi in siparis[i][rol])
        return {"pay_pct": round(m / len(bil) * 100, 1) if bil else None, "siparis": m, "bilinen_siparis": len(bil)}

    for r in rows:
        if soz and r["cid"] is not None and r["cid"] in ebeveyn and r["company_id"] is not None:
            grup_kalem[(r["company_id"], kok(r["cid"]))].append(r)
        if r["order_id"] not in siparis:
            gercek, _ = U.onaylari_ayir(r["approval_info"])
            siparis[r["order_id"]] = {"onaylayan": {(a["name"] or "").strip() for a in gercek} - {""},
                                      "talep_eden": {(r["requestor"] or "").strip()} - {""}}
        if r["cid"] is not None and r["cid"] in ebeveyn and r["company_id"] is not None:
            grup[(r["company_id"], kok(r["cid"]))].add(r["order_id"])
    ad = _adlar(conn, "companies", {c for c, _ in grup})
    satir, az = [], 0
    for (cid, g), ids in grup.items():
        if gorunen is not None and (cid, g) not in gorunen:
            continue
        if len(ids) < min_sip:
            az += 1
            continue
        for rol in ("onaylayan", "talep_eden"):
            bilinen = [i for i in ids if siparis[i][rol]]
            if len(bilinen) < min_sip:
                continue
            say = defaultdict(int)
            for i in bilinen:
                for kisi in siparis[i][rol]:
                    say[kisi] += 1
            kisi, n = max(say.items(), key=lambda kv: (kv[1], kv[0]))
            pay = n / len(bilinen) * 100
            if pay > pay_esik:
                satir.append({"company_id": cid, "company_name": ad.get(cid), "grup_id": g, "grup": ebeveyn[g][1],
                              "rol": rol, "pay_pct": round(pay, 1), "siparis": n, "bilinen_siparis": len(bilinen),
                              "kisi": kisi if admin else None,
                              "tesis_kirilimi": _tesis_kirilimi(
                                  soz, [y for y in grup_kalem[(cid, g)] if (cid, g, y["tesis_id"]) in gercek_kova],
                                  lambda ys: kilit_olcu(ys, rol, kisi))})
    satir.sort(key=lambda r: (-r["pay_pct"], -r["siparis"], r["company_id"], r["grup_id"], r["rol"]))
    # Tur 90-D: liste kümesi boşsa (süzgece uyan firma × grup yok — ör. alımı olmayan kullanıcıda "Benim verilerim")
    # veri yok, 0 DEĞİL — yoğunlaşma (_firma_hhi) ile aynı davranış
    veri_yok = not siparis or (gorunen is not None and not any(k in gorunen for k in grup))
    return {"sayi": None if veri_yok else len({(r["company_id"], r["grup_id"]) for r in satir}),
            "birim": "firma × kategori", "veri_yok": veri_yok, "satirlar": satir, "esik_pct": pay_esik,
            "min_siparis": min_sip, "ayarlar": ["risk_kilit_kisi_pay_pct", "risk_kilit_kisi_min_siparis"],
            "az_siparisli_grup": az, "kisi_adi": "gösterilir" if admin else "yalnız yönetici görür",
            "kural": (f"firma × kategori kök grubunda (en az {min_sip} sipariş) siparişlerin %{M.tr_sayi(pay_esik, 0)} "
                      "üstünde aynı kişi onay adımında (gerçek adım; yer tutucu sayılmaz) ya da talep eden · pay paydası "
                      "o rolü dolu siparişler" + (" · " + M.KAPSAM_HESAP_KURALI if gorunen is not None else ""))}


def _oynak_tek_kaynak(conn, year, company_id, ks, cv_esik, min_alim):
    """Tek kaynak (metrikler.tek_kaynak — Risk ile aynı küme) ürünlerinde birim fiyatın değişim katsayısı (std/ort)."""
    import statistics
    tk = M.tek_kaynak(conn, year, company_id, suzgecli=True)
    tek = {r["product_id"]: r for r in tk["rows"]}
    grup = defaultdict(list)
    for k in ks:
        if k["product_id"] in tek and I._fiyatli(k):
            grup[_anahtar(k)].append(k)
    urun = {}
    for key, xs in grup.items():            # ürün başına en çok alımlı (para birimi, birim) anahtarı
        if key[0] not in urun or (sum(not I.iptal_kalem(x) for x in xs)
                                  > sum(not I.iptal_kalem(x) for x in urun[key[0]][1])):
            urun[key[0]] = (key, xs)
    satir, az, supheli = [], 0, 0
    for pid, (key, xs) in urun.items():
        temiz, sup, belirsiz = I._ayir(xs)
        supheli += len(sup) + len(belirsiz)
        if len(temiz) < min_alim:
            az += 1
            continue
        ps = [x["unit_price"] for x in temiz]
        ort = statistics.fmean(ps)
        cv = statistics.pstdev(ps) / ort * 100
        if cv > cv_esik:
            satir.append({"product_id": pid, "product_name": tek[pid].get("product_name"),
                          "supplier_id": tek[pid].get("supplier_id"), "supplier_name": tek[pid].get("supplier_name"),
                          "currency": key[1], "cv_pct": round(cv, 1), "alim": len(temiz),
                          "supheli_disi": len(sup) + len(belirsiz)})
    satir.sort(key=lambda r: (-r["cv_pct"], r["product_id"]))
    veri_yok = bool(tk["basis"].get("no_data"))
    return {"sayi": None if veri_yok else len(satir), "birim": "ürün", "veri_yok": veri_yok, "satirlar": satir,
            "tek_kaynak_urun": len(tek), "az_alimli_urun": az, "supheli_disi_kalem": supheli, "esik_pct": cv_esik,
            "min_alim": min_alim, "ayarlar": ["risk_oynak_cv_pct", "risk_oynak_min_alim"],
            "kural": (f"tek kaynak ürününde ({tk['basis']['tanim']}) birim fiyat değişim katsayısı (std ÷ ortalama, "
                      f"basit) > %{M.tr_sayi(cv_esik, 0)} · en az {min_alim} alım · ürünün en çok alımlı para birimi + "
                      "ölçü birimi · 10× şüpheli ve belirsiz alım hesaba girmez")}


# T12D: katalogda sütunu olan kilidin gereken/neden metni KATALOGDAN gelir (_kilitliler) — sabit "X olmadan" metni
# veri yüklenince yalan olur (T12C notu). Yalnız katalogda karşılığı olmayan kilit (iade: sütun yok) sabit metin taşır.
RISK_KILITLI = [
    {"key": "gercek_gecikme", "baslik": "Gerçek gecikme", "sutun": "soz_teslim_tarihi", "analiz": "gercek_otif",
     "tur": None},
    {"key": "bakiye_riski", "baslik": "Bakiye riski", "sutun": "tedarikci_bakiye", "tur": "cari"},
    {"key": "bekleyen_talep", "baslik": "Bekleyen talep", "sutun": "talep_dokumu", "tur": "talep"},
    {"key": "iade_riski", "baslik": "İade riski", "gereken": "İade irsaliyesi", "sutun": None, "tur": None,
     "neden": "iade kaydı olmadan tedarikçi iade oranı hesaplanmaz"},
]


def _katalog_kilidi(k: dict, kat: dict) -> dict:
    """Kilitli kartın 'gereken' ve 'neden' metni katalogdaki sütun/analiz durumundan (T12D; tek kaynak capabilities).
    Sütun yoksa → "<sütun etiketi> yüklenmedi"; sütun var ama bu ekran/analiz hesabı yoksa → katalog kilit nedeni
    (HESAP_YOK_NEDENI, "sütun var, analiz bu sürümde yok"). Katalogda karşılığı olmayan ya da nedeni veriden süzülerek
    doğru olan kart (şablonda 'neden' var) şablon metnini taşır."""
    c = next((x for x in kat["sutunlar"] if x["key"] == k.get("sutun")), None)
    if c is None or "neden" in k:     # şablon kendi nedenini taşıyorsa (katalogsuz ya da veriden süzülen kart) dokunulmaz
        return {}
    a = next((x for x in kat["analizler"] if x["key"] == k.get("analiz")), None) if k.get("analiz") else None
    if c["durum"] in ("var", "kismi"):
        # sütun yüklü ama kart bu sürümde hesaplanmıyor: kataloğun kilit nedeni (analiz bağlıysa onun kilit_nedeni)
        neden = (a or {}).get("kilit_nedeni") or CAP.HESAP_YOK_NEDENI
    else:
        neden = f"{_gorunen_etiket(c['label'])} yüklenmedi"
    return {"gereken": _gorunen_etiket(c["label"]), "neden": neden, "sutun_durumu": c["durum"]}


def _gorunen_etiket(label: str) -> str:
    """Katalog sütun etiketindeki iç not ("… (tablo hazır)") kullanıcıya giden kilit metnine girmez."""
    return re.sub(r"\s*\(tablo hazır\)\s*$", "", label or "")


def _kilitliler(sablon, kat: Optional[dict] = None):
    out = []
    for k in sablon:
        kd = kapsam_disi_durumu(k["tur"]) if k["tur"] else None
        k = {**k, **(_katalog_kilidi(k, kat) if kat else {})}
        out.append({**k, "neden": kd["neden"] if kd else k.get("neden"), "kapsam_disi": bool(kd)})
    return out


def risk_turleri(conn, year: Optional[int], company_id: Optional[int], admin: bool = False) -> dict:
    """Risk türleri hesabı. Önbellekli (T17D hız): anahtarda yönetici bayrağı da var (kişi adı yalnız yöneticiye)."""
    return I.onbellekli("risk_turleri", I.suzgec_anahtari(year, company_id, bool(admin)),
                        lambda: _risk_turleri_hesapla(conn, year, company_id, admin))


def _risk_turleri_hesapla(conn, year: Optional[int], company_id: Optional[int], admin: bool = False) -> dict:
    flt, fp = po_filter(year, company_id, kalem="oi")       # Tur 37-H: yardımcıların hepsi `oi` kalem satırı üzerinde
    # Tur 90 (M.KAPSAM_HESAP_KURALI): yoğunlaşma ve kilit kişi HESABI hiçbir alan süzgeci olmadan (şirket geneli)
    liste = (flt, fp) if M.liste_suzgeci_var() else None
    hf, hp = po_filter(year, company_id, kalem="oi", alanlar=M.hesap_liste_alanlari()[0]) if liste else (flt, fp)
    ks = _kalemler(conn, year, company_id)
    basis = _ortak_basis(conn, year, company_id, ks)
    _tesis_kurali_ekle(basis, etiket_sozlugu(conn))
    dt = dovizli_taahhut(conn, flt, fp)
    dt.update({"sayi": None, "veri_yok": True} if not ks else {"veri_yok": False})
    return {
        "turler": {
            "yogunlasma": _firma_hhi(conn, hf, hp, M.ayar(conn, "analiz_hhi_yogun_esik"), liste=liste),
            "dovizli_taahhut": dt,
            "kilit_kisi": _kilit_kisi(conn, hf, hp, admin, M.ayar(conn, "risk_kilit_kisi_pay_pct"),
                                      M.ayar(conn, "risk_kilit_kisi_min_siparis"), liste=liste),
            "oynak_tek_kaynak": _oynak_tek_kaynak(conn, year, company_id, ks, M.ayar(conn, "risk_oynak_cv_pct"),
                                                  M.ayar(conn, "risk_oynak_min_alim")),
        },
        # T13D: söz verilen teslim tarihi yüklüyse gecikme hesaplanır (tedarikçi/kalem çekmecesi) — kart "kilitli" DEMEZ
        "kilitli": _kilitliler([k for k in RISK_KILITLI if k["key"] != "gercek_gecikme" or not _termin_var(ks)],
                               CAP.katalog(conn, year, company_id)),
        "kural": ("türler farklı birimde sayılır (firma × kategori, sipariş, ürün) ve TOPLANMAZ; üst çubuk Risk sayacına "
                  "girmez (sayaç yalnız işlem gerektiren eski türler)"),
        "sayaca_girer": False,
        "basis": basis,
    }


# ─── Özet ek (M10) ──────────────────────────────────────────────────────────────────────────────────

def acik_taahhut(ks, ref):
    """Teslim bekleyen kalemler: TRY (kur çevrimli) toplam + yaş kovaları. Kapsamda kalem yoksa null (veri yok)."""
    bos = not ks
    xs = [k for k in ks if I._bekleyen(k)]
    kova = {ad: [] for ad, _, _ in TAAHHUT_KOVALARI}
    tarihsiz = []
    for x in xs:
        yas = I._gun(x["donem_tarihi"], ref) if ref and x["donem_tarihi"] else None
        if yas is None or yas < 0:
            tarihsiz.append(x)
            continue
        kova[_yas_kovasi(yas, TAAHHUT_KOVALARI)].append(x)

    def ozet(ad, ys):
        tl, kursuz, tutarsiz = I._tl_topla(ys)
        return {"kova": ad, "kalem": len(ys), "siparis": len({y["order_id"] for y in ys}),
                "tutar_try": _yuvarla(tl) if ys else (None if bos else 0.0), "kur_yok": kursuz, "tutar_yok": tutarsiz}

    tl, kursuz, tutarsiz = I._tl_topla(xs)
    return {"toplam_try": _yuvarla(tl) if xs else (None if bos else 0.0), "kalem": len(xs),
            "siparis": len({x["order_id"] for x in xs}), "kur_yok": kursuz, "tutar_yok": tutarsiz, "veri_yok": bos,
            "kovalar": [ozet(ad, kova[ad]) for ad, _, _ in TAAHHUT_KOVALARI], "tarih_yok": ozet("tarih yok", tarihsiz),
            "reference_date": ref, "reference_rule": M.REF_KURALI, "kural": ACIK_TAAHHUT_KURALI}


def tl_yil(ks, ref):
    """Nakit: açık taahhüt × yaş (TL-yıl). Sipariş başına; kur yok / tarih yok hariç + sayılır."""
    sip = defaultdict(lambda: {"tl_yil": 0.0, "tl": 0.0, "yas": None, "no": None})
    kursuz = tarihsiz = tutarsiz = acik = 0
    for x in (k for k in ks if I._bekleyen(k)):
        acik += 1
        yas = I._gun(x["donem_tarihi"], ref) if ref and x["donem_tarihi"] else None
        if yas is None or yas < 0:
            tarihsiz += 1
            continue
        if x["tl"] is None:
            kursuz += x["kur"] is None
            tutarsiz += x["kur"] is not None          # kuru var, tutarı boş: ayrı sayaç (T8B B3)
            continue
        s = sip[x["order_id"]]
        s["tl_yil"] += x["tl"] * yas / 365
        s["tl"] += x["tl"]
        s["yas"] = yas
        s["no"] = x["order_no"]
    satir = [{"order_id": o, "order_no": s["no"], "tl_yil": round(s["tl_yil"], 2), "tutar_try": round(s["tl"], 2),
              "yas": s["yas"]} for o, s in sip.items()]
    satir.sort(key=lambda r: (-r["tl_yil"], r["order_id"]))
    # acik_siparis: Özet 'Açık taahhüt' ile AYNI küme (I._bekleyen) — Bulgular sayısı budur (Tur 17 şüphe: 2.166 ↔
    # 2.167 farkı, TL-yılı hesaplanamayan — açık kalemlerinin hepsi kursuz/tarihsiz — siparişin düşmesiydi)
    acik_sip = {x["order_id"] for x in ks if I._bekleyen(x)}
    return {"tl_yil": round(sum(s["tl_yil"] for s in sip.values()), 2) if sip else None, "siparis": len(sip),
            "acik_siparis": len(acik_sip),
            "kur_yok": kursuz, "tarih_yok": tarihsiz, "tutar_yok": tutarsiz, "acik_kalem": acik, "satirlar": satir, "reference_date": ref, "kural": TL_YIL_KURALI}


def _termin_var(ks) -> bool:
    return any(k["promised_date"] not in (None, "") for k in ks)


def _zamaninda(ks, ref, tol: Optional[float] = None, tol_metni: str = "") -> dict:
    """Özet 'Zamanında ve tam' = ZAMANINDA VE TAM TESLİM (OTIF) — TEK tanım I.termin_ozeti (karne 'Zamanında', içgörü
    'gerçek OTIF', firma göstergeleri ve karşılaştır AYNI sayıyı gösterir; Tur 17 H1). Tamlık aranmayan eski
    'güvenilirlik' oranı ayrı alanda (`guvenilirlik_pct`) kalır, başlıkta gösterilmez."""
    o = I.termin_ozeti(ks, ref, tol)
    n = o["degerlendirilen"]
    return {"pct": o["otif_pct"], "zamaninda_kalem": o["zamaninda_tam"] if n else None,
            "degerlendirilen_kalem": n, "haric": o["haric"], "reference_date": ref,
            "guvenilirlik_pct": o["guvenilirlik_pct"], "ad": I.OTIF_ADI, "miktar_sapma": o["miktar_sapma"],
            "kural": f"{I.OTIF_KURALI} · {I.TERMIN_KURALI}" + (f" · {tol_metni}" if tol_metni else "")}


def _tam_teslim(conn, flt, fp):
    """Tur 47 B: tam = metrikler.tam_teslim_sql (tolerans Ayarlar'dan) — oran ve sayılar AYNI ifadeden. Teslim alınmış
    (OK/Kısmen/Fazla) ama toleransın dışında kalan kalem fazla / eksik teslim olarak ayrıca sayılır."""
    from app.filters import otif_miktarsiz_sql, otif_missing_sql, otif_n_sql, otif_sql, delivery_known_sql
    tol = M.miktar_toleransi(conn)
    known = f"{delivery_known_sql()} AND {M.IPTAL_DISI} AND NOT {M.miktar_sifirdan_buyuk_degil_sql()}"
    alindi = f"oi.delivery_status IN ('OK', 'Kısmen', 'Fazla') AND {M.IPTAL_DISI}"
    sinif = M.miktar_sapma_sql("oi", tol)
    r = conn.execute(f"""SELECT {otif_sql(tol=tol)} AS pct, {otif_n_sql()} AS bilinen,
               COALESCE(SUM(CASE WHEN {known} AND {M.tam_teslim_sql("oi", tol)} THEN 1 ELSE 0 END), 0) AS tam,
               {otif_missing_sql()} AS bos, {otif_miktarsiz_sql()} AS miktarsiz,
               COALESCE(SUM(CASE WHEN {alindi} AND {sinif} = 'fazla' THEN 1 ELSE 0 END), 0) AS fazla,
               COALESCE(SUM(CASE WHEN {alindi} AND {sinif} = 'eksik' THEN 1 ELSE 0 END), 0) AS eksik
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id WHERE 1=1 {flt}""", fp).fetchone()
    return {"pct": _yuvarla(r["pct"], 1), "tam_kalem": r["tam"] if r["bilinen"] else None,
            "bilinen_kalem": r["bilinen"], "durum_bos_kalem": r["bos"], "miktar_yok_kalem": r["miktarsiz"],
            "fazla_teslim_kalem": r["fazla"], "eksik_teslim_kalem": r["eksik"],
            "tolerans_pct": M.ayar(conn, "miktar_toleransi_yuzde"),
            "ad": TAM_TESLIM_ADI, "kural": f"{TAM_TESLIM_KURALI} · {M.tolerans_metni(conn)} · fazla/eksik teslim: "
                                          "teslim alınmış (OK/Kısmen/Fazla) kalemden tolerans dışında kalan"}


def kontrol_parcasi(k, sip) -> str:
    """Kalemin kontrol parçası (TEK tanım — Özet 'kontrol altında' ve Yönetici Göstergeleri 'kural dışı harcama'):
    teklif bağı (uyum) × siparişin gerçek onay adımı (yer tutucu sayılmaz). Olası teklif (yalnız pencere; uyum ile aynı
    anlam: ne teklifli ne teklifsiz) ayrı 'olasi' parçası — teklifsiz parçalara düşmez (denetim siparis-kimlik B2)."""
    onayli = bool(sip[k["order_id"]]["onay"][0])
    d = k["_teklif"]
    return (d if d in ("baglanamaz", "olasi", "evrak_disi") else
            ("teklifli_onayli" if onayli else "yalniz_teklifli") if d == "teklifli" else
            ("yalniz_onayli" if onayli else "ikisi_yok"))


def kontrol_altinda(conn, year, company_id):
    """Kontrol altındaki harcama = teklifli (uyum teklif bağı) ∩ onay kayıtlı (gerçek onay adımı; yer tutucu sayılmaz)."""
    from app.services.analytics import uyum as U
    ks, tq, kapsama = U.teklif_durumlu_kalemler(conn, year, company_id)
    kd = kapsam_disi_durumu("teklif")
    kilit = U._teklif_kilidi(ks, kapsama, sum(t.satir for t in tq.values()))
    kural = ("kalem tutarı (TRY, kur çevrimli) teklif bağına (" + U.TEKLIF_BAGI_KURALI + ") ve siparişin gerçek onay "
             "adımına göre dört parça; bağ sınanamayan kalem ve olası teklifli kalem (yalnız pencere; teklifli de "
             "teklifsiz de sayılmaz) ayrı · pay paydası tutarı bilinen tüm kalemler")
    if not ks:
        return {"durum": "veri_yok", "neden": "bu seçimde kalem yok", "pct": None, "parcalar": None, "kural": kural}
    kp = kapsama or {}            # çağıran/test kapsamayı vermeyebilir (None) — evrak kapsamı yok sayılır
    if kp.get("evrak_veri_yok") and not kd:   # Tur 45-E: tüm kalemler teklif analizi dışındaki evrak tipinde
        return {"durum": "veri_yok", "neden": kp["evrak_veri_yok"], "pct": None, "parcalar": None,
                "kural": f"{kural} · {kp['evrak_kapsami']['kural']} · {kp['evrak_kapsami']['not']}"}
    if kd or kilit:
        return {"durum": "kapsam_disi" if kd else "kilitli", "neden": kd["neden"] if kd else kilit, "pct": None,
                "parcalar": None, "kural": kural}
    sip = U._siparisler(ks)
    parca = {p: {"tutar_try": 0.0, "kalem": 0} for p in ("teklifli_onayli", "yalniz_onayli", "yalniz_teklifli",
                                                         "ikisi_yok", "baglanamaz", "olasi")}
    kursuz = tutarsiz = 0
    disi = {"tutar_try": 0.0, "kalem": 0}     # Tur 45-E: teklif analizi kapsamı dışındaki evrak tipi — paya girmez
    for k in ks:
        if k.get("_teklif") == "evrak_disi":
            disi["kalem"] += 1
            disi["tutar_try"] += k["tl"] or 0.0
            continue
        if k["tl"] is None:
            kursuz += k["kur"] is None
            tutarsiz += k["kur"] is not None
            continue
        p = kontrol_parcasi(k, sip)
        parca[p]["tutar_try"] += k["tl"]
        parca[p]["kalem"] += 1
    toplam = sum(p["tutar_try"] for p in parca.values())
    for p in parca.values():
        p["tutar_try"] = round(p["tutar_try"], 2)
    ek = kp.get("evrak_kapsami")
    if ek:
        kural = f"{kural} · {ek['kural']} · {ek['not']} (pay paydasına girmez)"
    return {"durum": "hesaplandi", "neden": None, "pct": _pay(parca["teklifli_onayli"]["tutar_try"], toplam),
            "toplam_try": round(toplam, 2), "parcalar": parca, "kur_yok": kursuz, "tutar_yok": tutarsiz, "kural": kural,
            **({"evrak_disi": {"tutar_try": round(disi["tutar_try"], 2), "kalem": disi["kalem"]}} if ek else {})}


def gerceklesen_tasarruf(conn, year, company_id, urunler=None):
    """(MEDYAN aday teklif − sipariş birim fiyatı) × miktar — tasarruf.tasarruf'un kalemleri (aynı teklif bağı, aynı
    para birimi/birim, 10× teklif dışı); kazanan biliniyorsa en az 1 RAKİP teklifli kalem (Tur 81: yalnız kendi teklifi olan
    kalem kıyas değildir, dışarıda kalır, `rakipsiz_kalem` sayılır), kazanan bilinmiyorsa eskisi gibi en az 2 aday teklifli
    kalem. Para birimi başına; TRY ayrı.
    RF: taban ortalamadan medyana (tasarım m26: "Sağlanan: medyan teklif − seçilen teklif"); Teklifler, Özet, kategori
    paneli ve hazır rapor bu TEK işlevi çağırır. `urunler` (Tur 36-E kategori paneli): verilirse yalnız bu ürünler."""
    from app.services.analytics import tasarruf as T
    t = T.tasarruf(conn, year, company_id)
    # Tur 17 H7: bu ölçü "tasarruf" DEĞİLDİR (eksi olabilir) — adı T.ORTALAMA_TEKLIF_FARKI_ADI; "tasarruf" adı yalnız
    # T.TASARRUF_ADI tanımına (en ucuz teklife göre fırsat) verilir.
    # Tur 91-D S4: adaylar kalemin para birimine TL karşılığıyla çevrilmiş tekliflerdir (M.teklif_cevir, kıyas tarihi sipariş
    # tarihi); toplam kalemin para birimi başına kalır (para birimleri birbirine toplanmaz)
    kural = ("taban: medyan teklif (kalemin kıyas setindeki: talep bağı, önceki teklif ya da peş peşe alım seti; aynı "
             "birimdeki, 10× dışı teklifler; başka para birimli teklif TL karşılığıyla kalemin para birimine çevrilmiş — "
             "sipariş günü kuru, yoksa teklif tarihindeki kur; kuru olmayan teklif girmez) · "
             "kalem başına (medyan teklif − sipariş birim fiyatı) × miktar, eksi değer dahil (eksi = medyan teklifin "
             "üstünde alındı) · en az 1 rakip teklifli kalem (yalnız kendi teklifi olan kalem girmez; kazanan bilinmiyorsa en az "
             "2 aday teklif) · toplam kalemin para birimi başına (para birimleri birbirine toplanmaz) · pazarlık kaydı yok · "
             "iptal kalem hariç")
    if t.get("kapsam_disi"):
        return {"durum": "kapsam_disi", "neden": t["kapsam_disi"]["neden"], "try": None, "doviz": [], "kural": kural}
    soz = etiket_sozlugu(conn)
    # Tasarruf kalem üstünde doğar: tesisi siparişin kalemi. Kapı kapalıyken okunmaz; atanmamış kalem kendi kovasında.
    kalem_tesis = ({r[0]: r[1] for r in conn.execute("SELECT id, tesis_id FROM order_items WHERE tesis_id IS NOT NULL")}
                   if soz else {})
    pb = defaultdict(lambda: {"tutar": 0.0, "kalem": 0, "urun": set(), "tesis": defaultdict(lambda: [0.0, 0])})
    rakipsiz = 0
    for k in t["items"]:
        if urunler is not None and k["product_id"] not in urunler:
            continue
        rakipli = k.get("min_quote_price") is not None      # min_quote_price rakiplerin en ucuzu: yoksa kıyas değildir, sayılır
        # Rakip şartı kazanan biliniyorsa aranır; kazananı bilinmeyen kalemde (eşleşme fiyat/belirsiz/yok) en az 2 aday kuralı sürer
        if (k["candidate_quotes"] < 2) if k.get("secilen_eslesme") in (None, "fiyat", "belirsiz", "yok") else not rakipli:
            rakipsiz += not rakipli
            continue
        g = pb[k["currency"]]
        g["tutar"] += (k["median_quote_price"] - k["unit_price"]) * k["quantity"]
        g["kalem"] += 1
        g["urun"].add(k["product_id"])
        kova = g["tesis"][kalem_tesis.get(k["item_id"])]
        kova[0] += (k["median_quote_price"] - k["unit_price"]) * k["quantity"]
        kova[1] += 1
    out = {c: {"currency": c, "tutar": round(g["tutar"], 2), "kalem": g["kalem"], "urun": len(g["urun"]),
               **({"tesis_kirilimi": kirilim_sirala(kirilim_satiri(soz, tid, {"tutar": round(v[0], 2), "kalem": v[1]})
                                                    for tid, v in g["tesis"].items())} if soz else {})}
           for c, g in pb.items()}
    ek = (t.get("basis") or {}).get("evrak_kapsami")
    if ek:                                    # 45-E2 S2: evrak kuralı dayanakta; kapsamda kalem yoksa gerekçe O
        kural = f"{kural} · {ek['kural']} · {ek['not']}"
    if rakipsiz:
        kural = f"{kural} · {rakipsiz} kalemde rakip teklifi yok, farka girmedi"
    return {"durum": "hesaplandi" if out else "veri_yok", "ad": T.ORTALAMA_TEKLIF_FARKI_ADI,
            "neden": None if out else (t.get("veri_yok") or "rakip teklifli, siparişe bağlanan kalem yok"),
            "rakipsiz_kalem": rakipsiz,
            "try": out.get("TL"), "doviz": sorted((v for c, v in out.items() if c != "TL"), key=lambda v: v["currency"]),
            "eslesen_kalem": t["basis"].get("items_matched"), "kural": kural}


# T12D: gereken/neden katalogdan (_kilitliler); yıldan yıla kartı yalnız önceki yıl verisi YOKKEN listeye girer
OZET_KILITLI = [
    {"key": "zamaninda", "baslik": "Zamanında ve tam", "sutun": "soz_teslim_tarihi", "analiz": "gercek_otif", "tur": None},
    {"key": "butce", "baslik": "Bütçe – gerçekleşen", "sutun": "masraf_merkezi_butce", "tur": None},
    # veriden süzülür (ozet_ek): kart yalnız önceki yıl verisi yokken görünür → metni tanım gereği doğru, katalogdan gelmez
    {"key": "yildan_yila", "baslik": "Yıldan yıla", "gereken": "Önceki yıl siparişleri", "sutun": "onceki_yillar",
     "tur": None, "neden": "önceki yıl verisi yok · karşılaştırma çizilmez (X1)"},
]


def ozet_ek(conn, year: Optional[int], company_id: Optional[int]) -> dict:
    """Özet ek hesabı. Önbellekli (T17D hız): anahtar veri sürümü + yetki + süzgeç, sonuç kopya döner."""
    return I.onbellekli("ozet_ek", I.suzgec_anahtari(year, company_id), lambda: _ozet_ek_hesapla(conn, year, company_id))


def _ozet_ek_hesapla(conn, year: Optional[int], company_id: Optional[int]) -> dict:
    flt, fp = po_filter(year, company_id, kalem="oi")       # Tur 37-H: yardımcıların hepsi `oi` kalem satırı üzerinde
    ks = _kalemler(conn, year, company_id)
    basis = _ortak_basis(conn, year, company_id, ks)
    _tesis_kurali_ekle(basis, etiket_sozlugu(conn))
    F = fiyat(conn, year, company_id)
    tl = next((s for s in F["endeks"]["seriler"] if s["currency"] == "TL"), None)
    kilitli = [k for k in OZET_KILITLI if k["key"] != "yildan_yila" or not basis["karsilastirma"]["onceki_yil_verisi"]]
    termin = _termin_var(ks)
    if termin:          # T13D: söz verilen teslim tarihi yüklü → "Zamanında" yarısı hesaplanır, kilit kartı düşer
        kilitli = [k for k in kilitli if k["key"] != "zamaninda"]
    return {
        "teslim": {"tam_teslim": _tam_teslim(conn, flt, fp),
                   "zamaninda": (_zamaninda(ks, M.ref_date_firma(conn, company_id), M.miktar_toleransi(conn),
                                            M.tolerans_metni(conn)) if termin else "kilitli"),
                   "not": ("'Zamanında ve tam' termine göre (OTIF); 'Tam teslim' termine bakmaz — iki ayrı ölçü"
                           if termin else "termin sütunu yok: yalnız 'Tam teslim' (termine bakmaz) ölçülür; "
                                          "'Zamanında ve tam' kilitli")},
        "acik_taahhut": acik_taahhut(ks, M.ref_date_firma(conn, company_id)),
        "dovizli_taahhut": dovizli_taahhut(conn, flt, fp),
        "kontrol": kontrol_altinda(conn, year, company_id),
        "tasarruf": gerceklesen_tasarruf(conn, year, company_id),
        "enflasyon": {"endeks_son": tl["son"] if tl else None, "degisim_pct": tl["degisim_pct"] if tl else None,
                      "urun": tl["urun"] if tl else None,
                      "diger_seriler": [s["currency"] for s in F["endeks"]["seriler"] if s["currency"] != "TL"],
                      "kural": F["endeks"]["kural"] + " (Fiyat ekranı endeksi, TRY serisi)"},
        "doviz": _doviz(conn, flt, fp),
        # seçimde kalem yoksa "0 kayıt" değil veri yok (T8B B2; Bulgular'daki kur-sapmasi ile aynı)
        "kur_sapmasi": ({"sayi": None, "birim": "sipariş", "veri_yok": True} if not ks else
                        {"sayi": kur_sapmasi(conn, flt, fp)["sayi"], "birim": "sipariş", "veri_yok": False}),
        "kilitli": _kilitliler(kilitli, CAP.katalog(conn, year, company_id)),
        "basis": basis,
    }


# ─── Veri kalitesi (M11) — KAYIT sayar, tutar değil ─────────────────────────────────────────────────

def kur_sapmasi(conn, flt, fp):
    # T17C: kur satır düzeyinde — siparişin her farklı (para birimi, geçerli kur) çifti bir kayıt (çoğunlukla 1)
    rows = conn.execute(f"""
        SELECT DISTINCT po.id AS order_id, po.order_no, po.company_id, po.supplier_id, {M.para_birimi_sql()} AS cur,
               {M.kalem_kur_sql()} AS kur
        FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id
        WHERE {M.yerel_degil_sql()} AND {M.kur_gecerli_sql()} AND {M.IPTAL_DISI} {flt}   -- Tur 41 D: iptal kalem kuru yok
        ORDER BY po.id""", fp).fetchall()
    grup = defaultdict(list)
    for r in rows:
        grup[r["cur"]].append(dict(r))
    satir, belirsiz = [], 0
    for cur, xs in grup.items():
        sinif, med = I.suphe_siniflamasi([x["kur"] for x in xs])
        belirsiz += sum(1 for s in sinif if s == "belirsiz")
        satir += [{**x, "medyan": med} for x, s in zip(xs, sinif) if s == "supheli"]
    satir.sort(key=lambda r: (r["cur"], r["order_id"]))
    return {"sayi": len(satir), "birim": "sipariş", "satirlar": satir, "kurlu_siparis": len({r["order_id"] for r in rows}),
            "belirsiz": belirsiz, "kural": KUR_SAPMA_KURALI}


def ted_ad_anahtari(ad) -> str:
    import re
    from app.services.categories import fold
    parca = [p for p in re.split(r"[^0-9a-z]+", fold(ad or "")) if p and p not in TED_EKLERI]
    return " ".join(parca)


def tedarikci_tekrari(conn, flt, fp):
    ids = [r[0] for r in conn.execute(
        f"SELECT DISTINCT po.supplier_id FROM purchase_orders po WHERE po.supplier_id IS NOT NULL "
        f"AND {M.siparis_iptal_degil_sql()} {flt}", fp)]                  # Tur 41 D: tamamı iptal sipariş sayılmaz
    ted = {}
    for i in range(0, len(ids), 900):
        part = ids[i:i + 900]
        for r in conn.execute(f"SELECT id, name FROM suppliers WHERE id IN ({','.join('?' * len(part))})", part):
            ted[r["id"]] = dict(r)
    kok = {i: i for i in ted}

    def bul(i):
        while kok[i] != i:
            kok[i] = kok[kok[i]]
            i = kok[i]
        return i

    ilk = {}
    for i in sorted(ted):
        a = ted_ad_anahtari(ted[i]["name"])
        if not a:
            continue
        if a in ilk:
            kok[bul(i)] = bul(ilk[a])
        else:
            ilk[a] = i
    kume = defaultdict(list)
    for i in ted:
        kume[bul(i)].append(i)
    kumeler = sorted((sorted(v) for v in kume.values() if len(v) > 1), key=lambda v: (-len(v), v[0]))
    return {"sayi": sum(len(v) for v in kumeler), "birim": "kayıt", "kume": len(kumeler),
            "kumeler": [[{"supplier_id": i, "supplier_name": ted[i]["name"]} for i in v] for v in kumeler],
            "tedarikci": len(ted), "kural": TED_TEKRAR_KURALI}


@router.get("/risk-turleri")
def analiz_risk_turleri(year: Optional[int] = None, company_id: Optional[int] = None,
                        user: dict = Depends(get_current_user)):
    """Risk yapısal türleri (M9): yoğunlaşma (firma × kategori HHI), dövizli açık taahhüt (para birimi ayrı), kilit kişi
    (kişi adı yalnız yönetici), oynak tek kaynak + kilitli türler. Türler toplanmaz; üst çubuk Risk sayacına girmez."""
    year, company_id = secimde_suzgecsiz(year, company_id)          # 18G: seçim süzgeçten bağımsız
    conn = get_db()
    try:
        return risk_turleri(conn, year, company_id, admin=yonetici_mi(user))
    finally:
        conn.close()


@router.get("/ozet-ek")
def analiz_ozet_ek(year: Optional[int] = None, company_id: Optional[int] = None):
    """Özet ek (M10): tam teslim (zamanında kilitli), açık taahhüt + yaş, dövizli taahhüt, kontrol altındaki harcama,
    gerçekleşen tasarruf, fiyat enflasyonu, döviz maruziyeti, kur sapması sayısı; bütçe/yıldan yıla kilitli."""
    # Tur 20-D: seçim süzgeçten bağımsız (18G) — yıl seçimde düşmüyordu: `basis` ve `kilitli` (yıldan yıla) yıla göre değişti
    return _calistir(ozet_ek, *secimde_suzgecsiz(year, company_id))


# ═══ TUR 15D · MESAJ 14 — Risk › Gecikmiş açık kalem · firma göstergeleri (Performans / Nakit ve vade) ═══════════
# Tanımlar YENİ DEĞİL: icgoru.termin_sinifi / termin_ozeti / kapanma_ozeti / _faturasiz / fatura_farki_ozeti /
# mukerrer_fatura_gruplari (T13D) ve icgoru.gecikmis_kalem_ozeti. Veri tarihi = kapsamın veri tarihi (ref_date_firma):
# sekme içi tedarikçi/firma süzgeci ALTKÜMEDİR (aynı veri tarihi), sayılar toplamla çelişmez.
GECIKMIS_ILK = 50


def _tesis_basligi(soz, t) -> dict:
    """Kırılım kovası başlığı; atanmamış kalemler kendi kovasında durur, etiketi sabittir."""
    return {"tesis_id": None, "tesis": ATANMAMIS_ETIKET} if t is None else tesis_alanlari(soz, t)


def _kova_sirasi(soz, ts) -> list:
    return sorted(ts, key=lambda t: (t is None, soz.get(t) or "", t or 0))


def _tesis_tl_olcu(ys) -> dict:
    vs = [y["tl"] for y in ys if y["tl"] is not None]
    return {"harcama_try": _yuvarla(sum(vs)) if vs else None}


def _tesis_kurali_ekle(basis, soz) -> None:
    """Dayanak: kovalar nasıl okunur. Kapı kapalıyken anahtar yok, yanıt birebir eski."""
    if soz:
        basis["tesis_kirilimi_kurali"] = KOVA_KURALI


def _tesis_kirilimi(soz, xs, olcu) -> list:
    """Satır içi tesis kırılımı. `soz` boşsa (kapı kapalı ya da görünür tesis yok) boş liste; `olcu` her kovayı kendi
    kalemleriyle hesaplar, firma değerinden pay çıkarmaz."""
    if not soz:
        return []
    kova = defaultdict(list)
    for x in xs:
        kova[x["tesis_id"]].append(x)
    return [{**_tesis_basligi(soz, t), **olcu(kova[t])} for t in _kova_sirasi(soz, kova)
            if not all(I.iptal_kalem(dict(x)) for x in kova[t])]     # yalnız iptal kalem sahte kova açmaz


def gecikmis_kalem(conn, year, company_id, supplier_id=None, firma_id=None, limit=GECIKMIS_ILK, offset=0,
                   tesis_id=None) -> dict:
    ks_tum = _kalemler(conn, year, company_id)
    ref = M.ref_date_firma(conn, company_id)
    tum = I.gecikmis_kalem_ozeti(ks_tum, ref)
    soz = etiket_sozlugu(conn)
    ks = [k for k in ks_tum if (supplier_id is None or k["supplier_id"] == supplier_id)
          and (firma_id is None or k["company_id"] == firma_id)
          and (tesis_id is None or k["tesis_id"] == tesis_id)]     # görünmeyen kimlik kalem bulmaz (uç önce 403 verir; iç çağıranda boş yanıt); kapıdan bağımsız (boyut_acik: süzgeci kapatmaz)
    o = I.gecikmis_kalem_ozeti(ks, ref)
    xs = o["kalemler"]
    sayfa = xs[offset:offset + limit]
    ted = _adlar(conn, "suppliers", [x["supplier_id"] for x in tum["kalemler"]] +
                 ([o["en_cok_geciken"]["supplier_id"]] if o["en_cok_geciken"] else []))
    frm = _adlar(conn, "companies", [x["company_id"] for x in tum["kalemler"]])

    def secenek(alan, adlar):
        say = defaultdict(int)
        for x in tum["kalemler"]:
            if x[alan] is not None:
                say[x[alan]] += 1
        return sorted(({"id": i, "ad": adlar.get(i), "kalem": n} for i, n in say.items()),
                      key=lambda r: (-r["kalem"], r["ad"] or "", r["id"]))

    ec = o["en_cok_geciken"]
    return {
        "durum": o["durum"], "sayi": o["sayi"], "terminli_acik": o["terminli_acik"],
        "acik_tutar_try": o["acik_tutar_try"], "kur_yok": o["kur_yok"], "tutar_yok": o["tutar_yok"],
        "ort_gecikme": o["ort_gecikme"], "en_uzun_gecikme": o["en_uzun_gecikme"],
        "en_cok_geciken": ({**ec, "supplier_name": ted.get(ec["supplier_id"])} if ec else None),
        "iptal_haric": o["iptal_haric"], "termin_yok": o["termin_yok"], "toplam_kalem": o["toplam"],
        "satirlar": [{**s, **tesis_alanlari(soz, x["tesis_id"] if soz else None)}
                     for s, x in zip(I.gecikmis_satirlari(conn, sayfa), sayfa)],
        "secenekler": {"tedarikciler": secenek("supplier_id", ted), "firmalar": secenek("company_id", frm),
                       "tesisler": secenek("tesis_id", soz) if soz else []},
        "suzgec": {"supplier_id": supplier_id, "firma_id": firma_id, "tesis_id": tesis_id},
        "paging": {"limit": limit, "offset": offset, "returned": len(sayfa)},
        "reference_date": ref, "reference_rule": M.REF_KURALI, "sort": "gecikme_gun_desc",
        "kural": I.GECIKMIS_KALEM_KURALI, "tutar_kurali": I.ACIK_KISIM_KURALI,
        "sayaca_girer": True,
    }


@router.get("/gecikmis-kalem")
def analiz_gecikmis_kalem(year: Optional[int] = None, company_id: Optional[int] = None,
                          supplier_id: Optional[int] = None, firma_id: Optional[int] = None,
                          limit: int = Query(GECIKMIS_ILK, ge=1, le=500), offset: int = Query(0, ge=0),
                          tesis_id: Optional[int] = None):
    """Risk › Gecikmiş açık kalem (Mesaj 14 N1): termini veri tarihinden önce kalmış, teslimi tamamlanmamış (kısmi dahil),
    iptal dışı kalemler; tutar yalnız açık kısım (TL, kur çevrimli). Termin hiç yoksa durum 'kilitli' (sayı null, 0 DEĞİL).
    Sekme süzgeci: tedarikçi (`supplier_id`), firma (`firma_id`), tesis (`tesis_id`) — yetki dışı firma po_filter'dan geçmez;
    görünmeyen ya da var olmayan tesis 403 (`?f=tesis:` kuralı, varlık sızmaz)."""
    conn = get_db()
    try:
        if tesis_id is not None:
            tesis_suzgeci_denetle(conn, [AlanSuzgeci("tesis", (str(tesis_id),), False, "kalem")])
        return gecikmis_kalem(conn, year, company_id, supplier_id, firma_id, limit, offset, tesis_id)
    finally:
        conn.close()


def _deger(deger, dayanak_n, neden=None, **ek):
    """Firma göstergesi hücresi: değer + kaç kayıttan (dayanak) + veri yoksa neden (değer null, 0 değil)."""
    return {"deger": deger, "n": dayanak_n, "neden": neden, **ek}


SIPARIS_TARIHI_YOK = "sipariş tarihi yok — Sipariş Tarihi sütunu yüklenince açılır"


def _siparis_tarihli_sureler(ks, sip_acik: bool) -> dict:
    """T24A: talep → sipariş, sipariş → onay — firma medyanı (gün) + sipariş sayısı. Firma çekmecesinin döngü süreleriyle
    AYNI yardımcı (icgoru.siparis_sureleri: geçerli 0–365 gün, eksik/yer tutucu tarih hariç, 0 sayılmaz)."""
    out = {}
    for anahtar, (_, _, a, b) in zip(("talep_siparis", "siparis_onay"), I.SIPARIS_TARIHLI_DONGULER):
        if not sip_acik:
            out[anahtar] = _deger(None, None, SIPARIS_TARIHI_YOK, kilitli=True)
            continue
        ds = I.siparis_sureleri(I.SiparisKumesi(ks), None, a, b)
        out[anahtar] = _deger(I._medyan(ds), len(ds) if ds else None, None if ds else "geçerli (0–365 gün) süre yok",
                              kilitli=False)
    return out


def _firma_performans(ks, ref, sip_acik: bool = False, tol: Optional[float] = None) -> dict:
    termin = _termin_var(ks)
    o = I.termin_ozeti(ks, ref, tol)
    n = o["degerlendirilen"]
    tneden = None if n else ("termin yok" if not termin else "değerlendirilebilir kalem yok")
    kp = I.kapanma_ozeti(ks)
    kneden = None if kp["kapanan"] else ("satır durumu yok" if not any(k.get("line_status") for k in ks)
                                         else "kapanmış kalem yok")
    return {
        "zamaninda": _deger(o["otif_pct"], n if n else None, tneden),
        "ort_gecikme": _deger(o["ort_gecikme"] if n else None, o["gec_kalem"] if n else None, tneden,
                              gecikme_yok=bool(n) and not o["gec_kalem"]),
        "kapanma": _deger(kp["medyan_gun"], kp["kapanan"] if kp["kapanan"] else None, kneden),
        **_siparis_tarihli_sureler(ks, sip_acik),
    }


def _firma_nakit(ks, birim_esik_pct: Optional[float] = None, tol: Optional[float] = None) -> dict:
    durum_bilinen = any(not I.iptal_kalem(k) and (k["invoice_status"] or "").strip() for k in ks)
    xs = [k for k in ks if I._faturasiz(k)]
    tl, kursuz, tutarsiz = I._tl_topla(xs)
    fs = I.fatura_farki_ozeti(ks, birim_esik_pct, tol)
    bf = fs["birim_fiyat"]
    bneden = (f"{bf['eksik_sutun']} sütunu yok — yüklenince açılır" if bf["veri_yok"]
              else None if bf["karsilastirilan"] else "karşılaştırılabilir kalem yok")
    # Tur 47 B: fatura tutarı = fatura br × gelen (invoice_amount Canias'ta yok) — kilit fatura birim fiyatına bakar
    fneden = None if fs["karsilastirilan"] else (
        "fatura birim fiyatı yok" if not any(k.get("invoice_unit_price") is not None for k in ks)
        else "karşılaştırılabilir kalem yok")
    mk = I.mukerrer_fatura_gruplari(ks)
    mneden = None if mk["incelenen"] else "fatura no yok"
    return {
        "faturasiz": _deger((_yuvarla(tl) if xs else 0.0) if durum_bilinen else None,
                            len(xs) if durum_bilinen else None, None if durum_bilinen else "fatura durumu yok",
                            kur_yok=kursuz, tutar_yok=tutarsiz),
        "fatura_farki": _deger(None if fneden else _yuvarla((fs["fazla_try"] or 0) - (fs["eksik_try"] or 0)),
                               None if fneden else fs["farkli"], fneden,
                               fazla_try=fs["fazla_try"], eksik_try=fs["eksik_try"], fazla_kalem=fs["fazla_kalem"],
                               eksik_kalem=fs["eksik_kalem"], karsilastirilan=fs["karsilastirilan"],
                               kur_yok=fs["kur_yok"], fiyat_farki=fs["fiyat_farki"], miktar_farki=fs["miktar_farki"],
                               faturasiz=fs["faturasiz"], fiyatsiz_faturali=fs["fiyatsiz_faturali"],
                               supheli=fs["supheli"], fatura_tutari_try=fs["fatura_tutari_try"],
                               fatura_kur_yok=fs["fatura_kur_yok"], pb_dokumden=fs["pb_dokumden"],
                               kdv_dahil=fs["kdv_dahil"],      # Tur 48-L
                               kdv_belirsiz=fs["kdv_belirsiz"], kdv_tutarsiz=fs["kdv_tutarsiz"],   # Tur 48-T
                               # Tur 90-B: kur farkı olabilir (fatura günü kuru yok) + fatura günü kuruyla ayrılan kur farkı
                               fatura_kur_farki=fs["fatura_kur_farki"], kur_farki_kalem=fs["kur_farki_kalem"],
                               kur_farki_try=fs["kur_farki_try"]),
        "mukerrer": _deger(None if mneden else len(mk["gruplar"]), None if mneden else mk["fatura"], mneden),
        # veri girişi: fatura farkının birim fiyat sınıfı (aynı yardımcı; eşik Ayarlar'dan)
        "fatura_birim_farki": _deger(None if bneden else bf["farkli"], None if bneden else bf["karsilastirilan"],
                                     bneden, fazla_kalem=bf["fazla_kalem"], eksik_kalem=bf["eksik_kalem"],
                                     fazla_try=bf["fazla_try"], eksik_try=bf["eksik_try"], kur_yok=bf["kur_yok"],
                                     esik_pct=bf["esik_pct"], kural=bf["kural"], supheli=bf["supheli"],
                                     tl_sinifi=bf["tl_sinifi"]),
    }


KOVA_KURALI = ("her tesis kendi kalemleri ve kendi paydasıyla hesaplanır · tutar firmaya toplanır · medyan, yüzde ve HHI toplanmaz · "
               "birden çok tesisli sipariş her tesisinde ayrı sayılır: tesislerin sipariş toplamı firmayı aşabilir")
TESIS_KIRILIMI_KURALI = ("her tesis kendi kalemleriyle hesaplanır · kalem, faturası gelmemiş ve fatura farkı firmaya toplanır · "
                         "medyan, yüzde ve mükerrer fatura toplanmaz: mükerrer grup tesisler arasında bölünebilir · yalnız iptal kalemli tesis "
                         "kovası açılmaz, o kalemler yalnız firmanın kalem sayısında kalır")


def firma_gostergeleri(conn, year, company_id) -> dict:
    ks = _kalemler(conn, year, company_id)
    ref = M.ref_date_firma(conn, company_id)
    grup = defaultdict(list)
    for k in ks:
        if k["company_id"] is not None:
            grup[k["company_id"]].append(k)
    adlar = _adlar(conn, "companies", grup.keys())
    kod = {r["id"]: r["code"] for r in conn.execute("SELECT id, code FROM companies")} if grup else {}
    satirlar = []
    sip_acik = I.siparis_tarihi_var(I.SiparisKumesi(ks))      # süzgeçte hiç sipariş tarihi yoksa iki süre kilitli
    birim_esik = M.ayar(conn, "fatura_birim_fiyat_esik_pct")
    tol, tol_metni = M.miktar_toleransi(conn), M.tolerans_metni(conn)
    soz = etiket_sozlugu(conn)

    def olcu(ys):
        return {"kalem": len(ys), "performans": _firma_performans(ys, ref, sip_acik, tol),
                "nakit": _firma_nakit(ys, birim_esik, tol)}

    for cid in sorted(grup, key=lambda c: (str(kod.get(c) or ""), adlar.get(c) or "", c)):
        xs = grup[cid]
        gercek_tesis = {k["tesis_id"] for k in xs if not I.iptal_kalem(k)}      # Tur 79: yalnız iptal kalem kova açmaz
        satirlar.append({"company_id": cid, "company_code": kod.get(cid), "company_name": adlar.get(cid), **olcu(xs),
                         "tesis_kirilimi": _tesis_kirilimi(soz, [k for k in xs if k["tesis_id"] in gercek_tesis], olcu)})
    return {"satirlar": satirlar, **({"tesis_kirilimi_kurali": TESIS_KIRILIMI_KURALI} if soz else {}), "veri_yok": not ks, "siparis_tarihi": sip_acik, "reference_date": ref, "reference_rule": M.REF_KURALI,
            "kurallar": {"zamaninda": I.OTIF_KURALI + " · " + I.TERMIN_KURALI + " · " + tol_metni,
                         "ort_gecikme": "geç teslim ve gecikmiş açık kalemlerin ortalama gecikme günü · " + I.TERMIN_KURALI,
                         "kapanma": "medyan · " + I.KAPANMA_KURALI,
                         "talep_siparis": I.SIPARIS_SURE_KURALI.format(a="talep tarihi", b="sipariş tarihi"),
                         "siparis_onay": I.SIPARIS_SURE_KURALI.format(a="sipariş tarihi", b="onay tarihi"),
                         "faturasiz": M.TANIM_FATURASIZ + " · TL kur çevrimli (Risk › Faturası gelmemiş ile aynı tanım)",
                         "fatura_farki": ("fazla − eksik faturalanan (ikisi ayrıca verilir) · " + I.FATURA_FARKI_KURALI
                                          + " · " + tol_metni + " · " + M.TANIM_FIYATSIZ_FATURALI
                                          + " · birim/tutar uyumsuz kalem ayrı sayılır (supheli), toplama girmez"),
                         "mukerrer": I.MUKERRER_KURALI},
            "iptal": "iptal edilen kalem hiçbir göstergeye girmez"}


@router.get("/firma-gostergeleri")
def analiz_firma_gostergeleri(year: Optional[int] = None, company_id: Optional[int] = None):
    """Performans + Nakit ve vade firma satırları (Mesaj 14 N3): firma başına Zamanında (OTIF), ortalama gecikme, kapanma
    süresi · faturası gelmemiş TL, fatura–sipariş farkı TL, mükerrer fatura. Her değer dayanak (n) + veri yoksa neden."""
    return _calistir(firma_gostergeleri, year, company_id)
