"""Tur 18C — toplu içe aktarma (yükleme paketi). Tüm uçlar yalnız yönetici (içe aktarma ile aynı kapı).

Paket = N kaynak; kaynak = (dosya, sayfa). Birden çok dosya ve/veya çok sayfalı dosya: her sayfa ayrı kaynaktır.
  POST   /api/import/paket                         — dosyalar (files[]) → yeni paket + önizleme
  POST   /api/import/paket/{paket}/dosya           — pakete dosya ekle (yanlış dosyayı değiştir = kaldır + ekle)
  GET    /api/import/paket/{paket}                 — paket önizlemesi (önbellekten; dosya yeniden yüklenmez)
         …?ilerleme=true                          — Tur 35C: uygulama ilerlemesi (işlenen kaynak / toplam; hafif)
  DELETE /api/import/paket/{paket}/dosya/{dosya}   — dosyayı (tüm sayfalarıyla) kaldır; yükleme belirteci düşer
  DELETE /api/import/paket/{paket}/kaynak/{kaynak} — tek kaynağı (sayfayı) kaldır; son sayfası giden dosya da düşer
  DELETE /api/import/paket/{paket}                 — paketi temizle (tüm dosyalar + belirteçler)
  POST   /api/import/paket/{paket}/uygula          — onaylanan kaynakları SIRAYLA uygula (sipariş → talep → teklif → cari)
  GET    /api/import/paket-kayit/{kimlik}          — bir paket uygulamasının yükleme kayıtları (tek tek geri alma için)

YENİDEN KULLANIM (kopya yok): kaynak önizlemesi tek dosya önizlemesinin hesabıdır (`import_._onizleme_hesapla`: K1
başlık kararı, tanıma, tür önerisi K3, profil K2, önerilen eşleme, K6); kapı `import_._kapi_hazirla`; uygulama
`import_.dosya_uygula` (/apply ile aynı gövde: yedek → apply_mapping → kategori → yükleme kaydı → saklama → öğrenme).
Her dosya aynı zamanda tek dosya önbelleğine (`yukleme_belirteci`) kaydolur: kaynağın ayrıntılı eşleme ekranı mevcut
POST /api/import/preview ucunu `yukleme` + `sheet` ile çağırır — dosya yeniden gönderilmez.
Her kaynak AYRI import_run'dır (kendi yedeği, kendi denetim kaydı) → mevcut "yüklemeyi geri al" ile tek tek geri alınır.
Gruplama şema değiştirmeden: import_runs.esleme JSON'una `paket: {kimlik, sira, toplam, kaynak, sayfa}`.
Paket bellekte, sahibine bağlı, süreli (son erişimden 15 dk); başkasının ya da süresi dolmuş paketi AYNI yanıtı alır (410).

Tur 21A (Mesaj 17 Data) — toplu içe aktarma TÜRE göre: önizlemede `turler[]` (aynı tür + AYNI SÜTUNLAR = tek eşleme;
sütunları uymayan dosya `durum: farkli` + `neden`, sessizce birleşmez); sağlama türün tüm dosyalarının birleşiminden
(`import_._sihirbaz_verisi`) + dosya dosya çarpım oranı; mükerrer satır (dosyalar arası · veritabanında · dosya içi,
satır özeti dizini). Uygulamada `turler[]` kararı türün tüm (uyumlu) kaynaklarına yayılır; `mukerrer_secim` atla |
guncelle | hepsi. Parametresiz eski çağrı birebir eski davranış. Tur 21D (KAPI): önizlemenin önerdiği seçim `guncelle`
(tür kararında alan gönderilmezse sunucu da `guncelle`; tek kaynak çağrısında seçim yoksa atlama yok); dosya İÇİ birebir özdeş satır hiçbir seçimde
atlanmaz, yalnız `dosya_ici` sayılır; önceki replace'in sildiği kapsam "veritabanında" sayılmaz. Ek uç:
  POST   /api/import/paket-kayit/{kimlik}/geri-al  — bir türün tüm kaynaklarını tek çağrıda geri al (her biri ayrı)
"""
import json
import os
import secrets
import threading
import time
from collections import Counter, OrderedDict
from types import SimpleNamespace
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, field_validator

from app.auth import izinli_firmalar, iceri_aktar_yetkisi
from app.database import get_db
from app.routers import import_ as imp
from app.services import importer as svc
from app.services.importer import (DATA_TYPES, _OnbellekliKaynak, _str, anahtar_tipi, kalem_eslesmeyen,
                                          veri_turu)
from app.services.kimlik import SIPARIS_TIP_AYRACI, numara_anahtari, siparis_anahtari
from app.services.sources.base import KaynakHatasi
from app.services.tanima import dosya as dosya_svc

router = APIRouter(route_class=imp.boyut_sinirli_route(lambda: imp.MAX_PAKET + imp.FORM_PAYI,     # 94-G B1
                                                     lambda: imp.PAKET_BUYUK_METNI))

SIRA = ("orders", "requisitions", "quotes", "ledger")          # teklif bağlama siparişe, talep türetme talebe bakar
SIRA_GEREKCE = ("sipariş → talep → teklif → cari: teklif bağlama siparişlere, talep türetme taleplere bakar; "
                "cari bağımsızdır")
# 18G Ek 2 (DENETİM-18B B1): tür İÇİNDE önce "tümünü yaz" (replace), sonra "ekle/güncelle" (merge). Ters sırada replace,
# aynı paketteki merge kaynağının az önce yazdığı kayıtları da silerdi (kuru çalıştırma kaynakları ayrı saydığından
# onaylanan silme < gerçekleşen silme). Kuru ve gerçek uygulama AYNI sırayı kullanır; eşitlikte istek sırası.
SIRA_KURALI = ("tür sırası sipariş → talep → teklif → cari; tür içinde önce tümünü yaz (replace), sonra ekle/güncelle "
               "(merge) — tümünü yaz aynı paketteki ekle/güncelle kaynağının yazdıklarını silmesin; eşitlikte istek sırası")
PAKET_SURE_SN = imp.ONBELLEK_SURE_SN
PAKET_ADET = 4                                     # eşzamanlı paket (tüm kullanıcılar); aşınca en eski düşer
PAKET_DOSYA_TAVAN = 100                            # Tur 21A: ay ay / hafta hafta 100 dosya (karar 2026-10-01)
PAKET_BAYT = imp.MAX_PAKET                         # 94-G B1: tavan tek yerde (import_)
PAKET_YOK_METNI = "Paket bulunamadı (süresi doldu ya da size ait değil) — dosyaları yeniden seçin"
DESTEKLENEN = imp.IZINLI_UZANTILAR


class _Dosya:
    def __init__(self, did: str, ad: str):
        self.id, self.ad = did, ad
        self.y: Optional[imp._Yukleme] = None
        self.belirtec: Optional[str] = None
        self.hata: Optional[str] = None
        self.kaynaklar: List[str] = []


class _Kaynak:
    def __init__(self, kid: str, dosya: _Dosya, sayfa: Optional[str], sayfa_sirasi: int):
        self.id, self.dosya, self.sayfa, self.sayfa_sirasi = kid, dosya, sayfa, sayfa_sirasi
        self.parametreler: Optional[Dict[str, Any]] = None       # son önizlemenin başlık kararı (uygulamaya gider)
        self.durum: Optional[str] = None                          # son önizleme durumu (okunamayan kaynak uygulanmaz)
        self.hata: Optional[str] = None
        self.kapi_onbellek: Optional[tuple] = None                # (anahtar, kapı) — tekrar önizlemede
        # Tur 20-D (DENETIM-19C B4): gerçek uygulama izi — aynı kaynak ikinci kez YAZILMAZ (409). `yaziliyor`: istek
        # sürerken ikinci istek de reddedilir; `uygulanan`: başarılı yazımın yükleme kaydı (kimliksizse 0)
        self.yaziliyor = False
        self.uygulanan: Optional[int] = None
        # Tur 21A: son önizlemenin tür kümesi — hangi türün üyesi, sütunları türün sütunlarıyla aynı mı
        self.tur_uyesi: Optional[str] = None
        self.uyumlu = False


class _Paket:
    def __init__(self, sahip: str):
        self.sahip = sahip
        self.dosyalar: "OrderedDict[str, _Dosya]" = OrderedDict()
        self.kaynaklar: "OrderedDict[str, _Kaynak]" = OrderedDict()
        self.sayac = 0
        self.son = time.monotonic()
        self.kilit = threading.RLock()
        self.tur_onbellek: Dict[str, tuple] = {}         # Tur 21A: veri türü → (anahtar, sağlama + mükerrer)
        # Tur 35C: son uygulamanın ilerlemesi (uygula sürerken GET …?ilerleme=true okur; 100 dosyada ~2 dk sessizdi)
        self.ilerleme: Optional[Dict[str, Any]] = None

    def agirlik(self) -> int:
        return sum(len(d.y.content) for d in self.dosyalar.values() if d.y is not None)


class _PaketDeposu:
    def __init__(self):
        self._d: "OrderedDict[str, _Paket]" = OrderedDict()
        self._kilit = threading.Lock()

    def _temizle(self) -> None:
        simdi = time.monotonic()
        for k in [k for k, p in self._d.items() if simdi - p.son > PAKET_SURE_SN]:
            _belirtecleri_birak(self._d.pop(k))
        while len(self._d) > PAKET_ADET:
            _belirtecleri_birak(self._d.popitem(last=False)[1])

    def ekle(self, p: _Paket) -> str:
        kimlik = secrets.token_urlsafe(18)
        with self._kilit:
            self._d[kimlik] = p
            self._temizle()
        return kimlik

    def al(self, kimlik: str, sahip: str) -> _Paket:
        with self._kilit:
            self._temizle()
            p = self._d.get(kimlik or "")
            if p is None or not secrets.compare_digest(p.sahip, sahip):
                raise HTTPException(410, PAKET_YOK_METNI)
            p.son = time.monotonic()
            self._d.move_to_end(kimlik)
            return p

    def sil(self, kimlik: str, sahip: str) -> None:
        with self._kilit:
            p = self._d.get(kimlik or "")
            if p is None or not secrets.compare_digest(p.sahip, sahip):
                raise HTTPException(410, PAKET_YOK_METNI)
            del self._d[kimlik]
        _belirtecleri_birak(p)

    def bosalt(self) -> None:                        # testler için
        with self._kilit:
            self._d.clear()


def _belirtecleri_birak(p: _Paket) -> None:
    for d in list(p.dosyalar.values()):
        if d.belirtec:
            imp._ONBELLEK.sil(d.belirtec, p.sahip)


_PAKETLER = _PaketDeposu()


# ─── Dosya ekleme ────────────────────────────────────────────────────────────

def _dosya_kur(p: _Paket, ad: str, content: bytes) -> None:
    """Dosyayı pakete ekler: tek dosya önizlemesinin açılışı (`_yukleme_kur`, hızlı okuyucu) + belirteç. Okunamayan /
    desteklenmeyen / parola korumalı dosya pakete HATA kaynağı olarak girer (paketin kalanı önizlenir)."""
    with p.kilit:
        p.sayac += 1
        d = _Dosya(f"d{p.sayac}", ad or f"dosya-{p.sayac}")
        p.dosyalar[d.id] = d
    suffix = os.path.splitext(ad or "")[1].lower()
    sayfalar: List[Optional[str]] = [None]
    if suffix not in DESTEKLENEN:
        d.hata = imp.UZANTI_METNI
    elif imp._parola_korumali(suffix, content):
        d.hata = imp.PAROLA_METNI
    elif imp.zip_red_nedeni(suffix, content):           # 94-G B2: zip bombası pakete hata kaynağı olarak girer
        d.hata = imp.zip_red_nedeni(suffix, content)
    else:
        try:
            d.y = imp._yukleme_kur(ad, suffix, content, p.sahip, "")
        except KaynakHatasi as e:                       # 94-G H4: bozuk zip üyesi pakete hata kaynağı olarak girer
            d.hata = str(e)
    if d.y is not None:
        d.belirtec = imp._ONBELLEK.ekle(d.y)
        for ham in list(d.y.ham.values()):
            imp._ONBELLEK.agirlik_ekle(d.y, sum(len(r) for r in ham) * imp.HUCRE_BAYT)
        if suffix in (".xlsx", ".xls"):
            if d.y.sayfalar:
                sayfalar = list(d.y.sayfalar)
            # sayfa listesi yoksa (bozuk dosya) tek kaynak: nedenini önizleme okuması söyler
    with p.kilit:
        for i, s in enumerate(sayfalar):
            k = _Kaynak(f"{d.id}-s{i + 1}", d, s, i)
            p.kaynaklar[k.id] = k
            d.kaynaklar.append(k.id)


async def _dosyalari_ekle(p: _Paket, files: List[UploadFile]) -> None:
    if len(p.dosyalar) + len(files) > PAKET_DOSYA_TAVAN:
        raise HTTPException(400, f"Bir pakette en çok {PAKET_DOSYA_TAVAN} dosya olabilir")
    for f in files:
        content = await imp.dosya_oku(f)                # 94-G B1: tek dosya tavanı
        if p.agirlik() + len(content) > PAKET_BAYT:
            raise HTTPException(413, imp.PAKET_BUYUK_METNI)
        await run_in_threadpool(_dosya_kur, p, f.filename or "", content)


# ─── Önizleme ────────────────────────────────────────────────────────────────

def _okuma(par: Dict[str, Any], sayfa: Optional[str]) -> Dict[str, Any]:
    """Önizlemenin başlık kararı → /apply'ın kaynak parametreleri (dosya_uygula'daki türetmenin aynısı)."""
    kp: Dict[str, Any] = {"sayfa": sayfa}
    if par.get("baslik_yok"):
        kp["baslik_yok"], header_row = True, -1
    else:
        header_row = int(par.get("baslik_satiri") or 0)
        if int(par.get("baslik_satir_sayisi") or 1) == 2:
            kp["baslik_satir_sayisi"] = 2
    if par.get("ayikla"):
        kp["ayikla"] = sorted(set(par["ayikla"]))
    return dict(kp, baslik_satiri=header_row, atla=0)


def _eksik_zorunlu(data_type: str, mapping: Dict[str, Any]) -> List[Dict[str, str]]:
    alanlar = DATA_TYPES.get(data_type, {}).get("fields", {})
    return [{"alan": f, "etiket": a.get("label", f)} for f, a in alanlar.items()
            if a.get("required") and mapping.get(f) is None]


def _kaynak_ozeti(p: _Paket, k: _Kaynak, izinli, coklu: bool) -> Dict[str, Any]:
    d = k.dosya
    out: Dict[str, Any] = {"kaynak": k.id, "dosya_id": d.id, "dosya": d.ad, "sayfa": k.sayfa,
                           "sayfa_sirasi": k.sayfa_sirasi + 1, "sayfa_sayisi": len(d.kaynaklar),
                           "yukleme_belirteci": d.belirtec, "durum": None, "nedenler": [], "satir": None,
                           "tur": None, "esleme": None, "kapi": None, "baslik": None}
    if d.hata or d.y is None:
        out.update(durum="hata", nedenler=[d.hata or "Dosya okunamadı"])
        return out
    try:
        r = imp._onizleme_hesapla(d.y, k.sayfa or "", True, None, None, izinli)
    except HTTPException as e:
        out.update(durum="hata", nedenler=[str(e.detail)])
        return out
    except Exception as e:                      # bozuk dosya (ör. zip değil): paketin kalanı önizlenir
        out.update(durum="hata", nedenler=[imp.dosya_okunamadi_metni(e)])
        return out
    dz = r.get("dosya") or {}
    par = dz.get("parametreler")
    if isinstance(par, dict):                   # 17E 4d ile aynı: son önizleme kararı (tek dosya ucu da görür)
        k.parametreler = dict(par)
        with d.y.kilit:
            d.y.son_karar[r.get("sheet") or None] = dict(par)
    satir = int(r.get("total_rows") or 0)
    out["satir"] = satir
    out["baslik"] = {"parametreler": par, "baslik_var": dz.get("baslik_var"), "baslik_yok": bool(dz.get("baslik_yok")),
                     "baslik_satiri": dz.get("baslik_satiri"), "kanit": dz.get("baslik_kanit") or []}
    if satir == 0 or not r.get("headers"):
        out.update(durum="atlandi", nedenler=["Boş sayfa — veri satırı yok"])
        return out
    to = r.get("tur_onerisi") or {}
    tur = to.get("tur")
    out["tur"] = {"veri_turu": tur, "etiket": dosya_svc.TUR_ETIKET.get(tur) if tur else None,
                  "puan": to.get("puan"), "emin": bool(to.get("emin")), "fark": to.get("fark"),
                  "uymuyor": bool(to.get("uymuyor")), "kanit": to.get("kanit") or [],
                  "adaylar": [{"veri_turu": a["tur"], "puan": a["puan"]} for a in to.get("adaylar") or []]}
    if not tur or to.get("uymuyor"):
        neden = ("Hiçbir veri türüne uymuyor (özet / açıklama sayfası olabilir)"
                 f" — en iyi aday puanı {to.get('puan')}, eşik {to.get('uyum_esigi')}")
        if coklu:
            out.update(durum="atlandi", nedenler=[neden + " · isterseniz türünü seçip pakete katın"])
            return out
        out["nedenler"].append(neden + " — türü siz seçin")
    elif not to.get("emin"):
        out["nedenler"].append("Veri türü belirsiz — " + " · ".join(to.get("kanit") or [])[-300:])
    # önerilen eşleme: kayıtlı profil (K2) aynı türü öneriyorsa profil, yoksa önizlemenin önerisi (tanıma dahil)
    prof = (r.get("profil") or {}).get("oneri")
    if tur and prof and veri_turu(prof.get("veri_turu") or "") == tur and prof.get("esleme"):
        mapping, kaynagi, sablon = dict(prof["esleme"]), "profil", {"sablon_id": prof.get("sablon_id"),
                                                                    "ad": prof.get("ad"), "oran": prof.get("oran")}
    else:
        mapping = {f: c for f, c in ((r.get("suggested_mappings") or {}).get(tur) or {}).items() if c is not None}
        kaynagi, sablon = "oneri", None
    eksik = _eksik_zorunlu(tur, mapping) if tur else []
    out["esleme"] = {"veri_turu": tur, "mapping": mapping, "kaynagi": kaynagi, "profil": sablon,
                     "eksik_zorunlu": eksik, "tam": bool(tur) and not eksik,
                     "alan_sayisi": len(mapping), "sutun_sayisi": len(r.get("headers") or [])}
    if eksik:
        out["nedenler"].append("Zorunlu alan eşlenmedi: " + ", ".join(e["etiket"] for e in eksik))
    if dz.get("baslik_var") is None and not dz.get("baslik_yok") and dz.get("baslik_kanit") != ["dosya boş"]:
        out["nedenler"].append("İlk satırın başlık mı veri mi olduğu belirsiz — başlıklı okundu, doğrulayın")
    kapi_anahtar = (imp._veri_izi(), tur, json.dumps(mapping, sort_keys=True), json.dumps(par, sort_keys=True, default=str),
                    (sablon or {}).get("sablon_id"))
    if tur and not eksik and isinstance(par, dict) and k.kapi_onbellek and k.kapi_onbellek[0] == kapi_anahtar:
        out["kapi"] = k.kapi_onbellek[1]                   # aynı eşleme + aynı veri: yeniden hesaplanmaz
    elif tur and not eksik and isinstance(par, dict):
        try:
            ham = imp._ham_al(d.y, r.get("sheet") if d.y.suffix in (".xlsx", ".xls") else None)
            kaynak = _OnbellekliKaynak(SimpleNamespace(tur="csv" if d.y.suffix == ".csv" else "excel", ad=d.ad), ham)
            kapi, _, _ = imp._kapi_hazirla(kaynak, _okuma(par, r.get("sheet")), data_type=tur, mapping=mapping,
                                           sablon_id=(sablon or {}).get("sablon_id"), dry_run=True, gerekce="")
        except Exception as e:                  # kapı ek bilgidir; önizlemeyi düşürmez (uygulamada yeniden hesaplanır)
            kapi = {"uyarilar": [], "hata": f"{type(e).__name__}: {e}"[:300]}
        out["kapi"] = kapi
        if "hata" not in kapi:
            k.kapi_onbellek = (kapi_anahtar, kapi)
    kapi = out["kapi"]
    if kapi is not None:
        if kapi.get("uyarilar"):
            out["nedenler"].append("Güvenlik kapısı uyarısı — uygulamak için gerekçe gerekir: "
                                   + " · ".join(u.get("metin", "") for u in kapi["uyarilar"])[:400])
    out["durum"] = "onay_bekler" if out["nedenler"] else "hazir"
    return out


# ─── Tur 21A: türe göre kümeleme · tek eşleme · mükerrer satır ──────────────────────────────────────────────────────
# İmza = başlıklar + sıra (karar 2026-10-01: "aynı sütunlar = aynı şablon"; benzerlik puanı yok, sıra değişirse farklı).
# Kümeleme yalnız başlıktan (önizlemenin zaten verdiği başlık kararıyla) — satırlar ayrıca okunmaz. Bir dosya, kendi tür
# tanıması belirsiz olsa da (1 satırlık dosya) sütunları bir türün sütunlarıyla birebir aynıysa o türe girer.
# Mükerrer: satır özeti (64 bit hash) dizini — satırın kendisi tutulmaz. Kimlik (firma + kayıt no) eşlenmişse karşılaştırma
# KAYIT düzeyinde yapılır (sipariş kalemleri yükleme başına yenilendiği için kalem kalem atlamak eski kalemleri silerdi:
# bir kayıt ya bütünüyle atlanır ya bütünüyle yazılır); dosya içi tekrar birebir aynı satırdır. Kimlik yoksa "olası":
# yalnız birebir aynı satır sayılır, veritabanı karşılaştırması yapılamaz (null — 0 değil).

MUKERRER_SECIMLERI = ("atla", "guncelle", "hepsi")
KIMLIK_ALANLARI = {"orders": ("company_code", "order_no"), "requisitions": ("company_code", "req_no"),
                   "quotes": ("company_code", "internal_req_no"), "ledger": ("company_code", "cari_code")}
_DB_KIMLIK = {"orders": ("purchase_orders", "order_key"), "requisitions": ("requisitions", "req_key"),
              "quotes": ("quotes", "internal_req_key"), "ledger": ("ledger_balances", "cari_key")}
MUKERRER_ORNEK = 3


def _kimlik_alanlari(vt: str, match_key: str = "order_no") -> tuple:
    if vt == "orders" and match_key == "internal_req_no":
        return ("company_code", "internal_req_no")
    return KIMLIK_ALANLARI.get(vt, ())


def _firma_anahtari(v: Any) -> Optional[str]:
    s = str(v).strip().upper() if v is not None else ""
    return (numara_anahtari(s) or s) if s else None


def _gecerli_kol(c: Any) -> bool:
    return isinstance(c, int) and not isinstance(c, bool) and c >= 0


def _kimlik_tanimi(vt: str, mapping: Dict[str, Any], match_key: str = "order_no") -> Optional[tuple]:
    """(zorunlu kimlik alanları, ek alanlar) — zorunlular eşlenmemişse None ("olası" kipi). Teklifte kayıt, importer'ın
    birleştirme anahtarı gibi talep no + RFQ + tedarikçi + ürün düzeyindedir (aynı talebe yeni tedarikçi teklifi
    mükerrer DEĞİLDİR); eşlenmiş olanlar anahtara girer."""
    zor = _kimlik_alanlari(vt, match_key)
    if len(zor) != 2 or not all(_gecerli_kol(mapping.get(a)) for a in zor):
        return None
    ek: List[str] = []
    if vt == "orders" and _gecerli_kol(mapping.get("order_type")):
        ek = ["order_type"]          # T29A: sipariş kimliği (firma, tip, no) — DB tarafı order_key'de tipi zaten taşır
    if vt == "quotes":
        ek = [a for a in ("rfq_no", "supplier_name") if _gecerli_kol(mapping.get(a))]
        urun = next((a for a in ("product_code", "product_name") if _gecerli_kol(mapping.get(a))), None)
        if urun:
            ek.append(urun)
    return tuple(zor), tuple(ek)


def _ad(v: Any) -> str:
    return " ".join(str(v).split()).casefold() if v not in (None, "") else ""


def _ek_norm(alan: str, v: Any) -> str:
    if v in (None, ""):
        return ""
    return (numara_anahtari(v) or str(v).strip().upper()) if alan == "rfq_no" else _ad(v)


def _grup(r: List[Any], mapping: Dict[str, Any], tanim: tuple) -> Optional[int]:
    zor, ek = tanim
    firma, no = _str(r, mapping[zor[0]]), _str(r, mapping[zor[1]])
    if not firma or not no:
        return None
    if "order_type" in ek:          # T29A: importer'la AYNI kimlik anahtarı (tip boşsa eski (firma, no))
        return hash((_firma_anahtari(firma), siparis_anahtari(no, _str(r, mapping["order_type"])) or no.upper())
                    + tuple(_ek_norm(a, _str(r, mapping[a])) for a in ek if a != "order_type"))
    return hash((_firma_anahtari(firma), numara_anahtari(no) or no.upper())
                + tuple(_ek_norm(a, _str(r, mapping[a])) for a in ek))


# Satır içerik özeti — tek kaynak importer'da (KPI H3: tek dosyalı içe aktarmanın tam mükerrer uyarısı da kullanır)
_satir_ozeti = svc.satir_ozeti


def _db_kimlikleri(vt: str, match_key: str, izinli, ek: tuple = ()) -> set:
    """Veritabanındaki kayıt kimlikleri (firma + kalıcı numara anahtarı [+ teklifte ek alanlar]) — dosya tarafındaki
    `_grup` ile AYNI biçimde; yalnız kullanıcının firma kapsamında. Yazım farkı (tedarikçi adı) eşleşmeyi kaçırırsa
    satır yazılır (az sayar, fazla atlamaz)."""
    tablo, sutun = _DB_KIMLIK[vt]
    tipli = "order_type" in ek          # T29A: kimlik tipi saklı order_key'den okunur (kimlik.siparis_anahtari)
    ek = tuple(a for a in ek if a != "order_type")
    if vt == "orders" and match_key == "internal_req_no":
        sutun = "internal_req_key"
    ekler = {"rfq_no": "t.rfq_no", "supplier_name": "s.name", "product_code": "p.code", "product_name": "p.name"}
    secim = "".join(f", {ekler[a]}" for a in ek) + (", t.order_key" if tipli else "")
    sql = (f"SELECT c.id, c.code, t.{sutun}{secim} FROM {tablo} t JOIN companies c ON c.id = t.company_id "
           + ("LEFT JOIN suppliers s ON s.id = t.supplier_id LEFT JOIN products p ON p.id = t.product_id "
              if ek else "") + f"WHERE t.{sutun} IS NOT NULL")
    prm: tuple = ()
    if vt == "orders":
        sql += " AND t.source = ?"
        prm = (DATA_TYPES["orders"]["source"],)
    conn = get_db()
    try:
        def no(r):
            if not tipli or sutun == "order_key":
                return r[2]
            t = anahtar_tipi(r[-1])                  # dahili sipariş no kimliği + saklı tip
            return r[2] if t is None else f"{r[2]}{SIPARIS_TIP_AYRACI}{t}"
        return {hash((_firma_anahtari(r[1]), no(r)) + tuple(_ek_norm(a, r[3 + i]) for i, a in enumerate(ek)))
                for r in conn.execute(sql, prm) if izinli is None or r[0] in izinli}
    finally:
        conn.close()


def _db_kalemleri(match_key: str, izinli, ek: tuple = ()) -> Dict[int, tuple]:
    """Tur 31E/31F: sipariş kimliği (`_db_kimlikleri` ile AYNI özet) → (sipariş id, ham sipariş no, kalemlerin ürünü
    [kalem sırasıyla]) — firma kapsamında, yalnız kalemi olan siparişler. T31F: sayı değil kalem KİMLİĞİ (ürün)."""
    tipli = "order_type" in ek
    sutun = "internal_req_key" if match_key == "internal_req_no" else "order_key"
    sql = (f"SELECT c.id, c.code, t.{sutun}, t.order_key, t.id, t.order_no, oi.product_id FROM purchase_orders t "
           f"JOIN companies c ON c.id = t.company_id JOIN order_items oi ON oi.order_id = t.id "
           f"WHERE t.{sutun} IS NOT NULL AND t.source = ? ORDER BY t.id, oi.id")
    conn = get_db()
    try:
        out: Dict[int, tuple] = {}
        for r in conn.execute(sql, (DATA_TYPES["orders"]["source"],)):
            if izinli is not None and r[0] not in izinli:
                continue
            no = r[2]
            if tipli and sutun != "order_key":
                t = anahtar_tipi(r[3])
                no = r[2] if t is None else f"{r[2]}{SIPARIS_TIP_AYRACI}{t}"
            out.setdefault(hash((_firma_anahtari(r[1]), no)), (r[4], r[5], []))[2].append(r[6])
        return out
    finally:
        conn.close()


KALEM_KAYBI_SECIM = "guncelle"


def _kalem_kaybi(vt: str, uyeler: List["_Kaynak"], mapping: Dict[str, Any], izinli) -> Optional[Dict[str, Any]]:
    """Tur 31E — sipariş kalemi kuralı DEĞİŞMEDİ (dosyadaki sipariş = siparişin tam hâli); paket önizlemesi yalnız ÖLÇER.
    Her kaynak ayrı çalıştırmadır: sipariş her kaynakta eski kalemlerini silip o kaynaktakileri yazar → kalemleri birden
    çok dosyaya bölünmüş siparişte SON dosyadakiler kalır. Önizleme uygulamanın `kalem_silinen_dosyada_yok` sayaçlarının
    toplamını öngörür (varsayılan güncelle/hepsi seçimi). T31F: KİMLİK tabanlı — sipariş başına önceki = veritabanı
    kalemleri; her dosyada önceki kalemlerden bu dosyadakilerle eşleşmeyenler silinir (`kalem_eslesmeyen`: importer'ın
    anahtarı — ürün kimliği `urun_ara` ile aynı kuralla, ürün yoksa sıra), önceki = bu dosyadakiler. Importer'ın numara
    çakışmasıyla atlayacağı satır (`_numara_cakismasi`, aynı fonksiyon) yazılmış sayılmaz. `bolunmus_*`: kaybın 2.+
    dosyadan (paketin önceki dosyası) gelen kısmı; `veritabani_*`: veritabanındaki kalemden gelen kısmı.
    Atla seçiminde veritabanındaki ve önceki dosyadaki sipariş atlanır → kalem silinmez (ölçülmez, metinde söylenir).
    Kimlik (firma + sipariş no) eşlenmemişse None; veritabanı okunamadıysa sayılar None ("ölçülemedi", 0 değil)."""
    if vt != "orders":
        return None
    tanim = _kimlik_tanimi(vt, mapping)
    if tanim is None:
        return None
    no_kol = mapping[tanim[0][1]]
    tip_kol = mapping.get("order_type") if "order_type" in tanim[1] else None
    bos = {"secim": KALEM_KAYBI_SECIM, "siparis": None, "kalem": None, "ornekler": [],
           "bolunmus_siparis": None, "bolunmus_kalem": None, "bolunmus_ornekler": [],
           "veritabani_siparis": None, "veritabani_kalem": None}
    try:
        db = _db_kalemleri("order_no", izinli, tanim[1])
        conn = get_db()
    except Exception:
        return bos
    try:
        kimlik = svc.KimlikOnbellegi(conn)
        yeni_id = iter(range(-1, -10**9, -1))           # bu pakette açılacak ürün (yazılmaz): sanal kimlik
        ad_kol, kod_kol = mapping.get("product_name"), mapping.get("product_code")
        ted_ad, ted_vkn = mapping.get("supplier_name"), mapping.get("supplier_vkn")

        def urun(r) -> Optional[int]:
            name = _str(r, ad_kol)
            if not name:
                return None
            code = _str(r, kod_kol)
            pid = svc.urun_ara(kimlik, name, code, say=False)
            if pid is None:
                pid = next(yeni_id)
                svc.urun_kaydet(kimlik, name, code, pid)
            return pid

        def atlanir(r, g) -> bool:                       # importer: yalnız anahtarla eşleşen numara + tedarikçi
            d = db.get(g)
            if d is None or _str(r, no_kol) == d[1]:
                return False
            return svc._numara_cakismasi(conn, {"id": d[0]}, _str(r, ted_ad), _str(r, ted_vkn)) is not None

        dosyalar: List[Dict[int, List[Optional[int]]]] = []
        ad: Dict[int, str] = {}
        for k in uyeler:
            o = _kaynak_okumasi(k)
            if o is None:
                continue
            say: Dict[int, List[Optional[int]]] = {}
            for r in o[1]:
                if _satir_ozeti(r) is None:
                    continue
                g = _grup(r, mapping, tanim)
                if g is None:
                    continue
                if g not in ad:
                    no, tip = _str(r, no_kol) or "", _str(r, tip_kol) if tip_kol is not None else None
                    ad[g] = f"{no} · {tip}" if tip else no
                try:
                    if atlanir(r, g):
                        continue
                    pid = urun(r)
                except UnicodeEncodeError:                 # importer'da satır hatası → yazılmaz
                    continue
                say.setdefault(g, []).append(pid)
            dosyalar.append(say)
    except Exception:
        return bos
    finally:
        conn.close()
    kayip: Dict[int, int] = {}
    bolunmus: Dict[int, int] = {}
    vtden: Dict[int, int] = {}
    for g in ad:                                     # ilk görülme sırası (örnekler kararlı)
        onceki, kacinci = (db[g][2] if g in db else []), 0
        for say in dosyalar:
            if g not in say:
                continue
            kacinci += 1
            f = kalem_eslesmeyen(onceki, say[g])
            if f:
                kayip[g] = kayip.get(g, 0) + f
                hedef = bolunmus if kacinci > 1 else vtden
                hedef[g] = hedef.get(g, 0) + f
            onceki = say[g]
    return {"secim": KALEM_KAYBI_SECIM, "siparis": len(kayip), "kalem": sum(kayip.values()),
            "ornekler": [ad[g] for g in list(kayip)[:MUKERRER_ORNEK]],
            "bolunmus_siparis": len(bolunmus), "bolunmus_kalem": sum(bolunmus.values()),
            "bolunmus_ornekler": [ad[g] for g in list(bolunmus)[:MUKERRER_ORNEK]],
            "veritabani_siparis": len(vtden), "veritabani_kalem": sum(vtden.values())}


def _araliklar(satirlar: List[int]) -> List[List[int]]:
    out: List[List[int]] = []
    for i in sorted(satirlar):
        if out and i == out[-1][1] + 1:
            out[-1][1] = i
        else:
            out.append([i, i])
    return out


def _atlanir(tur: str, secim: Optional[str], mode: str, kimlik: bool) -> bool:
    if tur == "dosya_ici":                   # Tur 21D Ş2 (KAPI kararı): dosya İÇİ birebir özdeş satır hiçbir seçimde
        return False                         # atlanmaz — meşru çift kalem olabilir; yalnız sayılır, uyarı olarak görünür
    if secim == "atla":                      # ilk kazanır; tümünü yaz (replace) firmanın kayıtlarını zaten silip yazar —
        return not (tur == "veritabaninda" and mode == "replace")   # veritabanındakini atlamak onu kaybettirirdi
    if secim == "guncelle":                  # son kazanır: kayıt sonraki dosyada/yüklemede güncellenir; birebir aynı
        return not kimlik                    # kimliksiz: dosyalar arası birebir aynı satırın ikinci kopyası yazılmaz
    return False                             # hepsi / None (eski davranış)


def _silme_anahtari(vt: str, r: List[Any], esl: Dict[str, Any]) -> Optional[tuple]:
    """Tur 21D (DENETIM-22 K1): satırın 'tümünü yaz' (replace) SİLME kapsamındaki anahtarı — importer._replace_sil
    firma kapsamlıdır (tür + firma); teklif (TeklifReplaceKumesi) talep no + firma grubunu siler. Firma eşlenmemiş /
    boşsa None (importer o satırı yazmaz, hiçbir şey silmez). Numara anahtarıyla eşlenir: kapsam fazla sayılabilir,
    az sayılmaz (fazlası atlanmayıp yazılır — kayıt kaybolmaz)."""
    fc = esl.get("company_code")
    firma = _firma_anahtari(_str(r, fc)) if _gecerli_kol(fc) else None
    if firma is None:
        return None
    if vt != "quotes":
        return (firma,)
    nc = esl.get("internal_req_no")
    no = _str(r, nc) if _gecerli_kol(nc) else None
    return (firma, numara_anahtari(no) or no.upper()) if no else None


def _mukerrer_tara(vt: str, parcalar, mapping: Dict[str, Any], db_kume: Optional[set], match_key: str = "order_no",
                   db_getir=None):
    """parcalar (uygulama sırası): (kaynak, satirlar, ilk_ham_satir, secim, mode[, mapping, match_key]).
    Dönen: (özet {dosyalar_arasi, veritabaninda, dosya_ici, icerik_farkli, toplam, kimlik_var, ornekler[], kaynak{}},
    haric {kaynak_id: [[baş, son] ham satır]} — yalnız seçimi atla/guncelle olan ve atlanacak satırı olan kaynaklar).
    Sınıflar ayrıktır (satır bir kez sayılır): dosyalar arası > veritabanında > dosya içi.
    Tur 21D (K1): "veritabanında" UYGULAMA ANINDAKİ duruma göredir — önceki bir replace kaynağının silme kapsamındaki
    (`_silme_anahtari`) kayıt artık veritabanında değildir, atlanmaz; replace'in kendi yazdıkları "dosyalar arası"."""
    gorulen_grup: set = set()
    silinen: set = set()                     # önceki replace kaynaklarının silme kapsamı (uygulama sırası)
    gorulen_ozet: set = set()
    say = {"dosyalar_arasi": 0, "veritabaninda": 0, "dosya_ici": 0, "icerik_farkli": 0}
    havuz: Dict[str, List[Dict[str, Any]]] = {"dosyalar_arasi": [], "veritabaninda": [], "dosya_ici": []}
    kaynak_say: Dict[Any, Dict[str, int]] = {}
    haric: Dict[str, List[List[int]]] = {}
    kimlik_hep, db_var = True, db_kume is not None
    alanlar: Optional[List[str]] = None
    for parca in parcalar:
        k, satirlar, ilk, secim, mode = parca[:5]
        esl = parca[5] if len(parca) > 5 else mapping
        mk = parca[6] if len(parca) > 6 else match_key
        tanim = _kimlik_tanimi(vt, esl, mk)
        kimlik = tanim is not None
        kimlik_hep = kimlik_hep and kimlik
        if alanlar is None:
            alanlar = list(tanim[0] + tanim[1]) if tanim else []
        db = db_kume
        if kimlik and db is None and db_getir is not None:
            db = db_getir(mk, tanim[1])
            db_var = db is not None
        bu_ozet: set = set()
        bu_grup: set = set()
        atlanan: List[int] = []
        ks = {"dosyalar_arasi": 0, "veritabaninda": 0, "dosya_ici": 0}
        for j, r in enumerate(satirlar):
            oz = _satir_ozeti(r)
            if oz is None:
                continue
            tur = None
            g = _grup(r, esl, tanim) if kimlik else None
            if g is not None and g in gorulen_grup:
                tur = "dosyalar_arasi"
                if oz not in gorulen_ozet:
                    say["icerik_farkli"] += 1
            elif g is not None and db is not None and g in db and not (silinen and _silme_anahtari(vt, r, esl)
                                                                         in silinen):
                tur = "veritabaninda"
            elif oz in bu_ozet:
                tur = "dosya_ici"
            elif g is None and oz in gorulen_ozet:
                tur = "dosyalar_arasi"
            if g is not None:
                bu_grup.add(g)
            bu_ozet.add(oz)
            if tur is None:
                continue
            say[tur] += 1
            ks[tur] += 1
            if len(havuz[tur]) < MUKERRER_ORNEK:
                havuz[tur].append({"dosya_id": k.dosya.id if k else None, "kaynak": k.id if k else None,
                                   "dosya": k.dosya.ad if k else None, "sayfa": k.sayfa if k else None,
                                   "satir": ilk + j + 1, "tur": tur})
            if _atlanir(tur, secim, mode, kimlik):
                atlanan.append(ilk + j)
        gorulen_grup |= bu_grup
        gorulen_ozet |= bu_ozet
        if mode == "replace":                # bu kaynak uygulanınca kapsamı silinmiş olur → sonrakiler için DB'de yok
            silinen |= {a for a in (_silme_anahtari(vt, r, esl) for r in satirlar) if a is not None}
        kid = k.id if k else None
        kaynak_say[kid] = dict(ks, atlanacak=len(atlanan))
        if atlanan and kid is not None:
            haric[kid] = _araliklar(atlanan)
    ornekler: List[Dict[str, Any]] = []
    for i in range(MUKERRER_ORNEK):                   # türler arasında dönüşümlü: her sınıftan örnek görünsün
        for tur in ("dosyalar_arasi", "veritabaninda", "dosya_ici"):
            if i < len(havuz[tur]) and len(ornekler) < MUKERRER_ORNEK:
                ornekler.append(havuz[tur][i])
    return ({"dosyalar_arasi": say["dosyalar_arasi"],
             "veritabaninda": say["veritabaninda"] if (kimlik_hep and db_var) else None,
             "dosya_ici": say["dosya_ici"], "icerik_farkli": say["icerik_farkli"],
             "toplam": say["dosyalar_arasi"] + say["veritabaninda"] + say["dosya_ici"],
             "kimlik_var": kimlik_hep and alanlar is not None, "kimlik_alanlari": alanlar or [],
             "ornekler": ornekler, "kaynak": kaynak_say}, haric)


def _okuyucu(d: _Dosya, sayfa: Optional[str]):
    ham = imp._ham_al(d.y, sayfa)
    return _OnbellekliKaynak(SimpleNamespace(tur="csv" if d.y.suffix == ".csv" else "excel", ad=d.ad), ham)


def _kaynak_okumasi(k: _Kaynak):
    """Son önizlemenin başlık kararıyla okuma (başlıklar + tembel satırlar). Okunamazsa None."""
    if k.dosya.y is None or not k.parametreler:
        return None
    try:
        return _okuyucu(k.dosya, k.sayfa).oku(_okuma(k.parametreler, k.sayfa))
    except Exception:
        return None


def _bas_norm(h: Any) -> str:
    return " ".join(str(h if h is not None else "").split()).casefold()


def _imza(basliklar: List[Any], par: Dict[str, Any]) -> tuple:
    if par.get("baslik_yok"):
        return ("#basliksiz", len(basliklar))
    t = [_bas_norm(h) for h in basliklar]
    while t and t[-1] == "":
        t.pop()
    return tuple(t)


def _imza_farki(ref: List[Any], bu: List[Any]) -> str:
    rn, bn = [_bas_norm(h) for h in ref], [_bas_norm(h) for h in bu]

    def liste(x):
        return ", ".join(f"'{str(h).strip()}'" for h in x[:3]) + (f" (+{len(x) - 3})" if len(x) > 3 else "")
    yok = [ref[i] for i, h in enumerate(rn) if h and h not in bn]
    fazla = [bu[i] for i, h in enumerate(bn) if h and h not in rn]
    parca = ([liste(yok) + " yok"] if yok else []) + ([liste(fazla) + " fazla"] if fazla else [])
    return "Sütunlar farklı: " + (" · ".join(parca) if parca else "sütun sırası farklı")


def _dosya_carpimi(satirlar: List[List[Any]], mapping: Dict[str, Any]) -> Dict[str, Any]:
    genislik = max([0] + [len(r) for r in satirlar])
    kol = imp._kolonlar(satirlar, genislik)
    disla = set(imp._toplam_satirlari(satirlar, kol, mapping))
    c = imp._carpim_saglamasi(kol, disla, mapping)
    oran = (round(100.0 * c["tutan"] / c["toplam"], 1)
            if c.get("durum") == "hesaplandi" and c.get("toplam") else None)
    return {"oran": oran, "durum": c.get("durum"), "tutan": c.get("tutan"), "toplam": c.get("toplam"),
            "neden": c.get("neden")}


def _tipsiz_engeli(satirlar: List[List[Any]], mapping: Dict[str, Any]) -> Optional[str]:
    """Tur 38 entegre: uygulamanın tipsiz numara çakışması reddi (siparkimlik B6) önizlemede — AYNI fonksiyon, AYNI mesaj;
    önizleme "hazır" deyip uygulama 400 dönmesin (önizleme = uygulama)."""
    conn = get_db()
    try:
        svc.tipsiz_siparis_cakisma_kontrol(svc.KimlikOnbellegi(conn), satirlar, mapping)
    except svc.TipsizSiparisCakismasi as e:
        return str(e)
    finally:
        conn.close()
    return None


def _tur_hesabi(p: _Paket, vt: str, uyeler: List[_Kaynak], mapping: Dict[str, Any], izinli) -> Dict[str, Any]:
    """Türün birleşik sağlaması + dosya dosya oran + mükerrer özeti (önbellekli: aynı veri + aynı eşleme yeniden
    hesaplanmaz)."""
    anahtar = (imp._veri_izi(), tuple((k.id, json.dumps(k.parametreler, sort_keys=True, default=str)) for k in uyeler),
               json.dumps(mapping, sort_keys=True), None if izinli is None else tuple(sorted(izinli)))
    with p.kilit:
        onb = p.tur_onbellek.get(vt)
    if onb and onb[0] == anahtar:
        return onb[1]
    basliklar: List[Any] = []
    hepsi: List[List[Any]] = []
    saglama_dosya = []
    tipsiz_engel: Dict[str, str] = {}                # kaynak → uygulamanın ret mesajı (B6)
    for k in uyeler:
        o = _kaynak_okumasi(k)
        if o is None:
            continue
        b, satirlar = o
        satirlar = list(satirlar)
        basliklar = basliklar or list(b)
        hepsi.extend(satirlar)
        try:
            sd = _dosya_carpimi(satirlar, mapping)
        except Exception as e:                       # ek bilgi: önizlemeyi düşürmez
            sd = {"oran": None, "durum": "yapilamadi", "neden": f"{type(e).__name__}: {e}"[:200]}
        saglama_dosya.append({"dosya_id": k.dosya.id, "kaynak": k.id, "dosya": k.dosya.ad, **sd})
        if vt == "orders":
            engel = _tipsiz_engeli(satirlar, mapping)
            if engel:
                tipsiz_engel[k.id] = engel
    out: Dict[str, Any] = {"saglama": None, "saglama_dosya": saglama_dosya, "tipsiz_engel": tipsiz_engel}
    try:
        sv = imp._sihirbaz_verisi({"headers": basliklar, "suggested_mappings": {vt: mapping},
                                   "tur_onerisi": {"tur": vt}}, hepsi, None)
        out["saglama"] = sv["saglama"]
    except Exception as e:
        out["saglama_hata"] = f"{type(e).__name__}: {e}"[:300]
    del hepsi

    def parcalar():
        for k in uyeler:
            o = _kaynak_okumasi(k)
            if o is not None:
                yield (k, list(o[1]), o.ilk_veri_satiri - 1, None, "merge")
    def db_getir(match_key, ek):
        try:
            return _db_kimlikleri(vt, match_key, izinli, ek)
        except Exception:
            return None                              # karşılaştırılamadı → veritabaninda null ("veri yok")
    mk, _ = _mukerrer_tara(vt, parcalar(), mapping, None, db_getir=db_getir)
    kaynak_say = mk.pop("kaynak")
    out["mukerrer"] = mk
    out["mukerrer_dosya"] = {kid: {a: n for a, n in v.items() if a != "atlanacak"}     # önizlemede seçim yok
                             for kid, v in kaynak_say.items()}
    try:                                             # reddedilecek kaynak hiçbir kalem silmez → sayılmaz
        out["kalem_kaybi"] = _kalem_kaybi(vt, [k for k in uyeler if k.id not in tipsiz_engel], mapping, izinli)
    except Exception:                                # ek bilgi: önizlemeyi düşürmez
        out["kalem_kaybi"] = None
    with p.kilit:
        p.tur_onbellek[vt] = (anahtar, out)
    return out


def _turler(p: _Paket, kaynaklar: List[_Kaynak], ozetler: List[Dict[str, Any]], izinli) -> List[Dict[str, Any]]:
    bilgi = []                                       # (kaynak, özet, başlıklar, imza, kendi türü)
    for k, o in zip(kaynaklar, ozetler):
        k.tur_uyesi, k.uyumlu = None, False
        if o["durum"] == "hata" or not o["satir"]:
            continue
        ok = _kaynak_okumasi(k)
        if ok is None:
            continue
        basliklar = list(ok[0])
        vt = (o["tur"] or {}).get("veri_turu")
        kendi = vt if o["durum"] in ("hazir", "onay_bekler") and vt in SIRA else None
        bilgi.append((k, o, basliklar, _imza(basliklar, k.parametreler), kendi))
    oylar: Dict[str, Counter] = {}
    ilk_baslik: Dict[tuple, List[Any]] = {}
    for k, o, b, im, kendi in bilgi:
        ilk_baslik.setdefault(im, b)
        if kendi:
            oylar.setdefault(kendi, Counter())[im] += 1
    ref = {vt: c.most_common(1)[0][0] for vt, c in oylar.items()}       # eşitlikte ilk görülen
    uyeler: Dict[str, List[tuple]] = {vt: [] for vt in ref}
    for k, o, b, im, kendi in bilgi:
        eslesen = [vt for vt in SIRA if ref.get(vt) == im]
        if eslesen:
            hedef, uyumlu = (kendi if kendi in eslesen else eslesen[0]), True
        elif kendi:
            hedef, uyumlu = kendi, False
        else:
            continue
        k.tur_uyesi, k.uyumlu = hedef, uyumlu
        uyeler[hedef].append((k, o, b, uyumlu, kendi))
    out = []
    for vt in [t for t in SIRA if uyeler.get(t)]:
        liste = uyeler[vt]
        uyumlular = [x for x in liste if x[3]]
        temsil = next((x for x in uyumlular if x[4] == vt and x[1]["durum"] == "hazir"), None) \
            or next((x for x in uyumlular if x[4] == vt), uyumlular[0] if uyumlular else liste[0])
        esleme = temsil[1].get("esleme") or {}
        mapping = dict(esleme.get("mapping") or {})
        etiket = dosya_svc.TUR_ETIKET.get(vt) or vt
        dosyalar = []
        for k, o, b, uyumlu, kendi in liste:
            satir = {"dosya_id": k.dosya.id, "kaynak": k.id, "ad": k.dosya.ad, "sayfa": k.sayfa, "satir": o["satir"],
                     "uyumlu": uyumlu, "durum": "hazir", "neden": None, "mukerrer": None}
            if not uyumlu:
                satir.update(durum="farkli", neden=_imza_farki(ilk_baslik[ref[vt]], b))
            else:
                engel = [n for n in o["nedenler"] if kendi == vt and
                         (n.startswith("Güvenlik kapısı") or n.startswith("İlk satırın başlık"))]
                bilgi_notu = ([f"Türü sütunlarından: {etiket} dosyalarıyla aynı sütunlar"] if kendi != vt else [])
                satir.update(durum="onay_bekler" if engel else "hazir", neden=(engel + bilgi_notu or [None])[0])
            dosyalar.append(satir)
        ks = [x[0] for x in uyumlular]
        hesap = _tur_hesabi(p, vt, ks, mapping, izinli) if ks and mapping else \
            {"saglama": None, "saglama_dosya": [], "mukerrer": None, "mukerrer_dosya": {}}
        for d in dosyalar:
            d["mukerrer"] = (hesap.get("mukerrer_dosya") or {}).get(d["kaynak"])
            engel = (hesap.get("tipsiz_engel") or {}).get(d["kaynak"])
            if engel:                                # uygulama bu kaynağı reddeder: aynı mesaj, hazır değil
                d.update(durum="onay_bekler", neden=engel)
        puanlar = [x[1]["tur"]["puan"] for x in uyumlular if x[4] == vt and (x[1]["tur"] or {}).get("puan") is not None]
        tam = bool(esleme.get("tam"))
        out.append({
            "veri_turu": vt, "etiket": etiket,
            "durum": "hazir" if tam and all(d["durum"] == "hazir" for d in dosyalar if d["uyumlu"]) else "onay_bekler",
            "guven": min(puanlar) if puanlar else None,
            "emin": all(bool((x[1]["tur"] or {}).get("emin")) for x in uyumlular if x[4] == vt),
            "profil": esleme.get("profil"), "esleme": esleme, "temsilci": temsil[0].id,
            "dosyalar": dosyalar, "dosya_sayisi": len(ks), "farkli_dosya": len(liste) - len(ks),
            "toplam_satir": sum(int(d["satir"] or 0) for d in dosyalar if d["uyumlu"]),
            "saglama": hesap.get("saglama"), "saglama_dosya": hesap.get("saglama_dosya") or [],
            **({"saglama_hata": hesap["saglama_hata"]} if hesap.get("saglama_hata") else {}),
            "mukerrer": hesap.get("mukerrer"), "mukerrer_secim": "guncelle",
            "kalem_kaybi": hesap.get("kalem_kaybi")})     # Tur 21D Ş1: önerilen varsayılan
    return out


def _paket_onizle(kimlik: str, p: _Paket, izinli) -> Dict[str, Any]:
    with p.kilit:
        kaynaklar = list(p.kaynaklar.values())
        dosyalar = list(p.dosyalar.values())
    ozetler = [_kaynak_ozeti(p, k, izinli, coklu=len(kaynaklar) > 1) for k in kaynaklar]
    turler = _turler(p, kaynaklar, ozetler, izinli)
    for k, o in zip(kaynaklar, ozetler):
        k.durum, k.hata = o["durum"], (o["nedenler"] or [None])[0] if o["durum"] == "hata" else None
    sirali = sorted([o for o in ozetler if o["durum"] in ("hazir", "onay_bekler") and (o["tur"] or {}).get("veri_turu")
                     in SIRA], key=lambda o: SIRA.index(o["tur"]["veri_turu"]))     # kararlı: dosya/sayfa sırası korunur
    say = {dur: sum(1 for o in ozetler if o["durum"] == dur) for dur in ("hazir", "onay_bekler", "atlandi", "hata")}
    turler_say = {}
    for o in ozetler:
        vt = (o["tur"] or {}).get("veri_turu")
        if o["durum"] in ("hazir", "onay_bekler") and vt:
            turler_say[vt] = turler_say.get(vt, 0) + 1
    return {"paket": kimlik, "dosyalar": [{"dosya_id": d.id, "ad": d.ad, "yukleme_belirteci": d.belirtec,
                                           "hata": d.hata, "kaynaklar": list(d.kaynaklar)} for d in dosyalar],
            "kaynaklar": ozetler,
            "sira": [o["kaynak"] for o in sirali], "sira_gerekce": SIRA_GEREKCE,
            "ozet": {"dosya": len(dosyalar), "kaynak": len(ozetler), **say,
                     "satir": sum(o["satir"] or 0 for o in ozetler if o["durum"] in ("hazir", "onay_bekler")),
                     "turler": turler_say, "tumu_hazir": bool(sirali) and say["onay_bekler"] == 0,
                     "tur_sayisi": len(turler)},
            "turler": turler, "mukerrer_secimleri": list(MUKERRER_SECIMLERI),
            "sure_sn": PAKET_SURE_SN}


@router.post("/paket")
async def paket_olustur(files: List[UploadFile] = File(...), user=Depends(iceri_aktar_yetkisi)):
    """Yeni yükleme paketi: seçilen dosyalar (xlsx/xls/csv, birden çok) → her sayfa ayrı kaynak → önizleme.
    Yanıt: {paket, dosyalar[], kaynaklar[{kaynak, dosya_id, dosya, sayfa, yukleme_belirteci, durum hazir|onay_bekler|
    atlandi|hata, nedenler[], satir, tur{veri_turu, etiket, puan, emin, fark, uymuyor, kanit[], adaylar[]},
    esleme{veri_turu, mapping, kaynagi oneri|profil, profil, eksik_zorunlu[], tam}, kapi, baslik}], sira[], ozet}."""
    if not files:
        raise HTTPException(400, "En az bir dosya seçin")
    p = _Paket(imp._sahip(user))
    await _dosyalari_ekle(p, files)
    kimlik = _PAKETLER.ekle(p)
    return await run_in_threadpool(_paket_onizle, kimlik, p, izinli_firmalar(user))


@router.post("/paket/{paket}/dosya")
async def paket_dosya_ekle(paket: str, files: List[UploadFile] = File(...), user=Depends(iceri_aktar_yetkisi)):
    """Pakete dosya ekler (yanlış dosyayı değiştirmek: DELETE …/dosya/{id} + bu uç). Yanıt: paket önizlemesi."""
    p = _PAKETLER.al(paket, imp._sahip(user))
    await _dosyalari_ekle(p, files)
    return await run_in_threadpool(_paket_onizle, paket, p, izinli_firmalar(user))


def _ilerleme_ozeti(p: _Paket) -> Dict[str, Any]:
    """Tur 35C: `durum` yok | hazirlaniyor (ön denetim + mükerrer planı) | yaziliyor | bitti | durdu; `islenen` biten
    kaynak sayısı, `toplam` uygulanacak kaynak, `sira`/`kaynak`/`dosya` şu an işlenen; `kuru` önce dene mi.
    DENETIM-35C: `durdu` = bir kaynak hata verdi (`hata_sira`/`hata_kaynak`/`hata_dosya`) ya da istek reddedildi;
    `yazilan` uygulanan kaynak sayısı (kuru denemede "yazılacak")."""
    il = p.ilerleme
    if il is None:
        return {"durum": "yok", "islenen": 0, "toplam": 0, "denetlenen": 0, "sira": None, "kaynak": None, "dosya": None,
                "kuru": None, "yazilan": 0, "hata_sira": None, "hata_kaynak": None, "hata_dosya": None, "gecen_sn": None}
    out = dict(il)
    bas = out.pop("_bas", None)
    out["gecen_sn"] = round((out.pop("_bit", None) or time.monotonic()) - bas, 1) if bas is not None else None
    return out


@router.get("/paket/{paket}")
def paket_getir(paket: str, ilerleme: bool = False, user=Depends(iceri_aktar_yetkisi)):
    """Paket önizlemesi. Tur 35C `ilerleme=true`: yalnız `{paket, ilerleme}` (önizleme hesaplanmaz — uygulama sürerken
    sık okunur): durum, islenen/toplam, şu an işlenen kaynak ve dosya, geçen saniye."""
    p = _PAKETLER.al(paket, imp._sahip(user))
    if ilerleme:
        return {"paket": paket, "ilerleme": _ilerleme_ozeti(p)}
    return _paket_onizle(paket, p, izinli_firmalar(user))


def _dosya_birak(p: _Paket, d: _Dosya) -> None:
    for kid in d.kaynaklar:
        p.kaynaklar.pop(kid, None)
    p.dosyalar.pop(d.id, None)
    if d.belirtec:
        imp._ONBELLEK.sil(d.belirtec, p.sahip)
    d.y = None


@router.delete("/paket/{paket}/dosya/{dosya_id}")
def paket_dosya_kaldir(paket: str, dosya_id: str, user=Depends(iceri_aktar_yetkisi)):
    """Dosyayı tüm sayfalarıyla paketten çıkarır; yükleme belirteci ve bellekteki dosya hemen düşer."""
    p = _PAKETLER.al(paket, imp._sahip(user))
    with p.kilit:
        d = p.dosyalar.get(dosya_id)
        if d is None:
            raise HTTPException(404, "Bu dosya pakette yok")
        _dosya_birak(p, d)
    return _paket_onizle(paket, p, izinli_firmalar(user))


@router.delete("/paket/{paket}/kaynak/{kaynak_id}")
def paket_kaynak_kaldir(paket: str, kaynak_id: str, user=Depends(iceri_aktar_yetkisi)):
    """Tek kaynağı (sayfayı) paketten çıkarır; o sayfanın bellekteki okuması ve önizleme sonuçları atılır. Dosyanın son
    kaynağıysa dosya da (belirteciyle) düşer."""
    p = _PAKETLER.al(paket, imp._sahip(user))
    with p.kilit:
        k = p.kaynaklar.get(kaynak_id)
        if k is None:
            raise HTTPException(404, "Bu kaynak pakette yok")
        d = k.dosya
        if len(d.kaynaklar) <= 1:
            _dosya_birak(p, d)
        else:
            p.kaynaklar.pop(kaynak_id)
            d.kaynaklar.remove(kaynak_id)
            if d.y is not None:
                with d.y.kilit:
                    d.y.ham.pop(k.sayfa, None)
                    for a in [a for a in d.y.sonuc if a[0] == k.sayfa]:
                        del d.y.sonuc[a]
                    d.y.son_karar.pop(k.sayfa, None)
    return _paket_onizle(paket, p, izinli_firmalar(user))


@router.delete("/paket/{paket}")
def paket_temizle(paket: str, user=Depends(iceri_aktar_yetkisi)):
    """Paketi (tüm dosyalar + belirteçler) bırakır."""
    _PAKETLER.sil(paket, imp._sahip(user))
    return {"ok": True, "paket": None}


# ─── Uygulama ────────────────────────────────────────────────────────────────

class PaketKaynakUygula(BaseModel):
    kaynak: str
    veri_turu: str                                          # kullanıcının onayladığı tür (öneri otomatik uygulanmaz)
    mapping: Dict[str, Optional[int]]                       # kullanıcının onayladığı eşleme

    @field_validator("veri_turu")
    @classmethod
    def _eski_tur(cls, v: str) -> str:
        return veri_turu(v)

    mode: str = "merge"
    replace_onay: bool = False                              # 17A H3: tümünü yaz (replace) gerçek uygulamada zorunlu
    gerekce: str = ""                                       # K9: kapı uyarısı varken zorunlu
    sablon_id: Optional[int] = None
    reddedilen: Dict[str, Optional[int]] = Field(default_factory=dict)
    rates: Dict[str, float] = Field(default_factory=dict)
    match_key: str = "order_no"
    store_unmapped: bool = True
    # başlık kararı: hiçbiri verilmezse paket önizlemesinin kararı (tek dosya akışındaki yükleme belirteci kuralı)
    baslik_yok: Optional[bool] = None
    header_row: Optional[int] = None
    baslik_satir_sayisi: Optional[int] = None
    ayikla: Optional[List[int]] = None
    skip_rows: int = 0
    # Tur 21A: None = eski davranış (hiçbir satır atlanmaz, yanıtta mukerrer_atlandi null); atla | guncelle | hepsi
    mukerrer_secim: Optional[str] = None


class PaketTurUygula(BaseModel):
    """Tur 21A: TÜR kararı — eşleme bir kez verilir, türün sütunları uyan tüm kaynaklarına yayılır (her biri yine ayrı
    yükleme kaydı). `kaynaklar` verilmezse türün son önizlemedeki uyumlu kaynaklarının hepsi; `cikar` hariç tutulur;
    istekte ayrıca `kaynaklar[]` ile (ayrı eşlenen) gelen kaynak tür kararından düşer."""
    veri_turu: str
    mapping: Dict[str, Optional[int]]

    @field_validator("veri_turu")
    @classmethod
    def _eski_tur(cls, v: str) -> str:
        return veri_turu(v)

    kaynaklar: Optional[List[str]] = None
    cikar: List[str] = Field(default_factory=list)
    mode: str = "merge"
    replace_onay: bool = False
    gerekce: str = ""
    sablon_id: Optional[int] = None
    reddedilen: Dict[str, Optional[int]] = Field(default_factory=dict)
    rates: Dict[str, float] = Field(default_factory=dict)
    match_key: str = "order_no"
    store_unmapped: bool = True
    mukerrer_secim: str = "guncelle"         # Tur 21D Ş1 (KAPI): gönderilmezse güncelle — sessiz "atla" yok


class PaketUygula(BaseModel):
    kaynaklar: List[PaketKaynakUygula] = Field(default_factory=list)
    turler: List[PaketTurUygula] = Field(default_factory=list)          # Tur 21A
    dry_run: bool = False


def _secim_denetle(secim: Optional[str], kaynak: Optional[str] = None, tur: Optional[str] = None) -> None:
    if secim is not None and secim not in MUKERRER_SECIMLERI:
        raise HTTPException(400, {"mesaj": f"Geçersiz mukerrer_secim '{secim}' — seçenekler: "
                                           f"{', '.join(MUKERRER_SECIMLERI)}; hiçbir şey yazılmadı",
                                  "alan": "mukerrer_secim", "kaynak": kaynak, "veri_turu": tur})


def _turleri_yay(p: _Paket, req: PaketUygula) -> List[PaketKaynakUygula]:
    """Tür kararlarını kaynak kararlarına açar (ön denetim: hatada hiçbir şey yazılmaz)."""
    acik = {s.kaynak for s in req.kaynaklar}
    out: List[PaketKaynakUygula] = []
    gorulen = set()
    for t in req.turler:
        if t.veri_turu not in DATA_TYPES:
            raise HTTPException(400, {"mesaj": f"Geçersiz veri türü: {t.veri_turu}", "veri_turu": t.veri_turu})
        if t.veri_turu in gorulen:
            raise HTTPException(400, {"mesaj": f"Tür iki kez seçildi: {t.veri_turu}", "veri_turu": t.veri_turu})
        gorulen.add(t.veri_turu)
        _secim_denetle(t.mukerrer_secim, tur=t.veri_turu)
        uyeler = [k for k in p.kaynaklar.values() if k.tur_uyesi == t.veri_turu]
        if not uyeler:
            raise HTTPException(400, {"mesaj": f"Pakette bu türde dosya yok: {t.veri_turu}", "veri_turu": t.veri_turu})
        if t.kaynaklar is not None:
            secilen = []
            for kid in t.kaynaklar:
                k = p.kaynaklar.get(kid)
                if k is None or k.tur_uyesi != t.veri_turu:
                    raise HTTPException(400, {"mesaj": f"Kaynak bu türde değil: {kid}", "kaynak": kid,
                                              "veri_turu": t.veri_turu})
                if not k.uyumlu:
                    raise HTTPException(400, {
                        "mesaj": (f"Sütunlar farklı ({k.dosya.ad}) — türün eşlemesiyle birleştirilmez; çıkarın ya da "
                                  "ayrı eşleyin. Hiçbir şey yazılmadı"), "kaynak": kid, "veri_turu": t.veri_turu})
                secilen.append(k)
        else:
            secilen = [k for k in uyeler if k.uyumlu]
        cikar = set(t.cikar)
        secilen = [k for k in secilen if k.id not in acik and k.id not in cikar]
        if not secilen:
            raise HTTPException(400, {"mesaj": f"Bu türde uygulanacak dosya kalmadı: {t.veri_turu}",
                                      "veri_turu": t.veri_turu})
        for k in secilen:
            out.append(PaketKaynakUygula(
                kaynak=k.id, veri_turu=t.veri_turu, mapping=dict(t.mapping), mode=t.mode, replace_onay=t.replace_onay,
                gerekce=t.gerekce, sablon_id=t.sablon_id, reddedilen=dict(t.reddedilen), rates=dict(t.rates),
                match_key=t.match_key, store_unmapped=t.store_unmapped, mukerrer_secim=t.mukerrer_secim))
    return out


def _baslik_prm(k: _Kaynak, s: PaketKaynakUygula) -> Dict[str, Any]:
    if s.baslik_yok is not None or s.header_row is not None:
        return {"baslik_yok": s.baslik_yok, "header_row": s.header_row,
                "baslik_satir_sayisi": s.baslik_satir_sayisi or 1,
                "ayikla_json": json.dumps(s.ayikla) if s.ayikla is not None else ""}
    par = k.parametreler
    if not par:                                 # önizlenmemiş kaynak: /apply'ın K1 kuralı (belirsizse 422)
        return {"baslik_yok": None, "header_row": None, "baslik_satir_sayisi": s.baslik_satir_sayisi or 1,
                "ayikla_json": json.dumps(s.ayikla) if s.ayikla is not None else ""}
    if par.get("baslik_yok"):
        return {"baslik_yok": True, "header_row": None, "baslik_satir_sayisi": 1, "ayikla_json": ""}
    ayikla = s.ayikla if s.ayikla is not None else (par.get("ayikla") or [])
    return {"baslik_yok": False, "header_row": int(par.get("baslik_satiri") or 0),
            "baslik_satir_sayisi": s.baslik_satir_sayisi or int(par.get("baslik_satir_sayisi") or 1),
            "ayikla_json": json.dumps(list(ayikla)) if ayikla else ""}


def _sonuc_ozeti(r: Dict[str, Any]) -> Dict[str, Any]:
    return {a: r.get(a) for a in ("import_run_id", "inserted", "updated", "skipped", "total_rows", "partial",
                                  "dry_run", "kontrol_toplami", "replace_kapsami", "import_run_error",
                                  "kaynak_dosya_hatasi", "ogrenme_hatasi", "kalem_silinen_dosyada_yok",
                                  "kalem_azalan_siparis", "kalem_azalan_ornekler", "quotes_unchanged")} | {
        "hata_sayisi": len(r.get("errors") or []), "hatalar_ornek": (r.get("errors") or [])[:5],
        "yedek": (r.get("backup") or {}).get("name"), "kapi_uyarisi": len((r.get("kapi") or {}).get("uyarilar") or [])}


def _okuma_kaynagi(k: _Kaynak, s: PaketKaynakUygula, y) -> Optional[tuple]:
    """Kaynağın uygulamada okunacağı biçim: (önbellekli kaynak, okuma parametreleri, b). Başlık kararı yoksa (önizlenmemiş
    kaynak) /apply'ın K1 kuralı — belirsizse None (uygulama o kaynakta 422 verir, hiçbir şey yazmadan). Okunamazsa None
    (aynı hatayı uygulama söyler)."""
    b = _baslik_prm(k, s)
    try:
        ham = imp._ham_al(y, k.sayfa)
    except Exception:
        return None
    kaynak = _OnbellekliKaynak(SimpleNamespace(tur="csv" if y.suffix == ".csv" else "excel", ad=k.dosya.ad), ham)
    if b["header_row"] is None and not b["baslik_yok"]:
        try:
            karar = imp._k1_karari(kaynak, k.sayfa or "")
        except HTTPException:
            return None
        b = dict(b, baslik_yok=bool(karar.get("baslik_yok")), header_row=int(karar.get("baslik_satiri") or 0),
                 baslik_satir_sayisi=int(karar.get("baslik_satir_sayisi") or 1),
                 ayikla_json=json.dumps(list(karar["ayikla"])) if karar.get("ayikla") else "")
    kp: Dict[str, Any] = {"sayfa": k.sayfa}
    hr = -1 if b["baslik_yok"] else b["header_row"]
    if b["baslik_yok"]:
        kp["baslik_yok"] = True
    elif b["baslik_satir_sayisi"] == 2:
        kp["baslik_satir_sayisi"] = 2
    if b["ayikla_json"]:
        kp["ayikla"] = sorted(set(json.loads(b["ayikla_json"])))
    return kaynak, dict(kp, baslik_satiri=hr, atla=s.skip_rows), b


def _replace_firmalari(k: _Kaynak, s: PaketKaynakUygula, y) -> Dict[str, str]:
    """18G: replace kaynağının dokunacağı firma kodları {kimlik anahtarı: dosyadaki yazım}. Silme kapsamı
    (importer._replace_sil) dosyadaki firma kodlarıdır; burada DB'de henüz olmayan kodlar da sayılır (aynı paketteki
    önceki kaynak o firmayı yazabilir) ve ayıklanacak toplam satırları da okunur — ihtiyatlı (fazla sayar, az saymaz)."""
    col = imp._esleme_sutunlari({"company_code": s.mapping.get("company_code")})
    o = _okuma_kaynagi(k, s, y)
    if not col or o is None:
        return {}
    c = col[0][1]
    kaynak, prm, _ = o
    prm = {a: v for a, v in prm.items() if a != "ayikla"}
    try:
        _, satirlar = kaynak.oku(prm)
    except Exception:
        return {}
    out: Dict[str, str] = {}
    for r in satirlar:
        v = r[c] if 0 <= c < len(r) else None
        if v is None or str(v).strip() == "":
            continue
        kod = str(v).strip().upper()
        out.setdefault(numara_anahtari(kod) or kod, kod)
    return out


def _replace_cakismasi(secim: List[tuple]) -> None:
    """18G (DENETİM-18 #1): aynı pakette aynı veri türü + ortak firma için birden çok 'tümünü yaz' (replace) kaynağı
    REDDEDİLİR (kuru çalıştırma dahil, hiçbir şey yazılmadan 400). Neden: her kaynak ayrı uygulanır; ikinci kaynak
    birincinin az önce yazdığı kayıtları da siler — kuru çalıştırma kaynakları ayrı saydığından onaylanan silme sayısı
    gerçekleşenden küçük kalırdı (sessiz veri kaybı). Farklı firma kapsamlı replace'ler serbest."""
    gruplar: Dict[str, List[tuple]] = {}
    for k, s, y in secim:
        if s.mode == "replace":
            gruplar.setdefault(s.veri_turu, []).append((k, _replace_firmalari(k, s, y)))
    cakisma = []
    for tur, liste in gruplar.items():
        for i, (k1, f1) in enumerate(liste):
            for k2, f2 in liste[i + 1:]:
                ortak = sorted(f1.keys() & f2.keys())
                if ortak:
                    cakisma.append({"veri_turu": tur, "firmalar": [f1[a] for a in ortak],
                                    "kaynaklar": [{"kaynak": x.id, "dosya": x.dosya.ad, "sayfa": x.sayfa}
                                                  for x in (k1, k2)]})
    if not cakisma:
        return
    ilk = cakisma[0]
    ad = " ve ".join(x["dosya"] + (f" / {x['sayfa']}" if x["sayfa"] else "") for x in ilk["kaynaklar"])
    raise HTTPException(400, {
        "mesaj": (f"Aynı veri türü ve aynı firma için birden çok 'tümünü yaz' kaynağı var ({ad}; firma: "
                  f"{', '.join(ilk['firmalar'])}). Her kaynak ayrı uygulandığından ikincisi birincinin yazdıklarını "
                  "silerdi — paket uygulanmadı, hiçbir şey yazılmadı. Tek dosyada birleştirin ya da birini "
                  "'ekle/güncelle' yapın."),
        "alan": "mode", "cakismalar": cakisma})


def _uygula(paket: str, req: PaketUygula, request: Request, user) -> Dict[str, Any]:
    p = _PAKETLER.al(paket, imp._sahip(user))
    if not req.kaynaklar and not req.turler:
        raise HTTPException(400, "Uygulanacak kaynak seçilmedi")
    # 1) Ön denetim — hiçbir şey (yedek / denetim / yazma) başlamadan: kaynak, tür, replace onayı, eşleme
    secim: List[tuple] = []
    gorulen = set()
    with p.kilit:
        # DENETIM-35C: pakette bir uygulama / deneme sürerken ikinci iş (önce dene, başka kaynak) ilerlemenin üstüne
        # yazmasın — reddedilir, hiçbir şey yazılmaz (ilk işin ilerlemesi ve sonucu aynen kalır)
        if p.ilerleme is not None and p.ilerleme.get("durum") in ("hazirlaniyor", "yaziliyor"):
            raise HTTPException(409, {"mesaj": "Bu pakette bir uygulama sürüyor — bitmesini bekleyin; ikinci istek "
                                               "reddedildi, hiçbir şey yazılmadı", "kaynak": p.ilerleme.get("kaynak")})
        istek = list(req.kaynaklar) + _turleri_yay(p, req)          # Tur 21A: tür kararı kaynaklara yayılır
        for s in istek:
            _secim_denetle(s.mukerrer_secim, kaynak=s.kaynak)
            k = p.kaynaklar.get(s.kaynak)
            if k is None:
                raise HTTPException(400, {"mesaj": f"Kaynak pakette yok: {s.kaynak}", "kaynak": s.kaynak})
            if s.kaynak in gorulen:
                raise HTTPException(400, {"mesaj": f"Kaynak iki kez seçildi: {s.kaynak}", "kaynak": s.kaynak})
            gorulen.add(s.kaynak)
            if k.dosya.y is None or k.durum == "hata":
                raise HTTPException(400, {"mesaj": f"Kaynak okunamadı: {k.dosya.hata or k.hata}", "kaynak": s.kaynak})
            if s.veri_turu not in DATA_TYPES:
                raise HTTPException(400, {"mesaj": f"Geçersiz veri türü ({s.kaynak}). Seçenekler: {list(DATA_TYPES)}",
                                          "kaynak": s.kaynak})
            try:
                imp.mod_denetle(s.mode)                     # 18G ek: merge | replace dışı → 400 (kaynak adıyla)
            except HTTPException as e:
                raise HTTPException(400, {**e.detail, "kaynak": s.kaynak})
            imp.tumunu_degistir_kapisi(s.mode, user)        # Tur 53-P7 Ş2: replace yalnız yönetici (403)
            try:
                imp._replace_onay_denetle(s.mode, req.dry_run, s.replace_onay)
            except HTTPException as e:
                raise HTTPException(400, {**e.detail, "kaynak": s.kaynak})
            if s.header_row is not None and s.header_row < -1:
                raise HTTPException(400, {"mesaj": "header_row -1 (başlık yok) ya da büyük olmalı", "kaynak": s.kaynak})
            try:
                imp.esleme_denetle(s.mapping)                   # 18G: negatif sütun → 400 (eskiden kapıda 500)
            except HTTPException as e:
                raise HTTPException(400, {**e.detail, "kaynak": s.kaynak})
            secim.append((k, s, k.dosya.y))              # dosya nesnesi burada tutulur: uygulama sürerken kaldırılsa da
        if not req.dry_run:
            for k, _s, _y in secim:
                if k.uygulanan is not None or k.yaziliyor:
                    raise HTTPException(409, {
                        "mesaj": (f"Bu kaynak bu pakette zaten uygulandı (yükleme #{k.uygulanan}) — ikinci kez "
                                  "yazılmaz; istemiyorsanız Ayarlar › Veri yönetimi'nden geri alın"
                                  if k.uygulanan is not None else
                                  "Bu kaynak şu anda yazılıyor — ikinci istek reddedildi, hiçbir şey yazılmadı"),
                        "kaynak": k.id, "import_run_id": k.uygulanan})
            for k, _s, _y in secim:
                k.yaziliyor = True
        il = p.ilerleme = {"durum": "hazirlaniyor", "islenen": 0, "toplam": len(secim), "denetlenen": 0, "sira": None,
                           "kaynak": None, "dosya": None, "kuru": req.dry_run, "yazilan": 0, "hata_sira": None,
                           "hata_kaynak": None, "hata_dosya": None, "_bas": time.monotonic()}
    try:
        return _uygula_sirayla(req, request, user, secim, il)
    finally:
        if il["durum"] != "bitti":
            il["durum"] = "durdu"
        il.setdefault("_bit", time.monotonic())
        if not req.dry_run:
            with p.kilit:
                for k, _s, _y in secim:
                    k.yaziliyor = False


def _uygula_sirayla(req: PaketUygula, request: Request, user, secim: List[tuple],
                    il: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    il = il if il is not None else {}
    # kararlı: tür sırası, tür içinde replace önce (18G Ek 2), eşitlikte istek sırası
    secim.sort(key=lambda ks: (SIRA.index(ks[1].veri_turu), 0 if ks[1].mode == "replace" else 1))
    _replace_cakismasi(secim)                       # 18G: aynı tür + ortak firmaya iki replace → 400 (kuru dahil)
    # 2) Kapı ön denetimi: gerekçesi eksik uyarılı kaynak varsa (gerçek uygulama) paket HİÇ başlamaz. 18G: eşlenen
    #    sütunun dosyada olup olmadığı kuru çalıştırmada da burada denetlenir (aralık dışı sütun → 400).
    eksik = []
    for j, (k, s, y) in enumerate(secim, start=1):
        il["denetlenen"] = j                        # Tur 35C: ön denetim de ilerler (her kaynak okunur)
        b = _baslik_prm(k, s)
        if b["header_row"] is None and not b["baslik_yok"]:
            continue                                # K1 kuralı uygulamada; kapıyı orada hesaplar
        o = _okuma_kaynagi(k, s, y)
        if o is None:
            continue                                # okuma hatasını uygulama söyler
        kaynak, prm, _ = o
        try:
            kapi, _, _ = imp._kapi_hazirla(kaynak, prm, data_type=s.veri_turu, mapping=s.mapping,
                                           sablon_id=s.sablon_id, dry_run=True, gerekce="", sutun_siniri=True)
        except HTTPException as e:                  # 18G: dosyada olmayan sütun → paket hiç başlamaz
            raise HTTPException(400, {**e.detail, "kaynak": k.id})
        if not req.dry_run and kapi and kapi.get("uyarilar") and not (s.gerekce or "").strip():
            eksik.append({"kaynak": k.id, "dosya": k.dosya.ad, "sayfa": k.sayfa, "kapi": kapi})
    if eksik:
        raise HTTPException(400, {"mesaj": "Güvenlik kapısı uyarısı olan kaynak(lar) gerekçesiz — paket "
                                           "uygulanmadı, hiçbir şey yazılmadı", "kaynaklar": eksik})
    # 2b) Tur 21A mükerrer planı — yazma BAŞLAMADAN, uygulama sırasıyla; veritabanı karşılaştırması paketin başındaki
    #     hâle karşı (paketin kendi yazdıkları "dosyalar arası" sayılır), Tur 21D: önceki replace'in sildiği kapsam
    #     hariç (uygulama anındaki hâl). Kuru ve gerçek uygulama aynı planı kullanır.
    haric, mk_say = _mukerrer_plani(secim, izinli_firmalar(user))
    # 3) Sırayla uygula — her kaynak AYRI yükleme kaydı (kendi yedeği + denetimi); hata → sonrakiler DURUR
    kimlik = "pk-" + secrets.token_hex(6)
    toplam = len(secim)
    sonuclar: List[Dict[str, Any]] = []
    hata: Optional[Dict[str, Any]] = None
    for i, (k, s, y) in enumerate(secim, start=1):
        ms = mk_say.get(k.id)
        satir = {"kaynak": k.id, "dosya": k.dosya.ad, "sayfa": k.sayfa, "veri_turu": s.veri_turu, "sira": i,
                 "mode": s.mode, "mukerrer_secim": s.mukerrer_secim,
                 "mukerrer_atlandi": (None if s.mukerrer_secim is None else
                                      sum(b - a + 1 for a, b in haric.get(k.id, []))),
                 "mukerrer": ({a: ms[a] for a in ("dosyalar_arasi", "veritabaninda", "dosya_ici")} if ms else None)}
        if hata is not None:
            sonuclar.append({**satir, "durum": "yapilmadi", "neden": f"{hata['kaynak']} hata verdi — paket durdu"})
            continue
        b = _baslik_prm(k, s)
        isaret = {"kimlik": kimlik, "sira": i, "toplam": toplam, "kaynak": k.id, "sayfa": k.sayfa}
        il.update(durum="yaziliyor", sira=i, kaynak=k.id, dosya=k.dosya.ad, islenen=i - 1)
        try:
            r = imp.dosya_uygula(
                request, user, ad=k.dosya.ad, content=y.content, mapping=dict(s.mapping),
                data_type=s.veri_turu, header_row=b["header_row"], skip_rows=s.skip_rows, mode=s.mode,
                fallback_rates={a.upper(): float(v) for a, v in s.rates.items()}, match_key=s.match_key,
                dry_run=req.dry_run, store_unmapped=s.store_unmapped, sheet=k.sayfa or "",
                baslik_satir_sayisi=b["baslik_satir_sayisi"], ayikla_json=b["ayikla_json"], sablon_id=s.sablon_id,
                reddedilen=dict(s.reddedilen), gerekce=s.gerekce, baslik_yok=b["baslik_yok"], yukleme=None,
                esleme_ek={"paket": isaret}, denetim_ek={"paket": kimlik, "paket_sira": f"{i}/{toplam}"},
                haric=haric.get(k.id))
        except HTTPException as e:
            hata = {"kaynak": k.id, "http": e.status_code, "mesaj": e.detail}
        except Exception as e:                  # beklenmeyen hata: kaynak durur, yanıtta açıkça söylenir
            hata = {"kaynak": k.id, "http": 500, "mesaj": f"{type(e).__name__}: {e}"[:500]}
        else:
            if isinstance(r, dict) and r.get("ok") is False:
                hata = {"kaynak": k.id, "http": 200, "mesaj": "İçe aktarma başarısız döndü", "sonuc": _sonuc_ozeti(r)}
            else:
                oz = _sonuc_ozeti(r if isinstance(r, dict) else {})
                # 18G: 0 kayıt yazan kaynak sessizce "tamam" sayılmaz (bozuk/boş içerik, yanlış eşleme)
                yazilan = int(oz.get("inserted") or 0) + int(oz.get("updated") or 0)
                uyari = None
                # Tur 21C: satırların TAMAMI mükerrer seçimiyle bilerek atlandıysa 0 kayıt beklenendir — uyarı yok
                # (yanlış alarm). Atlama satırların bir kısmını açıklıyorsa gerçek 0-kayıt sorunu uyarıyı korur.
                atl = int(satir["mukerrer_atlandi"] or 0)
                # Tur 47 G: veritabanındakiyle birebir aynı (değişmeden yeniden yazılan) teklif satırı da "kayda döndü"
                # sayılır — tüm teklifler değişmemişse 0 kayıt beklenendir, uyarı yok. Atlanan sayısı bunu içerir; ayrı söylenir.
                aynen = int(oz.get("quotes_unchanged") or 0)
                bilerek = ((atl > 0 or aynen > 0) and int(oz.get("total_rows") or 0) <= atl + aynen
                           and not oz.get("hata_sayisi"))
                if yazilan == 0 and not bilerek:
                    fiil = "yazılacak" if req.dry_run else "yazıldı"
                    uyari = (f"uyarı: 0 kayıt {fiil} — {oz.get('total_rows') or 0} satırın hiçbiri kayda dönmedi "
                             f"({oz.get('skipped') or 0} atlandı"
                             + (f" — {aynen} teklif değişmeden aynı kaldı" if aynen else "")
                             + f", {oz.get('hata_sayisi') or 0} hata); eşlemeyi ve dosyayı kontrol edin")
                sonuclar.append({**satir, "durum": "uygulandi", "uyari": uyari, **oz})
                if not req.dry_run:
                    k.uygulanan = int(oz.get("import_run_id") or 0)
                continue
        sonuclar.append({**satir, "durum": "hata", "hata": hata})
    uygulanan = [x for x in sonuclar if x["durum"] == "uygulandi"]
    if hata is None:
        il.update(durum="bitti", islenen=toplam, yazilan=len(uygulanan), sira=None, kaynak=None, dosya=None,
                  _bit=time.monotonic())
    else:                                           # DENETIM-35C: paket durdu — "N/N bitti" DENMEZ; nerede ve kaç yazıldı
        hs = next(x for x in sonuclar if x["durum"] == "hata")
        il.update(durum="durdu", islenen=hs["sira"], yazilan=len(uygulanan), hata_sira=hs["sira"],
                  hata_kaynak=hs["kaynak"], hata_dosya=hs["dosya"], sira=None, kaynak=None, dosya=None,
                  _bit=time.monotonic())
    if not req.dry_run and uygulanan:
        imp.analiz_isit_baslat()                    # 17I: paket bitince bir kez
    uyarili = [x for x in uygulanan if x.get("uyari")]
    durum = ("tamam_uyarili" if uyarili else "tamam") if hata is None else ("yarim" if uygulanan else "hicbiri")
    fiil = "yazacak" if req.dry_run else "yazdı"
    metin = {"tamam": f"{len(uygulanan)} kaynak uygulandı",
             "tamam_uyarili": (f"{len(uygulanan)} kaynak uygulandı ama {len(uyarili)} kaynak 0 kayıt {fiil}: "
                               f"{', '.join(x['kaynak'] for x in uyarili)} — eşlemeyi ve dosyayı kontrol edin"),
             "yarim": (f"Paket YARIM kaldı: {len(uygulanan)}/{toplam} kaynak uygulandı, {hata and hata['kaynak']} "
                       "hata verdi, sonrakiler yapılmadı — uygulananlar tek tek geri alınabilir"),
             "hicbiri": f"İlk kaynak ({hata and hata['kaynak']}) hata verdi — hiçbir kaynak uygulanmadı"}[durum]
    return {"ok": hata is None, "durum": durum, "metin": metin, "paket_kimligi": kimlik, "dry_run": req.dry_run,
            "sira": [x["kaynak"] for x in sonuclar], "sira_kurali": SIRA_KURALI, "kaynaklar": sonuclar, "hata": hata,
            "uyarilar": [{"kaynak": x["kaynak"], "metin": x["uyari"]} for x in uyarili],
            "geri_alinabilir": [] if req.dry_run else [{"kaynak": x["kaynak"], "import_run_id": x["import_run_id"],
                                                        "veri_turu": x["veri_turu"]}
                                                       for x in uygulanan if x.get("import_run_id")],
            "turler": [{"veri_turu": vt, "kaynak": sum(1 for x in sonuclar if x["veri_turu"] == vt),
                        "uygulandi": sum(1 for x in uygulanan if x["veri_turu"] == vt),
                        "mukerrer_atlandi": sum(int(x.get("mukerrer_atlandi") or 0) for x in uygulanan
                                                if x["veri_turu"] == vt)}
                       for vt in dict.fromkeys(x["veri_turu"] for x in sonuclar)]}


def _mukerrer_plani(secim: List[tuple], izinli) -> tuple:
    """Tur 21A: tür başına mükerrer taraması (uygulama sırasıyla). Dönen: ({kaynak: ham satır aralıkları}, {kaynak:
    sayılar}). Yalnız en az bir kaynağı atla/guncelle olan tür taranır; seçimi None/hepsi olan kaynak hiçbir satırı
    atlamaz ama yazdıkları sonraki kaynaklar için "görüldü" sayılır."""
    haric: Dict[str, List[List[int]]] = {}
    sayilar: Dict[str, Dict[str, int]] = {}
    turler: Dict[str, List[tuple]] = {}
    for k, s, y in secim:
        turler.setdefault(s.veri_turu, []).append((k, s, y))
    for vt, liste in turler.items():
        if not any(s.mukerrer_secim in ("atla", "guncelle") for _k, s, _y in liste):
            continue
        db_onb: Dict[str, Optional[set]] = {}

        def db_getir(mk, ek, vt=vt, db_onb=db_onb):
            if (mk, ek) not in db_onb:
                try:
                    db_onb[(mk, ek)] = _db_kimlikleri(vt, mk, izinli, ek)
                except Exception:
                    db_onb[(mk, ek)] = None
            return db_onb[(mk, ek)]

        def parcalar(liste=liste):
            for k, s, y in liste:
                o = _okuma_kaynagi(k, s, y)
                if o is None:
                    continue                         # okunamayan kaynağın hatasını uygulama söyler
                kaynak, prm, _b = o
                try:
                    ok = kaynak.oku(prm)
                except Exception:
                    continue
                yield (k, list(ok[1]), ok.ilk_veri_satiri - 1, s.mukerrer_secim, s.mode, s.mapping, s.match_key)
        oz, h = _mukerrer_tara(vt, parcalar(), {}, None, db_getir=db_getir)
        haric.update(h)
        sayilar.update({kid: v for kid, v in oz["kaynak"].items() if kid is not None})
    return haric, sayilar


@router.post("/paket/{paket}/uygula")
def paket_uygula(paket: str, req: PaketUygula, request: Request, user=Depends(iceri_aktar_yetkisi),
                 _iz=Depends(imp._uygulama_izi)):
    """Onaylanan kaynakları sipariş → talep → teklif → cari sırasıyla (tür içinde önce tümünü yaz, sonra ekle/güncelle;
    eşitlikte istek sırası — yanıtta `sira` + `sira_kurali`) uygular. Her kaynak
    /apply ile AYNI gövdeden geçer ve AYRI yükleme kaydıdır (kendi yedeği, denetim kaydı; esleme.paket işaretli).
    Ön denetim (hiçbir şey yazılmadan 400): kaynak yok / iki kez / okunamadı · geçersiz tür · replace onaysız ·
    eşlemede aralık dışı sütun · aynı tür + ortak firmaya birden çok replace (kuru çalıştırma dahil; `cakismalar`) ·
    kapı uyarılı kaynak gerekçesiz. Uygulama sırasında bir kaynak hata verirse sonrakiler YAPILMAZ; yanıt 200 döner
    ve `ok` false, `durum` yarim|hicbiri, `hata` {kaynak, http, mesaj}, uygulananlar `geri_alinabilir`de
    (Ayarlar → yüklemeyi geri al, run_id ile tek tek). Tamamı: `durum` tamam; uygulanan kaynaklardan biri 0 kayıt
    yazdıysa (eklenen + güncellenen = 0) `durum` tamam_uyarili (`ok` true), o kaynakta `uyari` metni, üstte
    `uyarilar` [{kaynak, metin}].
    Tur 21A: `turler[{veri_turu, mapping, kaynaklar?, cikar[], mode, gerekce, …, mukerrer_secim atla|guncelle|hepsi}]`
    — tür kararı türün sütunları uyan TÜM kaynaklarına yayılır (sütunları farklı kaynak katılmaz; açıkça istenirse 400);
    `kaynaklar[]` ile ayrıca gelen kaynak (ayrı eşleme) tür kararından düşer. Mükerrer planı yazma başlamadan, uygulama
    sırasıyla ve paketin başındaki veritabanına karşı çıkarılır (Tur 21D: aynı türde önce çalışan 'tümünü yaz'
    kaynağının sildiği firma kapsamındaki kayıtlar "veritabanında" sayılmaz — silinip atlanarak kaybolmaz); kaynak sonucunda `mukerrer_secim`, `mukerrer_atlandi`
    (seçimsiz eski çağrıda null), `mukerrer{dosyalar_arasi, veritabaninda, dosya_ici}`; üstte `turler[]` özeti."""
    return _uygula(paket, req, request, user)


@router.get("/paket-kayit/{kimlik}")
def paket_kayit(kimlik: str, _=Depends(iceri_aktar_yetkisi)):
    """Bir paket uygulamasının yükleme kayıtları (sırasıyla) — sonuç ekranı yenilenince ve tek tek geri almada."""
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT id, ts, kaynak_ad, data_type, mode, dry_run, satir, eklenen, guncellenen, atlanan, hata, yedek_ad, "
            "kullanici, json_extract(esleme, '$.paket.sira') AS sira, json_extract(esleme, '$.paket.kaynak') AS kaynak, "
            "json_extract(esleme, '$.paket.sayfa') AS sayfa FROM import_runs "
            "WHERE json_valid(esleme) AND json_extract(esleme, '$.paket.kimlik') = ? ORDER BY id", (kimlik,)).fetchall()
    finally:
        conn.close()
    if not rows:
        raise HTTPException(404, "Bu paket kimliğiyle yükleme kaydı yok")
    return {"paket_kimligi": kimlik, "kayitlar": [dict(r) for r in rows]}


# ─── Tur 21A: türdeki tüm kaynakları tek çağrıda geri al ─────────────────────────────────────────────────────────────

class TurGeriAl(BaseModel):
    veri_turu: str
    uygula: bool = False                       # false: deneme sayımı (hiçbir şey değişmez) + onay metni
    onay: str = ""
    beklenen: List[Dict[str, Any]] = Field(default_factory=list)      # sayımın döndürdüğü [{run_id, toplam, geri_donen}]

    @field_validator("veri_turu")
    @classmethod
    def _eski_tur(cls, v: str) -> str:
        return veri_turu(v)


def _tur_sayimi(kimlik: str, vt: str, user) -> List[Dict[str, Any]]:
    from app.routers import settings_ as ayarlar
    conn = get_db()
    try:
        rows = conn.execute(
            "SELECT id, kaynak_ad, json_extract(esleme, '$.paket.kaynak') AS kaynak, "
            "json_extract(esleme, '$.paket.sayfa') AS sayfa FROM import_runs "
            "WHERE json_valid(esleme) AND json_extract(esleme, '$.paket.kimlik') = ? AND data_type = ? "
            "AND COALESCE(dry_run, 0) = 0 ORDER BY id DESC", (kimlik, vt)).fetchall()
    finally:
        conn.close()
    out = []
    for r in rows:
        x = {"run_id": r["id"], "dosya": r["kaynak_ad"], "kaynak": r["kaynak"], "sayfa": r["sayfa"],
             "toplam": None, "geri_donen": None, "hata": None}
        try:
            ayarlar.son_yukleme_kapisi(r["id"])          # Tur 53 R5: yalnız son yükleme — biri değilse hiçbiri
            s = ayarlar.vy.calistir({"islem": "geri_al", "run_id": r["id"]}, uygula=False, kullanici=user)
            x.update(toplam=s["toplam"], geri_donen=s["toplam_geri_donen"])
        except ayarlar.vy.VeriYonetimiHatasi as e:
            x["hata"] = {"http": e.durum, "mesaj": e.mesaj}
        except HTTPException as e:
            x["hata"] = {"http": e.status_code, "mesaj": e.detail}
        out.append(x)
    return out


@router.post("/paket-kayit/{kimlik}/geri-al")
def paket_tur_geri_al(kimlik: str, req: TurGeriAl, request: Request, user=Depends(iceri_aktar_yetkisi)):
    """Bir paket uygulamasında bir TÜRÜN tüm kaynaklarını tek çağrıda geri alır — her kaynak AYRI yükleme kaydı olarak,
    mevcut "yüklemeyi geri al" yoluyla (Ayarlar › Veri yönetimi: kendi yedeği + denetim kaydı + bayat sayım denetimi),
    en yeniden en eskiye. `uygula` false: deneme sayımı + `onay_metni` ("#12 #11 …") + `beklenen`. `uygula` true: onay
    metni ve beklenen sayım eşleşmezse HİÇBİR ŞEY geri alınmaz (400/409); bir kayıt hata verirse sonrakiler yapılmaz,
    yanıt hangisinde kaldığını söyler (`ok` false, `kayitlar[].durum` geri_alindi | hata | yapilmadi)."""
    from app.routers import settings_ as ayarlar
    sayim = _tur_sayimi(kimlik, req.veri_turu, user)
    if not sayim:
        raise HTTPException(404, "Bu paket kimliğiyle bu türde yükleme kaydı yok")
    onay_metni = " ".join(f"#{x['run_id']}" for x in sayim)
    beklenen = [{"run_id": x["run_id"], "toplam": x["toplam"], "geri_donen": x["geri_donen"]} for x in sayim]
    yanit = {"paket_kimligi": kimlik, "veri_turu": req.veri_turu, "onay_metni": onay_metni, "beklenen": beklenen}
    if not req.uygula:
        return {**yanit, "uygulandi": False, "kayitlar": sayim}
    if " ".join(str(req.onay or "").split()) != onay_metni:
        raise HTTPException(400, "Onay metni eşleşmedi — hiçbir şey geri alınmadı")
    try:
        istemci = sorted((int(b["run_id"]), b.get("toplam"), b.get("geri_donen")) for b in req.beklenen)
    except (KeyError, TypeError, ValueError):
        raise HTTPException(400, "beklenen: [{run_id, toplam, geri_donen}] — önce deneme sayımını alın")
    if istemci != sorted((b["run_id"], b["toplam"], b["geri_donen"]) for b in beklenen):
        raise HTTPException(409, "Sayım değişti: deneme sayımından sonra veri ya da kayıt listesi değişmiş — sayımı "
                                 "yenileyin; hiçbir şey geri alınmadı")
    hatali = [x for x in sayim if x["hata"]]
    if hatali:
        raise HTTPException(409, {"mesaj": "Geri alınamayan kayıt var — hiçbiri geri alınmadı",
                                  "kayitlar": hatali})
    sonuc, hata = [], None
    for x in sayim:
        if hata is not None:
            sonuc.append({**x, "durum": "yapilmadi"})
            continue
        try:
            # önceki (daha yeni) kaydın geri alınması bu kaydın sayımını değiştirebilir: kullanıcı türün TAMAMINI
            # onayladı; bayat sayım denetimi her kayıt için o anki sayımla yapılır (kendi yedeği + denetim kaydı)
            s = ayarlar.vy.calistir({"islem": "geri_al", "run_id": x["run_id"]}, uygula=False, kullanici=user)
            out = ayarlar.veri_uygula({"islem": "geri_al", "run_id": x["run_id"], "onay": f"#{x['run_id']}",
                                       "beklenen_toplam": s["toplam"],
                                       "beklenen_geri_donen": s["toplam_geri_donen"]}, request, user)
        except ayarlar.vy.VeriYonetimiHatasi as e:
            hata = {"run_id": x["run_id"], "http": e.durum, "mesaj": e.mesaj}
        except HTTPException as e:
            hata = {"run_id": x["run_id"], "http": e.status_code, "mesaj": e.detail}
        else:
            sonuc.append({**x, "durum": "geri_alindi", "yedek": (out.get("yedek") or {}).get("name"),
                          "toplam": out.get("toplam")})
            continue
        sonuc.append({**x, "durum": "hata", "hata": hata})
    return {**yanit, "uygulandi": True, "ok": hata is None, "kayitlar": sonuc, "hata": hata}
