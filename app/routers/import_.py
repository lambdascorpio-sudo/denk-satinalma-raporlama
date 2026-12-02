"""
Import endpoint'leri (tüm uçlar yalnız admin):
  POST /api/import/preview              — Excel/CSV'nin başlıklarını ve ilk 5 satırını döner (çok sayfalı: sheets)
  POST /api/import/apply                — mapping ile veriyi veritabanına yazar
  DELETE /api/import/yukleme/{belirtec} — önizleme belirtecini (yükleme önbelleği) serbest bırakır (T18F; yalnız sahibi)
  POST /api/import/paste/preview        — panodan yapıştırılan metin: başlık + ilk satırlar + eşleme + tür önerisi
  POST /api/import/paste/apply          — tam kayıt yapıştırması: dosya ile AYNI hat (dry_run, kalite, yedek, kategori)
  POST /api/import/enrich/preview       — zenginleştirme: eşleşen / eşleşmeyen / çakışma + kapsam önce/sonra (YAZMAZ)
  POST /api/import/enrich/apply         — zenginleştirme uygula (yedek + kategori + yükleme kaydı)
  GET  /api/import/runs                 — yükleme kaydı (sayfalı)
  GET  /api/import/runs/{id}            — tek kayıt: esleme + saklı dosya var mı + yeniden eşlenebilir mi (T11D)
  POST /api/import/runs/{id}/yeniden-esle — saklı dosyayı yeni eşlemeyle aynı hattan geçirir (dry_run varsayılan)
  GET  /api/import/template/{data_type} — boş şablon Excel indir

Yükleme kaydı: önizleme HARİÇ her uygulama import_runs'a düşer — kuru çalıştırma dahil (dry_run=1).
Kuru çalıştırmada veri tabloları yazılmaz; yalnız bu kayıt yazılır.
Denetim: app/auth.py'de yönetim denetimi yardımcısı YOK; import_runs.kullanici alanı kimin yaptığını tutar.
"""
import datetime
import functools
import hashlib
import io
import json
import logging
import math
import os
import re
import secrets
import sqlite3
import statistics
import tempfile
import threading
import time
from collections import Counter, OrderedDict
from types import SimpleNamespace
from typing import Any, Dict, List, Literal, Optional, Union
from urllib.parse import quote

import openpyxl
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill, Alignment
from fastapi import APIRouter, BackgroundTasks, Depends, UploadFile, File, Form, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.routing import APIRoute
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, field_validator
from app.auth import izinli_firmalar, iceri_aktar_yetkisi, yonetim_denetimi
from app.database import get_db
from app.services import backup as backup_svc
from app.services import categories as cat_svc
from app.services import yeniden_esleme as ye_svc
from app.services import zenginlestirme as zen_svc
from app.services.tanima import YOK, tani_hepsi
from app.services.tanima import dosya as dosya_svc
from app.services.tanima import ogrenme as ogrenme_svc
from app.services.tanima import kapi as kapi_svc
from app.services.tanima import kesisim as kesisim_svc
from app.services.importer import (
    preview_with_samples,
    _OnbellekliKaynak,
    apply_mapping,
    DATA_TYPES,
    veri_turu,
    guncel_esleme,
    suggest_mapping_detay,
    yukleme_kaydi_sonuctan,
    yukleme_kaydi_yaz,
    yukleme_kayitlari,
    DATE_FIELDS,
    MIN_REAL_DATE,
    _DATE_FORMATS,
    _date as _imp_tarih,
    _float as _imp_sayi,
    _norm_words,
)
from app.services.tanima import kisit as kisit_svc
from app.services.tanima.profil import _sozluk_sinifi
from app.services.sources import ExcelKaynak, KaynakHatasi, PanoKaynak
from app.services.sources.base import Kaynak, Okuma
from app.services.sources.excel import ZIP_BOMBA_METNI, ZIP_UYE_HATALARI, HizliOkumaYok, dusus_kaydet, hizli_oku, zip_bombasi_mi

_log = logging.getLogger(__name__)

# Yapıştır/zenginleştir gövde tavanı: metin JSON içinde gelir; ayrıştırmadan ÖNCE kesilir (bellek şişmesin)
MAX_GOVDE = 20 * 1024 * 1024
# Tur 94-G B1: dosya yükleme tavanları (tek yer; paket de buradan okur). İstek gövdesi okunmadan önce Content-Length,
# başlık yoksa / yalansa akış sayılarak denetlenir; aşan istek 413.
MAX_DOSYA = 100 * 1024 * 1024                       # tek dosya
MAX_PAKET = 256 * 1024 * 1024                       # paket: bir istekteki ve paketteki dosyaların toplamı
FORM_PAYI = 1024 * 1024                             # çok parçalı formun dosya dışı payı (sınırlar, alan adları)
DOSYA_BUYUK_METNI = "Dosya çok büyük (100 MB üstü) — dosyayı bölerek yükleyin"
PAKET_BUYUK_METNI = "Paketteki dosyaların toplamı çok büyük (256 MB üstü) — daha az dosya seçin"
IZINLI_UZANTILAR = (".xlsx", ".xls", ".csv")
UZANTI_METNI = "Sadece .xlsx, .xls veya .csv dosyaları destekleniyor"


def _govde_siniri(request: Request, tavan: int, metin: str) -> None:
    """Content-Length > tavan ise gövde OKUNMADAN 413. Gövde ayrıca akarken sayılır (başlıksız/yalan başlık): tavan
    aşılınca okuma kesilir, 413. Form ayrıştırma (dosya) bu sayaçlı akıştan okur."""
    cl = request.headers.get("content-length")
    if cl is not None:
        try:
            n = int(cl)
        except ValueError:
            raise HTTPException(400, "Geçersiz Content-Length")
        if n > tavan:
            raise HTTPException(413, metin)
    ic, alinan = request._receive, 0

    async def sayan():
        nonlocal alinan
        m = await ic()
        if m.get("type") == "http.request":
            alinan += len(m.get("body") or b"")
            if alinan > tavan:
                raise HTTPException(413, metin)
        return m
    request._receive = sayan                         # Starlette Request.stream() buradan okur


def boyut_sinirli_route(tavan, metin):
    """Yükleme yönlendiricisinin rota sınıfı: yazan isteklerde (POST/PUT/PATCH) gövde tavanı. `tavan`/`metin` çağrılabilir
    (istek anında okunur). Yetki kontrolü bundan sonra (normal bağımlılık zinciriyle) yapılır."""
    class _Route(APIRoute):
        def get_route_handler(self):
            asil = super().get_route_handler()

            async def isleyici(request: Request):
                if request.method in ("POST", "PUT", "PATCH"):
                    _govde_siniri(request, tavan(), metin())
                return await asil(request)
            return isleyici
    return _Route


router = APIRouter(route_class=boyut_sinirli_route(lambda: MAX_DOSYA + FORM_PAYI, lambda: DOSYA_BUYUK_METNI))


async def dosya_oku(file: UploadFile) -> bytes:
    """Yüklenen tek dosyanın baytları; dosya MAX_DOSYA'yı aşarsa 413 (boyut biliniyorsa okumadan)."""
    if file.size is not None and file.size > MAX_DOSYA:
        raise HTTPException(413, DOSYA_BUYUK_METNI)
    content = await file.read()
    if len(content) > MAX_DOSYA:
        raise HTTPException(413, DOSYA_BUYUK_METNI)
    return content


def zip_red_nedeni(suffix: str, content: bytes) -> Optional[str]:
    """Tur 94-G B2: Excel kabı (zip) açılmadan önce beyan edilen açılmış boyut / sıkıştırma oranı denetimi."""
    if suffix in (".xlsx", ".xls") and zip_bombasi_mi(content):
        return ZIP_BOMBA_METNI
    return None


class _BoyutSinirliRoute(APIRoute):
    """Content-Length > MAX_GOVDE ise gövde OKUNMADAN 413. Başlık yoksa (chunked) akış sayılarak okunur,
    tavan aşılınca kesilir. Yetki kontrolü bundan sonra (normal bağımlılık zinciriyle) yapılır."""

    def get_route_handler(self):
        asil = super().get_route_handler()

        async def isleyici(request: Request):
            cl = request.headers.get("content-length")
            if cl is not None:
                try:
                    n = int(cl)
                except ValueError:
                    raise HTTPException(400, "Geçersiz Content-Length")
                if n > MAX_GOVDE:
                    raise HTTPException(413, "Yapıştırılan metin çok büyük (20 MB üstü) — dosya olarak yükleyin")
            else:
                parcalar, toplam = [], 0
                async for parca in request.stream():
                    toplam += len(parca)
                    if toplam > MAX_GOVDE:
                        raise HTTPException(413, "Yapıştırılan metin çok büyük (20 MB üstü) — dosya olarak yükleyin")
                    parcalar.append(parca)
                request._body = b"".join(parcalar)          # Starlette Request.body() önbelleği
            return await asil(request)

        return isleyici


pano_router = APIRouter(route_class=_BoyutSinirliRoute)

from app import config as _yapilandirma
from app import database as _veritabani

# Geçici yükleme dosyaları (istek bitince silinir). Veri klasörü ayarlıysa (DENK_VERI / denk.ini) onun altında;
# ayarsız eski kurulumda program klasöründeki uploads/ (geriye uyum, Tur 94-B).
UPLOAD_DIR = (os.path.join(_yapilandirma.ROOT, 'uploads') if _veritabani.VERI_KAYNAGI == 'varsayilan'
              else os.path.join(_veritabani.VERI_KLASORU, 'uploads'))
os.makedirs(UPLOAD_DIR, exist_ok=True)

# Sayısal alanlar: panoda "1.234" (binlik mi ondalık mı belirsiz) bu alanlara eşlenmişse karar istenir
NUMERIC_FIELDS = ye_svc.NUMERIC_FIELDS          # tek tanım (yeniden eşleme de aynı kararı verir)


def _kullanici(user) -> Optional[str]:
    return (user or {}).get("username")


class _GeciciDosya:
    """Yüklenen dosyayı uploads/ altına yazar, kaynak nesnesi verir, çıkışta siler."""

    def __init__(self, file: UploadFile, content: bytes):
        self.file, self.content = file, content

    def __enter__(self) -> ExcelKaynak:
        suffix = os.path.splitext(self.file.filename or "")[1].lower()
        if suffix not in IZINLI_UZANTILAR:              # 94-G B3: geçici ad yalnız izinli uzantı alır (`a.xlsx:x` akış adı)
            raise HTTPException(400, UZANTI_METNI)
        os.makedirs(UPLOAD_DIR, exist_ok=True)       # veri klasörü çalışırken silinse de yükleme düşmez
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=suffix, dir=UPLOAD_DIR)
        tmp.write(self.content)
        tmp.flush()
        tmp.close()
        self.path = tmp.name
        return ExcelKaynak(tmp.name, suffix, ad=self.file.filename)

    def __exit__(self, *exc):
        try:
            os.unlink(self.path)
        except Exception:
            pass


BASLIK_BELIRSIZ_METNI = ("ilk satırın başlık mı veri mi olduğu belirtilmeli: baslik_yok=true (1. satır kayıt) ya da "
                         "baslik_yok=false / header_row=<satır> (başlıklı) gönderin")


def _baslik_karari(kaynak, sayfa) -> Optional[bool]:
    """16H: dosya ucunda başlık bilgisi (baslik_yok / header_row) hiç gelmediyse sunucu K1 tespitini uygular —
    True: başlıklı (bugünkü kesim) · False: başlıksız okunur (1. satır KAYIT) · belirsiz: 422 (pano ucu ile aynı;
    sessiz ilk satır kaybı yok). Boş dosyada karar aranmaz (başlıklı; okuma kendi hatasını verir)."""
    try:
        ham = kaynak._ham({"sayfa": sayfa or None})
    except KaynakHatasi:
        return True                          # aynı hatayı asıl okuma verir
    if not ham:
        return True
    tespit = dosya_svc.baslik_tespiti(ham)
    karar = tespit["baslik_var"]
    if karar is None and tespit["satir"] is None:
        return True                          # iki dolu hücreli satır yok (tek sütun/tek hücre): sorulacak satır yok
    if karar is None:
        raise HTTPException(422, BASLIK_BELIRSIZ_METNI)
    return karar


def _k1_karari(kaynak, sayfa) -> Dict[str, Any]:
    """17E 4d: önizlemenin (otomatik_baslik) verdiği başlık kararının AYNISI — {baslik_yok} ya da {baslik_satiri,
    baslik_satir_sayisi, ayikla}. Belirsizse 422 (`_baslik_karari`)."""
    if _baslik_karari(kaynak, sayfa) is False:
        return {"baslik_yok": True}
    try:
        ham = kaynak._ham({"sayfa": sayfa or None})
    except KaynakHatasi:
        return {}
    if not ham:
        return {}
    dz = dosya_svc.dosya_zekasi(ham)
    return {"baslik_satiri": dz["baslik_satiri"], "baslik_satir_sayisi": max(1, dz["baslik_satir_sayisi"]),
            "ayikla": [a["satir"] for a in dz["ayiklanan"] if a["tur"] != "bos"]}


def _onizleme_karari(yukleme: Optional[str], user, sheet: str) -> Optional[Dict[str, Any]]:
    """17E 4d: yükleme belirteci (önizlemenin `yukleme_belirteci`) verilmişse o dosyanın son önizleme başlık kararı."""
    if not yukleme:
        return None
    y = _ONBELLEK.al(yukleme, _sahip(user))
    if y is None:
        return None
    sayfa = (sheet or y.etkin or None) if y.suffix in (".xlsx", ".xls") else None
    with y.kilit:
        k = y.son_karar.get(sayfa)
    return dict(k) if k else None


def _sonuc_ek(result, dry_run, backup):
    if isinstance(result, dict):
        result["categories"] = None if dry_run else _recategorize()
        result["backup"] = (
            {"name": backup["name"], "size": backup["size"],
             "retention_deleted": backup["retention_deleted"]}
            if backup else None
        )
    return result


def _kayit_hata(kaynak, data_type, mode, dry_run, backup, user, mesaj):
    try:
        yukleme_kaydi_yaz(kaynak_tur=kaynak.tur, kaynak_ad=kaynak.ad, data_type=data_type, mode=mode,
                          dry_run=dry_run, hata=1, kalite={"istisna": str(mesaj)[:500]},
                          yedek_ad=(backup or {}).get("name"), kullanici=_kullanici(user))
    except Exception:
        pass


def _esleme(kaynak, *, data_type, mapping, header_row, skip_rows, mode, fallback_rates, match_key,
            store_unmapped, kaynak_parametreleri, ek=None) -> Dict:
    """import_runs.esleme: uygulamayı birebir yeniden üretmeye yeten parametreler (Tur 11 T11D)."""
    kp = dict(kaynak_parametreleri or {})
    e = {"surum": 1, "veri_turu": data_type, "mapping": mapping, "baslik_satiri": header_row, "atla": skip_rows,
         "sayfa": kp.get("sayfa"), "mod": mode, "match_key": match_key, "yedek_kurlar": fallback_rates or {},
         "store_unmapped": store_unmapped, "kaynak_tur": kaynak.tur, "kaynak_ad": kaynak.ad,
         "kaynak_parametreleri": kp}
    e.update(ek or {})
    return e


MODLAR = ("merge", "replace")                   # /apply belgesindeki küme: ekle/güncelle | tümünü yaz


def mod_denetle(mode: str) -> None:
    """18G ek: yükleme modu MODLAR dışındaysa 400 — motor yalnız bu iki değeri tanır; başka değer sessizce ikisinin
    karışımı gibi davranırdı (replace silmesi yok, merge korumaları da yok)."""
    if mode not in MODLAR:
        raise HTTPException(400, {"mesaj": f"Geçersiz yükleme modu '{mode}' — 'merge' (ekle/güncelle) ya da 'replace' "
                                           "(tümünü yaz) olmalı", "alan": "mode"})


TUMUNU_DEGISTIR_YONETICIDE = "Tümünü değiştir yalnız yöneticide"


def tumunu_degistir_yetkili(user) -> bool:
    """Tur 53-P7 (KAPI Ş2): 'tümünü yaz' (replace) bir veri türünü fiilen silip yeniden yazar ve geri alınamaz (yalnız
    yönetici yedeğe döner) — tehlikeli işlem YÖNETİCİDE kalır. İçeri aktar izni devredilen kullanıcı yalnız merge."""
    return user.get("role") == "admin" and user.get("onizleme_profil_id") is None


def tumunu_degistir_kapisi(mode: str, user) -> None:
    """replace (kuru çalıştırma dahil) yönetici dışında 403; merge serbest. Mod önce doğrulanır (taze göz B1: 'Replace'
    gibi yazım ne 403 ne 400 alıp merge korumalarını kapatıyordu) — MODLAR dışı değer her yolda 400."""
    mod_denetle(mode)
    if mode == "replace" and not tumunu_degistir_yetkili(user):
        raise HTTPException(403, TUMUNU_DEGISTIR_YONETICIDE)


def _replace_onay_denetle(mode: str, dry_run: bool, replace_onay: bool) -> None:
    """Tur 17A H3: 'tümünü yaz' (replace) gerçek uygulaması AÇIK onay ister — arayüz, Önce dene'deki silinecek sayı
    onaylanınca `replace_onay=true` gönderir. Onaysız 400; hiçbir şey (yedek/denetim/yazma) başlamaz. Kuru çalıştırma
    onay istemez (silinecek sayıyı o gösterir)."""
    if mode == "replace" and not dry_run and not replace_onay:
        raise HTTPException(400, {"mesaj": "Tümünü yaz (replace) silme yapar — önce 'Önce dene' ile silinecek sayıyı "
                                           "görün ve açık onay verin (replace_onay=true)", "alan": "replace_onay"})


def _esleme_sutunlari(mapping: Dict[str, Any]) -> List[tuple]:
    """Eşlemedeki (alan, sütun) çiftleri — sütun hat ile aynı çevrimle (importer._to_idx: bool/None/sayı değil → yok)."""
    out = []
    for alan, v in (mapping or {}).items():
        if v is None or isinstance(v, bool):
            continue
        try:
            out.append((alan, int(v)))
        except (TypeError, ValueError):
            continue
    return out


def esleme_denetle(mapping: Dict[str, Any], genislik: Optional[int] = None) -> None:
    """18G: sütun numarası aralık dışıysa 400 — hiçbir şey (yedek/denetim/yazma) başlamadan. Negatif sütun eskiden
    kapıda IndexError → 500 veriyordu. `genislik` (dosyanın en geniş satırı/başlığı) verilirse ondan büyük ya da eşit
    sütun da reddedilir: dosyada olmayan sütun eşlenen alanı SESSİZCE boş bırakırdı."""
    for alan, c in _esleme_sutunlari(mapping):
        if c < 0:
            raise HTTPException(400, {"mesaj": f"Eşleme geçersiz: '{alan}' alanının sütun numarası {c} — sütun "
                                               "numarası 0 ya da büyük olmalı", "alan": alan, "sutun": c})
        if genislik is not None and c >= genislik:
            raise HTTPException(400, {"mesaj": f"Eşleme geçersiz: '{alan}' alanı {c + 1}. sütuna eşlenmiş ama dosyada "
                                               f"{genislik} sütun var", "alan": alan, "sutun": c,
                                      "sutun_sayisi": genislik})


def _ayni_dosya_onceki(esleme: Optional[Dict], data_type: str) -> Optional[Dict[str, str]]:
    """Tur 80-A (madde 1): aynı içerik karması + aynı veri türü + aynı sayfa daha önce GERÇEKTEN uygulandıysa uyarı. Karma yeni kolon
    istemez: `import_runs.esleme` JSON'unda (`paket` ile aynı yol). İşlemi durdurmaz; sorgu düşerse yükleme de düşmez."""
    karma = (esleme or {}).get("dosya_karmasi")
    if not karma:
        return None
    from app.services import veri_yonetimi as vy
    conn = get_db()
    try:
        adaylar = conn.execute(
            "SELECT id, ts FROM import_runs WHERE dry_run = 0 AND data_type = ? AND eklenen IS NOT NULL AND json_valid(esleme) "
            "AND json_extract(esleme, '$.dosya_karmasi') = ? AND COALESCE(json_extract(esleme, '$.sayfa'), '') = ? "
            "ORDER BY id DESC", (veri_turu(data_type), karma, esleme.get("sayfa") or "")).fetchall()
        gecerlilik = vy.yukleme_gecerliligi(conn)        # geri alınan ya da sıfırlama/dönüş öncesi yükleme "yüklendi" denmez
        r = next((a for a in adaylar if vy.yukleme_canli_mi(a[0], a[1], gecerlilik)), None)
    except sqlite3.Error:
        _log.exception("Aynı dosya denetimi yapılamadı")
        return None
    finally:
        conn.close()
    if r is None:
        return None
    tarih = datetime.datetime.fromisoformat(r[1]).strftime("%d.%m.%Y %H:%M")
    return {"tarih": r[1], "mesaj": f"Bu dosya daha önce yüklendi: {tarih}"}


def _hat(kaynak, *, data_type, mapping, header_row, skip_rows, mode, fallback_rates, match_key,
         dry_run, store_unmapped, user, request, kaynak_parametreleri=None, saklanacak=None, esleme_ek=None,
         yeniden=None, ogrenme=None, denetim_ek=None, yedek=True):
    """ORTAK HAT (dosya, pano ve yeniden eşleme aynı): [yedek] → apply_mapping → kategori → yükleme kaydı
    → [kaynak dosya saklama]. Kuru çalıştırma yedek almaz, veri ve dosya yazmaz; yükleme kaydı her durumda yazılır.
    saklanacak: {'yol'|'metin', 'ad'} — gerçek uygulamada data/yuklemeler/ altına saklanır (yeniden eşleme için).
    yeniden: yeniden_esleme.Hazirlik — saklanan dosya yeni eşlemeyle bu hattan geçer.
    yedek=False: hat yedek ALMAZ — yalnız yedeği kendisi yöneten çağıran (Tur 94-C örnek veri: boş veritabanında yedek
    yok, kendi verisi varken tek yedek) kullanır; kilit, denetim ve yükleme kaydı aynen."""
    if yeniden is not None:
        esleme = yeniden.yeni_esleme
        run_kaydi = {"kaynak_tur": "yeniden_esleme", "kaynak_ad": yeniden.run.get("kaynak_ad"),
                     "data_type": data_type, "mode": mode, "kullanici": _kullanici(user), "esleme": esleme,
                     "onceki_run_id": yeniden.run["id"], "kaynak_dosya": yeniden.run.get("kaynak_dosya")}
    else:
        esleme = _esleme(kaynak, data_type=data_type, mapping=mapping, header_row=header_row, skip_rows=skip_rows,
                         mode=mode, fallback_rates=fallback_rates, match_key=match_key,
                         store_unmapped=store_unmapped, kaynak_parametreleri=kaynak_parametreleri, ek=esleme_ek)
        run_kaydi = {"kaynak_tur": kaynak.tur, "kaynak_ad": kaynak.ad, "data_type": data_type, "mode": mode,
                     "kullanici": _kullanici(user), "esleme": esleme}

    yan: Dict[str, Any] = {}
    ayni_dosya = _ayni_dosya_onceki(esleme, data_type) if yeniden is None else None     # kendi kaydı yazılmadan önce

    def calis(backup):
        try:
            result = apply_mapping(
                kaynak, data_type, mapping,
                header_row=header_row, skip_rows=skip_rows, mode=mode,
                fallback_rates=fallback_rates or None, match_key=match_key, dry_run=dry_run,
                store_unmapped=store_unmapped, kaynak_parametreleri=kaynak_parametreleri,
                run_kaydi=run_kaydi, yeniden_esleme=yeniden.baglam if yeniden is not None else None, yan=yan,
                serbest_tam_adlar=_kaynak_tam_adlari(kaynak, kaynak_parametreleri),
            )
        except KaynakHatasi as e:
            _kayit_hata(kaynak, data_type, mode, dry_run, backup, user, str(e))
            raise HTTPException(400, str(e))
        except ye_svc.DegisiklikYok as e:          # geçmişe satır eklenmez (hata kaydı da yazılmaz)
            raise HTTPException(409, {"mesaj": str(e), "degisiklik_yok": True})
        except Exception as e:
            _kayit_hata(kaynak, data_type, mode, dry_run, backup, user, str(e))
            raise
        result = _sonuc_ek(result, dry_run, backup)
        if isinstance(result, dict) and ayni_dosya:
            result["ayni_dosya"] = ayni_dosya
        if isinstance(result, dict) and "kontrol_toplami" in yan:       # K1: toplam satırı ayıklandıysa
            result["kontrol_toplami"] = yan["kontrol_toplami"]
            result["ayiklanan_satir"] = yan.get("ayiklanan_satir", 0)
        if (isinstance(result, dict) and ogrenme is not None and not dry_run and yeniden is None
                and result.get("ok") is not False):
            _ogren(result, ogrenme, data_type=data_type, mapping=mapping, basliklar=yan.get("basliklar") or [],
                   user=user)
        kayit_sonuc = result
        if yeniden is not None and not dry_run and yeniden.baglam.temizlenmedi_kalici:
            # T11G Y1: temizlenmeyen değerler (kayıt + değer) yeni yükleme kaydına kalıcı — yanıtta yalnız sayılar
            kayit_sonuc = dict(result, quality=dict(result.get("quality") or {},
                                                    temizlenmedi=yeniden.baglam.temizlenmedi_kalici))
        try:
            result["import_run_id"] = yukleme_kaydi_sonuctan(
                kayit_sonuc, kaynak=kaynak, data_type=data_type, mode=mode, dry_run=dry_run, backup=backup,
                kullanici=_kullanici(user), run_kaydi=run_kaydi)
        except Exception as e:     # kayıt düşerse veri geri alınmaz — yanıtta açıkça söylenir
            result["import_run_id"] = result.get("import_run_id")
            result["import_run_error"] = f"Yükleme kaydı yazılamadı (içe aktarma yazıldı): {e}"
        if not dry_run and saklanacak and result.get("import_run_id"):
            try:
                kd = ye_svc.kaydet(result["import_run_id"], **saklanacak)
                result["kaynak_dosya"] = kd["kaynak_dosya"]
                if kd["budama"].get("hata"):
                    result["kaynak_dosya_budama_hatasi"] = kd["budama"]["hata"]
            except Exception as e:   # saklama düşerse veri geri alınmaz; yalnız yeniden eşleme yapılamaz
                result["kaynak_dosya"] = None
                result["kaynak_dosya_hatasi"] = f"Kaynak dosya saklanamadı (içe aktarma yazıldı): {e}"
        return result

    if dry_run:
        return calis(None)
    # Gerçek yazma: ÖNCE tutarlı yedek. Yedek yoksa içe aktarma YOK.
    # Denetim kaydı yalnız GERÇEK içe aktarmada (kuru çalıştırma denetime girmez, yalnız import_runs'a).
    # Fail-closed: denetim kaydı yazılamazsa (503) yedek de içe aktarma da yapılmaz.
    eylem = "yeniden_esle" if yeniden is not None else "yapistir" if kaynak.tur == "pano" else "ice_aktarma"
    detay = {"veri_turu": data_type, "mod": mode, "kaynak_tur": kaynak.tur}
    if kaynak.tur != "pano":
        detay["dosya"] = kaynak.ad
    if yeniden is not None:
        detay["onceki_run_id"] = yeniden.run["id"]
    detay.update(denetim_ek or {})                 # K9: kapı uyarısı + gerekçe (Tur 14G)
    with yonetim_denetimi(request, eylem, user=user, target=data_type, detail=detay) as kayit:
        try:
            with backup_svc.import_guard():
                info = None
                if yedek:
                    try:
                        info = backup_svc.create_backup(f"ice-aktarma-{data_type}")
                    except backup_svc.BackupError as e:
                        _kayit_hata(kaynak, data_type, mode, dry_run, None, user, f"yedek alınamadı: {e}")
                        raise HTTPException(500, f"İçe aktarma YAPILMADI — önce alınması gereken yedek alınamadı: {e}")
                    kayit.detail["yedek"] = info.get("name")
                result = calis(info)
        except backup_svc.BusyError as e:
            raise HTTPException(409, str(e))
        if isinstance(result, dict):
            kayit.detail |= {k: result.get(k) for k in ("inserted", "updated", "skipped", "total_rows", "partial")}
            kayit.detail["hata_sayisi"] = len(result.get("errors") or [])
            kayit.detail["import_run_id"] = result.get("import_run_id")
            ye = result.get("yeniden_esleme")
            if ye:
                kayit.detail |= {k: ye.get(k) for k in ("dokunulmayan_satir", "bulunamayan_satir")}
                # T12C: temizlenmeyen (yerinde kalan, elle düzeltilecek) değerler denetim kaydında da görünür —
                # kayıt sayısı + alan başına (düzey · alan · kaynak sütun · kayıt). Değerlerin kendisi yazılmaz
                # (yükleme kaydında `kalite.temizlenmedi`).
                tm = ye.get("temizlenmedi") or []
                kayit.detail["temizlenmedi"] = sum(int(t.get("kayit") or 0) for t in tm)
                kayit.detail["temizlenmedi_alanlar"] = [
                    {k: t.get(k) for k in ("tablo", "duzey", "alan", "kaynak_sutun", "kayit")} for t in tm]
                kayit.detail["tedarikci_catisma"] = ye.get("tedarikci_catisma")
            kayit.ok = result.get("ok") is not False
    return result


def _ogren(result: Dict, ogrenme: Dict, *, data_type, mapping, basliklar, user) -> None:
    """K8 + K2 (gerçek uygulama sonrası, ayrı küçük işlem): eşlenen başlıklar olumlu, reddedilen öneriler olumsuz;
    sablon_id verilmişse profil imzası bu dosyanın başlıklarıyla güncellenir. Hata veriyi geri ALMAZ, yanıtta söylenir."""
    conn = get_db()
    try:
        red = ogrenme.get("reddedilen") or {}
        # Tur 16D: başlıksız dosyada öğrenme anahtarı başlık adı değil düzen (profil) + sütun konumu; imza konumlu
        basliklar = ogrenme.get("basliklar") or basliklar
        say = ogrenme_svc.kaydet(conn, basliklar=basliklar, veri_turu=data_type, mapping=mapping,
                                 reddedilen=red if isinstance(red, dict) else {}, kim=_kullanici(user))
        result["ogrenilen"] = say
        sid = ogrenme.get("sablon_id")
        if sid is not None:
            n = conn.execute("UPDATE import_templates SET imza=? WHERE id=? AND data_type=?",
                             (json.dumps(ogrenme.get("imza") or dosya_svc.imza(basliklar), ensure_ascii=False),
                              sid, data_type)).rowcount
            result["profil_imzasi"] = {"sablon_id": sid, "guncellendi": bool(n)}
        conn.commit()
    except Exception as e:
        conn.rollback()
        result["ogrenme_hatasi"] = f"Öğrenilen başlıklar yazılamadı (içe aktarma yazıldı): {e}"[:300]
    finally:
        conn.close()


def _json_param(raw: str, ad: str) -> Dict:
    try:
        return json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        raise HTTPException(400, f"{ad} geçerli JSON değil")


def _rates(raw) -> Dict[str, float]:
    try:
        d = json.loads(raw) if isinstance(raw, str) and raw else (raw or {})
        return {k.upper(): float(v) for k, v in d.items()}
    except (json.JSONDecodeError, ValueError, AttributeError):
        return {}


def _ogrenilen() -> Dict[str, Any]:
    conn = get_db()
    try:
        return ogrenme_svc.yukle(conn)
    finally:
        conn.close()


def _profil(headers, dosya_imzasi=None) -> Dict[str, Any]:
    """K2: dosya başlıkları × kayıtlı eşleme profilleri (import_templates). Öneri UYGULANMAZ.
    Tur 16D: başlıksız dosyada `dosya_imzasi` (sütun sayısı + tip dizisi) karşılaştırılır, eşleme konumla."""
    conn = get_db()
    try:
        sablonlar = [dict(r, data_type=veri_turu(r["data_type"])) for r in conn.execute(
            "SELECT id, name, data_type, mapping, imza FROM import_templates ORDER BY name")]
        for s in sablonlar:                  # T31C: eski alan adı (satinalmaci) → buyer (okurken; kayıt değişmez)
            try:
                s["mapping"] = guncel_esleme(s["data_type"], json.loads(s["mapping"] or "{}"))
            except (TypeError, ValueError):
                pass
    finally:
        conn.close()
    return dosya_svc.profil_eslestir(headers, sablonlar, dosya_imzasi=dosya_imzasi)


def _tanimayi_oneriye_kat(oneri: Dict[str, Dict[str, Optional[int]]], tanima: Dict[str, Any]) -> None:
    """17E P8: `suggested_mappings` yalnız başlık benzerliğinden geliyordu — tanıma motorunun KESİN / ÖNERİ bulduğu
    alanlar (kısaltmalı başlık 'Mkt', 'Br.Fyt'; başlıksız dökümde içerikten) öneriye girmiyordu ("32 başlıktan 7").
    Başlık önerisi BOŞ olan alan, sütunu başka alana önerilmemişse tanımadan doldurulur: önce KESİN, sonra ÖNERİ.
    Başlık önerisi olan alan değişmez (bugünkü karar korunur). Biçim aynı (alan → sütun); hiçbiri uygulanmaz —
    arayüzde tanıma kademesi rozetiyle 'öneri · onaylayın' görünür, kullanıcı onaylar."""
    for dt, alanlar in (tanima.get("turler") or {}).items():
        m = oneri.get(dt)
        if m is None:
            continue
        kullanilan = {c for c in m.values() if c is not None}
        for kademe in ("KESIN", "ONERI"):
            for f, a in (alanlar or {}).items():
                c = a.get("sutun")
                if a.get("kademe") != kademe or c is None or f not in m or m[f] is not None or c in kullanilan:
                    continue
                m[f] = c
                kullanilan.add(c)


def _oneri_kaynagi(tanima: Optional[Dict[str, Any]]) -> None:
    """Tur 16D: her tanınan alana `oneri_kaynagi` — ogrenilmis (K8) | baslik (başlık kanıtı) | icerik (içerik/kısıt/
    kesişim; başlık kanıtı yok). Arayüz öneri bilgi metnini buradan yazar ('başlık adına göre' / 'içerikten tanındı')."""
    for alanlar in ((tanima or {}).get("turler") or {}).values():
        for r in alanlar.values():
            bk = [k for k in (r.get("kanitlar") or []) if k.get("tur") == "baslik"]
            r["oneri_kaynagi"] = ("ogrenilmis" if any("öğrenildi" in (k.get("metin") or "") for k in bk)
                                  else "baslik" if bk else "icerik")


def _basliksiz_tanima(headers, satirlar, ogrenilen, ornek=None) -> Dict[str, Any]:
    """Tur 16D: başlıksız dosya — tanıma başlık puanı ALMAZ ('Sütun k' anlamsız başlıktır). K8 öğrenilmiş eşleme varsa
    yalnız o sütun, düzen + konum anahtarıyla tanımaya girer; yanıtta sütun adı yine 'Sütun k' görünür.
    Tur 16F `ornek`: tanıma bu satırlarla (tabakalı örnek); imza (K8/K2 anahtarı) uygulamadaki gibi TÜM satırlardan."""
    imza_ = dosya_svc.basliksiz_imza(satirlar, len(headers))
    anahtarlar = dosya_svc.ogrenme_basliklari(imza_, len(headers))
    bilinen = {k for vt in (ogrenilen or {}).values() for k in vt}
    girdi = [a if ogrenme_svc.anahtar(a) in bilinen else h for a, h in zip(anahtarlar, headers)]
    tanima = tani_hepsi(girdi, satirlar if ornek is None else ornek, ogrenilen)
    degis = {a: h for a, h in zip(anahtarlar, headers) if a in girdi}

    def temiz(x):
        if isinstance(x, str):
            for a, h in degis.items():
                x = x.replace(a, h)
            return x
        if isinstance(x, list):
            return [temiz(v) for v in x]
        if isinstance(x, dict):
            return {k: temiz(v) for k, v in x.items()}
        return x
    if degis:
        tanima = temiz(tanima)
    tanima["basliksiz"] = {"imza": imza_, "duzen": dosya_svc.basliksiz_duzen(imza_),
                           # 16H: öğrenilmiş (olumlu) konumlar — içerik çelişkisi denetimi için {veri_türü: {alan: sütun}}
                           "ogrenilen_konum": {dt: {f: c for c, al in ogrenme_svc.basliga_gore(og, girdi).items()
                                                    for f, olumlu in al.items() if olumlu}
                                               for dt, og in (ogrenilen or {}).items()}}
    return tanima


OGRENILEN_TUTMUYOR = "öğrenilen konum bu dosyada tutmuyor"


def _ogrenilen_celiskisi(tanima: Optional[Dict[str, Any]], profil: Optional[Dict[str, Any]] = None) -> None:
    """16H (başlıksız): öğrenilmiş konum önerisi o sütunun İÇERİĞİYLE çelişiyorsa öneri VERİLMEZ (yerinde).
    Kanıtlar mevcut motorun çıktısıdır: tanımanın çelişki kanıtları (kısıt rolü, tamsayı yönü, tarih sırası …) ·
    tür kapısı / öğrenilen sütunun atanmaması (tip uyuşmazlığı) · K6 örtüşmesi (sütun başka alanın kayıtlı
    değerleriyle örtüşüyor ya da alanın kayıtlı değerleri BAŞKA sütunda). Alan kademe YOK olur, `ogrenilen_uyari`
    {sutun, baslik, metin, kanit[]} taşır; `tanima.ogrenilen_uyarilari` [{veri_turu, alan, ...}]; K2 profil önerisinin
    aynı (alan, sütun) eşlemesi de düşer (`profil.oneri.ogrenilen_uyarilari`)."""
    if not tanima or not tanima.get("basliksiz"):
        return
    konum = tanima["basliksiz"].get("ogrenilen_konum") or {}
    sutunlar = {s.get("sutun"): s for s in tanima.get("sutunlar") or []}
    hedef_alan = kesisim_svc.ALAN_HEDEF

    def ortusme(c):
        o = (sutunlar.get(c) or {}).get("ortusme")
        return o if o and o.get("guclu") else None

    uyarilar = []
    for dt, alanlar in (tanima.get("turler") or {}).items():
        for f, c in (konum.get(dt) or {}).items():
            r = alanlar.get(f)
            if not isinstance(r, dict):
                continue
            ad = (sutunlar.get(c) or {}).get("baslik") or f"Sütun {c + 1}"
            kanit = []
            if r.get("sutun") != c:
                kanit.append(f"'{ad}' içeriği alanın türüne ya da kanıtlarına uymuyor — öğrenilen sütun seçilmedi")
            else:
                kanit += [k["metin"] for k in r.get("kanitlar") or [] if k.get("tur") == "celiski"]
            o = ortusme(c)
            if o and hedef_alan.get(f) != o.get("hedef"):
                kanit.append(f"'{ad}' içeriği {o.get('etiket')} ile örtüşüyor (%{o.get('oran')}) — başka alanın değeri")
            hedef = hedef_alan.get(f)
            if hedef and not (o and o.get("hedef") == hedef):
                baska = [s for s in sutunlar if s != c and (ortusme(s) or {}).get("hedef") == hedef]
                if baska:
                    b = sutunlar[baska[0]]
                    kanit.append(f"{b['ortusme'].get('etiket')} '{b.get('baslik')}' sütununda "
                                 f"(%{b['ortusme'].get('oran')}), öğrenilen '{ad}' sütununda değil")
            if not kanit:
                continue
            uyari = {"sutun": c, "baslik": ad, "metin": OGRENILEN_TUTMUYOR, "kanit": kanit}
            uyarilar.append({"veri_turu": dt, "alan": f, **uyari})
            if r.get("sutun") == c:                      # öneri geri çekilir — kullanıcı sütunu kendisi seçer
                r.update(sutun=None, baslik=None, kademe=YOK, fark=None, oneri_nedeni=None, oneri_kaynagi=None,
                         kanit=f"{OGRENILEN_TUTMUYOR}: " + " · ".join(kanit))
            r["ogrenilen_uyari"] = uyari
    tanima["ogrenilen_uyarilari"] = uyarilar
    oneri = (profil or {}).get("oneri")
    if oneri and uyarilar:
        dus = [u for u in uyarilar if u["veri_turu"] == veri_turu(oneri.get("veri_turu") or "")
               and oneri.get("esleme", {}).get(u["alan"]) == u["sutun"]]
        for u in dus:
            oneri["esleme"].pop(u["alan"], None)
        if dus:
            oneri["ogrenilen_uyarilari"] = dus


def _kesisim(tanima, headers, satirlar, izinli) -> None:
    """K6 (Tur 14G): sütun değerleri × mevcut kayıtlar (firma yetkisi içinde). Hata önizlemeyi düşürmez."""
    conn = get_db()
    try:
        kesisim_svc.kesisim_ekle(conn, tanima, headers, satirlar, izinli)
    except Exception as e:
        tanima["kesisim"] = {"durum": "hata", "metin": f"{type(e).__name__}: {e}"[:300]}
    finally:
        conn.close()


_ONCEKI_PROFILDEN = object()

TANIMA_ORNEK = 2000                                 # Tur 16F: tanıma en çok bu kadar satırla (tabakalı örnek)


def tabakali_ornek(satirlar: List[List[Any]], en_cok: int = TANIMA_ORNEK) -> List[List[Any]]:
    """Tur 16F: dosya `en_cok` eşit dilime bölünür, her dilimden bir satır (baş, orta, son temsil edilir; belirlenimci —
    aynı dosya aynı örneği verir). Küçük dosya olduğu gibi döner."""
    n = len(satirlar)
    if n <= en_cok:
        return satirlar
    return [satirlar[i * n // en_cok] for i in range(en_cok)]


def _kapi_hazirla(kaynak, okuma_prm, *, data_type, mapping, sablon_id, dry_run, gerekce, onceki=_ONCEKI_PROFILDEN,
                  sutun_siniri: bool = False):
    """K9 (Tur 14G): dosyanın eşlenmiş ölçüleri × aynı profilin önceki başarılı yüklemesi + kontrol toplamı.
    Döner (kapi, esleme_ek, denetim_ek). Gerçek uygulamada uyarı varken gerekçe boşsa 400 — yedek/denetim/yazma
    BAŞLAMADAN. Kaynak okunamazsa kapı None (aynı hatayı hat kendisi verir).
    `onceki` verilirse ({run_id, ts, olculer}) profil araması yapılmaz — yeniden eşleme kaynak yüklemeyle kıyaslar.
    `sutun_siniri` (18G, dosya ucu + paket): eşlenen sütun dosyanın genişliği dışındaysa 400 (`esleme_denetle`)."""
    try:
        ok = kaynak.oku(okuma_prm)
    except KaynakHatasi:
        return None, {}, {}
    satirlar = list(ok[1])
    if sutun_siniri and (ok[0] or satirlar):
        esleme_denetle(mapping, max([len(ok[0] or [])] + [len(r) for r in satirlar]))
    ayiklanan, satirlar, _geri = dosya_svc.kimlik_koru(list(ok.ayiklanan or []), satirlar, mapping,
                                                       ok.ilk_veri_satiri)      # 14H #1: hat ile aynı kural
    simdi = kapi_svc.olculer(satirlar, mapping)
    kontrol = dosya_svc.kontrol_karsilastir(ayiklanan, satirlar, mapping) if ayiklanan else None
    conn = get_db()
    try:
        if onceki is _ONCEKI_PROFILDEN:
            onceki = kapi_svc.onceki_bul(conn, data_type, sablon_id)
        gecmis = kapi_svc.gecmis_fiyatlar(conn, satirlar, mapping)          # 17E K2 (b): ürünün DB geçmiş fiyatı
    finally:
        conn.close()
    kapi = kapi_svc.karsilastir(onceki, simdi, kontrol,
                                kapi_svc.satir_denetimi(list(ok[0]), satirlar, mapping, gecmis))   # 17A K2: profilsiz de
    gerekce = (gerekce or "").strip()
    kapi["gerekce_gerekli"] = bool(kapi["uyarilar"])
    if not dry_run and kapi["uyarilar"] and not gerekce:
        raise HTTPException(400, {"mesaj": "Güvenlik kapısı uyarısı var — uygulamak için gerekçe zorunlu "
                                           "(ya da eşlemeyi düzeltin)", "kapi": kapi})
    # ölçü yalnız profilli yüklemede saklanır (karşılaştırma profille yapılır; profilsiz kaydın biçimi değişmez)
    ek = {"sablon_id": sablon_id, "kapi_olculeri": simdi} if sablon_id is not None else {}
    dek: Dict[str, Any] = {}
    if kapi["uyarilar"]:
        dek = {"kapi_gerekce": gerekce[:1000], "kapi_uyarilari": [u["metin"] for u in kapi["uyarilar"]],
               "kapi_onceki_run_id": kapi["onceki_run_id"]}
    return kapi, ek, dek


def _oneriler(headers, samples, kaynak=None, params=None, satirlar=None, izinli=None,
              basliksiz: bool = False) -> Dict[str, Any]:
    """Önizleme eşleme önerisi. `suggested_mappings` biçimi DEĞİŞMEDİ (alan → sütun | null);
    `suspect_mappings` (Tur 4) yanına eklenir: {veri_türü: {alan: {tur, sutun, baslik, onerildi, neden}}} —
    tur='kismi_eslesme' önerildi ama başlık birebir değil · tur='tur_celiskisi' örnekler alan türüyle çelişti,
    önerilmedi · tur='belirsiz_baslik' başlık birden çok anlama gelir (ör. 'Firma'), önerilmedi. Şüphesiz alan
    yanıtta yer almaz.
    `tanima` (Tur 14A, geriye uyumlu EK): kurallı tanıma motoru (app/services/tanima) —
    {sutunlar: [{sutun, baslik, doluluk, farkli, tur, ornek, ortusme}], turler: {veri_türü: {alan: {sutun, baslik,
    kademe KESIN|ONERI|ADAY_YOK|YOK, puan, fark, kesin_fark_esigi, kanit, kanitlar[], oneri_nedeni, adaylar?}}}}.
    Motor hata verirse önizleme DÜŞMEZ: `tanima` None, `tanima_hata` nedeni taşır (sessiz değil).
    Tur 14D: `satirlar` verilirse kaynak YENİDEN okunmaz · tanıma öğrenilen başlıkları (K8) kullanır ·
    `tur_onerisi` (K3: {tur, veri_turleri, puan, emin, fark, kanit[], puanlar}) · `profil` (K2: {oneri, adaylar, esik}).
    Hiçbiri uygulanmaz — kullanıcı onaylar.
    Tur 16D basliksiz: tanıma yalnız içerik + kısıt + K6 (başlık puanı 0); K8 düzen+konum anahtarıyla; K2 konumlu
    imza. Her alanda `oneri_kaynagi` (baslik | icerik | ogrenilmis)."""
    oneri, supheli = {}, {}
    for dt in DATA_TYPES:
        oneri[dt], supheli[dt] = suggest_mapping_detay(headers, dt, samples)
    out: Dict[str, Any] = {"suggested_mappings": oneri, "suspect_mappings": supheli}
    if kaynak is not None or satirlar is not None:
        try:
            if satirlar is None:
                _, satirlar = kaynak.oku(params)
            satirlar = list(satirlar)
            orn = tabakali_ornek(satirlar)              # 16F: büyük dosyada tanıma örnekle (K6 kesişimi tüm satırla)
            out["tanima"] = (_basliksiz_tanima(headers, satirlar, _ogrenilen(), ornek=orn) if basliksiz
                             else tani_hepsi(headers, orn, _ogrenilen()))
            if len(orn) < len(satirlar):                # dayanak açık: doluluk / farklı değer örnekten
                out["tanima"]["ornek"] = {"satir": len(orn), "toplam": len(satirlar), "yontem": "tabakali"}
        except Exception as e:                          # tanıma ek bilgidir; önizlemeyi düşürmez
            out["tanima"], out["tanima_hata"] = None, f"{type(e).__name__}: {e}"[:300]
        if out.get("tanima"):
            _kesisim(out["tanima"], headers, satirlar, izinli)
            _oneri_kaynagi(out["tanima"])
            _tanimayi_oneriye_kat(oneri, out["tanima"])      # 17E P8
        out["tur_onerisi"] = dosya_svc.tur_oner(out["tanima"])
        try:
            out["profil"] = _profil(headers, dosya_imzasi=dosya_svc.basliksiz_imza(list(satirlar or []), len(headers))
                                    if basliksiz else None)
        except Exception as e:
            out["profil"], out["profil_hata"] = None, f"{type(e).__name__}: {e}"[:300]
        if basliksiz:
            _ogrenilen_celiskisi(out.get("tanima"), out.get("profil"))     # 16H: içerikle çelişen öğrenilmiş konum
    return out


# ─── Dosya ───────────────────────────────────────────────────────────────────

PAROLA_METNI = "Açılamadı: dosya parola korumalı. Excel'de parolayı kaldırıp kaydedin, sonra yeniden bırakın."
_CFB = bytes.fromhex("D0CF11E0A1B11AE1")        # OLE2 bileşik dosya imzası


def _parola_korumali(suffix: str, content: bytes) -> bool:
    """Parola korumalı Excel (Mesaj 13, KAPI kararı 4 — desteklenmez, nedeni söylenir). Şifreli .xlsx zip değil OLE2
    kabında gelir ('EncryptionInfo' akışı); .xls OLE2'dir, yalnız şifreleme akışı adı varsa parola sayılır."""
    if not content.startswith(_CFB):
        return False
    if suffix == ".xlsx":
        return True
    return "EncryptionInfo".encode("utf-16-le") in content[:1 << 20]


# ─── Tur 16F: önizleme önbelleği (yükleme belirteci) ─────────────────────────
# "İlk satır: başlık / veri" ya da sayfa seçimi dosyayı YENİDEN YÜKLETMEZ: ilk önizlemede okunan dosya (bayt + ham
# satırlar) bellekte, sahibine (kullanıcı) bağlı bir belirteçle tutulur; aynı parametreli sonuç yeniden hesaplanmaz.
# Süre (son erişimden) ve toplam ağırlık sınırlı; süresi dolan / sınırı aşan en eski kayıt her erişimde atılır.
# Başkasının belirteci ile süresi dolmuş belirteç AYNI yanıtı alır (410) — varlık sızdırılmaz.
ONBELLEK_SURE_SN = 15 * 60
ONBELLEK_BAYT = 256 * 1024 * 1024
ONBELLEK_ADET = 8
HUCRE_BAYT = 64                                     # ham hücre başına bellek tahmini (ağırlık sınırı için)
ISITMA_ESIGI = 1000                                 # bu kadar satırdan büyük dosyada diğer seçenek önceden hesaplanır
ISITMA_GECIKME_SN = 1.0                             # T17G: ısıtma yanıttan bu kadar sonra başlar (hemen gelen uygulamaya yol)
ONBELLEK_YOK_METNI = "Yükleme önbellekte yok (süresi doldu ya da size ait değil) — dosyayı yeniden gönderin"


class _Yukleme:
    def __init__(self, sahip: str, ad: str, suffix: str, content: bytes, sayfalar: List[str], etkin: Optional[str]):
        self.sahip, self.ad, self.suffix, self.content = sahip, ad, suffix, content
        self.sayfalar, self.etkin = sayfalar, etkin
        self.ham: Dict[Optional[str], List[List[Any]]] = {}
        self.sonuc: Dict[tuple, Dict[str, Any]] = {}
        self.kilitler: Dict[tuple, threading.Lock] = {}
        self.kilit = threading.Lock()
        self.son = time.monotonic()
        self.agirlik = len(content)
        self.son_karar: Dict[Optional[str], Dict[str, Any]] = {}   # 17E 4d: sayfa → son önizlemenin başlık kararı


class _OnizlemeOnbellegi:
    def __init__(self):
        self._d: "OrderedDict[str, _Yukleme]" = OrderedDict()
        self._kilit = threading.Lock()

    def _temizle(self) -> None:
        simdi = time.monotonic()
        for k in [k for k, y in self._d.items() if simdi - y.son > ONBELLEK_SURE_SN]:
            del self._d[k]
        while self._d and (len(self._d) > ONBELLEK_ADET or sum(y.agirlik for y in self._d.values()) > ONBELLEK_BAYT):
            self._d.popitem(last=False)             # en eski erişilen

    def ekle(self, y: _Yukleme) -> Optional[str]:
        if y.agirlik > ONBELLEK_BAYT:
            return None
        belirtec = secrets.token_urlsafe(18)
        with self._kilit:
            self._d[belirtec] = y
            self._temizle()
            return belirtec if belirtec in self._d else None

    def al(self, belirtec: str, sahip: str) -> Optional[_Yukleme]:
        with self._kilit:
            self._temizle()
            y = self._d.get(belirtec or "")
            if y is None or not secrets.compare_digest(y.sahip, sahip):
                return None
            y.son = time.monotonic()
            self._d.move_to_end(belirtec)
            return y

    def agirlik_ekle(self, y: _Yukleme, ek: int) -> None:
        with self._kilit:
            y.agirlik += ek
            self._temizle()

    def sil(self, belirtec: str, sahip: str) -> bool:
        """Tur 18C: kullanıcı dosyayı kaldırınca belirteç ve bellekteki dosya hemen düşer (süre dolması beklenmez).
        Başkasının / olmayan belirteç False (aynı yanıt). 18F `cikar` aynı işlemdir (takma ad)."""
        with self._kilit:
            y = self._d.get(belirtec or "")
            if y is None or not secrets.compare_digest(y.sahip, sahip):
                return False
            del self._d[belirtec]
            return True

    cikar = sil                                      # 18F adı (tek gövde, KAPI birleşimi)

    def bosalt(self) -> None:                        # testler için
        with self._kilit:
            self._d.clear()


_ONBELLEK = _OnizlemeOnbellegi()


def dosya_okunamadi_metni(e: BaseException) -> str:
    """Bozuk dosyanın (zip değil, eksik kitap, kesik indirme) TEK Türkçe metni — tek dosya önizlemesi (400) ve toplu
    paket kaynağı (durum 'hata') aynı metni söyler (Tur 18E3; 18C paketindeki yakalama buradan)."""
    return (f"Dosya okunamadı ({type(e).__name__}) — dosyayı Excel'de açıp yeniden kaydedin ya da kaldırın")


def _sahip(user) -> str:
    return f"{(user or {}).get('id')}:{(user or {}).get('username')}"


def _yukleme_kur(ad: str, suffix: str, content: bytes, sahip: str, sheet: str = "") -> _Yukleme:
    """Dosya baytları + sayfa listesi (tek açılış). T17D hız: istenen sayfanın (boşsa etkin sayfa) ham satırları AYNI
    açılışta okunur — kitap ikinci kez yüklenmez (33 bin satırda ~4 sn). Okuma `ExcelKaynak._ham` ile birebir aynı
    (wb[sayfa].iter_rows(values_only=True)); diğer sayfalar ilk istendiklerinde okunur (`_ham_al`)."""
    sayfalar: List[str] = []
    etkin: Optional[str] = None
    ham = None
    if suffix == ".xlsx":                           # T17G: hızlı okuyucu (openpyxl ile birebir; olmazsa kayıtlı düşüş)
        try:
            sayfalar, etkin, sayfa, satirlar = hizli_oku(content, sheet or None)
            y = _Yukleme(sahip, ad, suffix, content, sayfalar, etkin)
            y.ham[sayfa] = satirlar
            return y
        except HizliOkumaYok as e:
            dusus_kaydet(str(e), ad)
        # 94-G H4: zip üyesi bozuk → KaynakHatasi(ZIP_BOMBA_METNI) çağırana gider (önizleme 400, paket hata kaynağı)
    if suffix in (".xlsx", ".xls"):
        with _GeciciDosya(SimpleNamespace(filename=ad), content) as kaynak:
            try:
                wb = kaynak._wb()
            except Exception:                       # bozuk dosya: nedeni asıl okuma söyler (bugünkü 400 metni)
                return _Yukleme(sahip, ad, suffix, content, [], None)
            try:
                sayfalar, etkin = list(wb.sheetnames), (wb.active.title if wb.active is not None else None)
                sayfa = sheet or etkin or None
                if sayfa and sayfa in wb.sheetnames:
                    try:
                        ham = (sayfa, [list(row) for row in wb[sayfa].iter_rows(values_only=True)])
                    except Exception:               # okuma hatası: asıl okuma (`_ham_al`) aynı hatayı söyler
                        ham = None
            finally:
                wb.close()
    y = _Yukleme(sahip, ad, suffix, content, sayfalar, etkin)
    if ham is not None:
        y.ham[ham[0]] = ham[1]
    return y


def _ham_al(y: _Yukleme, sayfa: Optional[str]) -> List[List[Any]]:
    with y.kilit:
        if sayfa in y.ham:
            return y.ham[sayfa]
    ham = None
    if y.suffix == ".xlsx" and sayfa:               # T17G: başka sayfa da hızlı okuyucuyla (olmazsa kayıtlı düşüş)
        try:
            ham = hizli_oku(y.content, sayfa)[3]
        except HizliOkumaYok as e:
            dusus_kaydet(str(e), y.ad)
    if ham is None:
        with _GeciciDosya(SimpleNamespace(filename=y.ad), y.content) as kaynak:
            ham = kaynak._ham({"sayfa": sayfa})
    with y.kilit:
        y.ham[sayfa] = ham
    _ONBELLEK.agirlik_ekle(y, sum(len(r) for r in ham) * HUCRE_BAYT)
    return ham


def _veri_izi() -> str:
    """Önbellekteki sonucun dayandığı veri: öğrenilmiş eşlemeler (K8) + kayıtlı eşleme profilleri (K2) + yükleme kaydı
    (her uygulama/kuru deneme bir kayıt; K6 kesişimi veriye bağlı). Biri değişince sonuç yeniden hesaplanır."""
    conn = get_db()
    try:
        runs = list(conn.execute("SELECT count(*), max(id) FROM import_runs").fetchone())
        sab = [list(r) for r in conn.execute("SELECT id, data_type, mapping, imza FROM import_templates ORDER BY id")]
    finally:
        conn.close()
    govde = json.dumps([runs, sab, _ogrenilen()], sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha1(govde.encode("utf-8")).hexdigest()


# ─── Tur 20A: eşleme sihirbazı verisi (Mesaj 16 "Data") ─────────────────────
# Önizleme yanıtına geriye uyumlu EK: tanima.sutunlar[] başına {min, max, tarih_araligi, en_sik, desen} ·
# ornek_satirlar{ilk, dagitik} · saglama{carpim, tarih, toplam} · kayit_karti[]. Hesap TÜM veri satırlarından
# (tanımanın tabakalı örneğinden değil). Toplam satırları (Genel Toplam / Toplam / Ara Toplam) işaretlenir ve
# istatistikten, çarpım sağlamasından, örnek ve kayıt kartından dışlanır. Sayı/tarih okuması içe aktarmanın kuralıdır
# (importer._float / _DATE_FORMATS) — tarih yer tutucusu (MIN_REAL_DATE öncesi, ERP'nin 01.01.1975'i) burada
# ATILMAZ, şüphe olarak SAYILIR (içe aktarma onu boş yazar). Hata önizlemeyi düşürmez: `sihirbaz_hata`.
SIHIRBAZ_ILK = 100            # ornek_satirlar.ilk: dosyanın ilk N kayıt satırı
SIHIRBAZ_DAGITIK = 100        # ornek_satirlar.dagitik tavanı (ilk + dağıtık ≤ 200)
SIHIRBAZ_DILIM = 60           # dağıtık: baş/orta/son eşit aralıklı satır (kalan yer uç değer satırlarına)
SIHIRBAZ_EN_SIK = 5
SIHIRBAZ_HUCRE = 120          # örnek satır / kayıt kartı hücresi en çok bu kadar karakter
SIHIRBAZ_SUPHELI = 20
SIHIRBAZ_GELECEK_GUN = 366    # bugünden bu kadar gün sonrası tarih şüphelidir
_TARIH_BICIMI = re.compile(r"\d{1,4}[./-]\d{1,2}[./-]\d{1,4}")
_BOS_HUCRE = ("bos", None)


def _hucre_coz(v: Any) -> tuple:
    """(tür 'bos'|'tarih'|'sayi'|'metin', değer). Tarih ISO metin (yer tutucu dahil — eşik uygulanmaz), sayı float."""
    if v is None:
        return _BOS_HUCRE
    if isinstance(v, bool):
        return ("metin", None)
    if isinstance(v, (datetime.date, datetime.datetime)):
        return ("tarih", v.strftime("%Y-%m-%d"))
    if isinstance(v, (int, float)):
        return ("sayi", float(v)) if math.isfinite(v) else ("metin", None)
    try:
        return _hucre_coz_onb(v)
    except TypeError:
        return _hucre_coz_hesapla(v)


@functools.lru_cache(maxsize=262144, typed=True)
def _hucre_coz_onb(v: Any) -> tuple:
    return _hucre_coz_hesapla(v)


def _hucre_coz_hesapla(v: Any) -> tuple:
    s = str(v).strip()
    if not s:
        return _BOS_HUCRE
    if _TARIH_BICIMI.fullmatch(s):
        for fmt in _DATE_FORMATS:                    # importer._date ile aynı biçimler, aynı sıra
            try:
                return ("tarih", datetime.datetime.strptime(s, fmt).strftime("%Y-%m-%d"))
            except ValueError:
                continue
        return ("metin", None)
    try:
        x = _imp_sayi([s], 0)
    except Exception:
        x = None
    return ("sayi", x) if x is not None and math.isfinite(x) else ("metin", None)


def _goster(v: Any) -> str:
    """Hücrenin ekranda görünen metni (Excel sayı artığı 5.0 → '5', tarih-saat gece yarısı → tarih)."""
    if v is None:
        return ""
    if isinstance(v, datetime.datetime):
        return v.strftime("%Y-%m-%d") if (v.hour, v.minute, v.second) == (0, 0, 0) else v.isoformat(sep=" ")
    if isinstance(v, datetime.date):
        return v.isoformat()
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


class _Kolon:
    """Bir sütunun tüm dosyadaki değerleri + farklı değer başına TEK çözüm (hız: hücre başına değil farklı değer başına
    okuma — 33 bin satırda ~1,2 M hücre, farklı değer çok daha az)."""
    __slots__ = ("deger", "cozum", "bos")

    def __init__(self, deger: tuple):
        self.deger = deger
        self.cozum = {v: _hucre_coz(v) for v in set(deger)}
        self.bos = {v for v, c in self.cozum.items() if c[0] == "bos"}

    def coz(self, i: int) -> tuple:
        return self.cozum[self.deger[i]]


def _kolonlar(satirlar: List[List[Any]], genislik: int) -> List[_Kolon]:
    if not satirlar:
        return [_Kolon(()) for _ in range(genislik)]
    hizali = [r[:genislik] if len(r) >= genislik else list(r) + [None] * (genislik - len(r)) for r in satirlar]
    return [_Kolon(d) for d in zip(*hizali)]


def _toplam_satirlari(satirlar: List[List[Any]], kolonlar: List[_Kolon],
                      mapping: Dict[str, Any]) -> Dict[int, Dict[str, Any]]:
    """Tabloda kalan toplam satırları (ayıklama uygulanmadıysa): sıra (0 tabanlı) → {tur, genel, metin}. K1 kuralı
    (`dosya._toplam_bilgi`) + 14H #1 kimlik koruması: eşlenmiş kimlik alanı (etiket dışında) doluysa satır kayıttır.
    Hız: aday satır = bir hücresinin TAMAMI toplam etiketi olan satır (K1'in etiket şartı; farklı değer üstünden)."""
    kol = {c for a, c in (mapping or {}).items()
           if a in dosya_svc.KIMLIK_ALANLARI and isinstance(c, int) and not isinstance(c, bool)}
    aday = set()
    for k in kolonlar:
        etiket = {v for v, c in k.cozum.items()
                  if c[0] == "metin" and isinstance(v, str) and len(v) <= 40 and _norm_words(v) in dosya_svc._TOPLAM_ETIKET}
        if etiket:
            aday.update(i for i, v in enumerate(k.deger) if v in etiket)
    out = {}
    for i in sorted(aday):
        r = satirlar[i]
        b = dosya_svc._toplam_bilgi(r)
        if not b or any(c < len(r) and c != b[2] and dosya_svc._dolu(r[c]) for c in kol):
            continue
        out[i] = {"tur": b[0], "genel": b[1], "metin": " · ".join(_goster(v) for v in r if dosya_svc._dolu(v))[:120]}
    return out


def _ilk_satir(k: _Kolon, deger: Any, disla) -> Optional[int]:
    i = -1
    while True:
        try:
            i = k.deger.index(deger, i + 1)
        except ValueError:
            return None
        if i not in disla:
            return i


def _sutun_karti(k: _Kolon, disla, bugun_sinir: str) -> tuple:
    """Bir sütunun tüm dosyadan kimlik kartı → (kart, (yer tutucu, uzak gelecek) sayaçları, uç satırlar (min_i, max_i)).
    Sayımlar farklı değer üstünden (dışlanan toplam / boş satırlar düşülür); yalnız 'sirali' sırayla taranır."""
    sayac = Counter(k.deger)
    for i in disla:
        if i < len(k.deger):
            sayac[k.deger[i]] -= 1
    dolu = sayi_n = tarih_n = tamsayi = negatif = 0
    mn = mx = tmin = tmax = None
    mn_v = mx_v = tmin_v = tmax_v = None
    yer: Dict[str, int] = {}
    gelecek: Dict[str, int] = {}
    gorunen: Counter = Counter()
    sinif: Counter = Counter()
    for v, n in sayac.items():
        if n <= 0 or v in k.bos:
            continue
        t, d = k.cozum[v]
        dolu += n
        g = _goster(v)
        gorunen[g] += n
        if t == "sayi":
            sayi_n += n
            negatif += n if d < 0 else 0
            tamsayi += n if d.is_integer() else 0
            if mn is None or d < mn:
                mn, mn_v = d, v
            if mx is None or d > mx:
                mx, mx_v = d, v
        elif t == "tarih":
            tarih_n += n
            if d < MIN_REAL_DATE:
                yer[d] = yer.get(d, 0) + n
                continue
            if d > bugun_sinir:
                gelecek[d] = gelecek.get(d, 0) + n
            if tmin is None or d < tmin:
                tmin, tmin_v = d, v
            if tmax is None or d > tmax:
                tmax, tmax_v = d, v
        else:
            s = _sozluk_sinifi(g)
            if s:
                sinif[s] += n
    tekil = len(gorunen)
    sayisal = bool(dolu) and sayi_n >= 0.5 * dolu
    tarihsel = bool(dolu) and tarih_n >= 0.5 * dolu
    metin_say = dolu - sayi_n - tarih_n
    desen = []
    if dolu >= 2 and tekil == 1:
        desen.append("sabit")
    if dolu >= 2 and tekil == dolu:
        desen.append("tekrarsiz")
    if dolu >= 5 and sayi_n >= 0.98 * dolu and tamsayi == sayi_n and tekil >= 2 and mn == 1:
        onceki, uyan, artan, m = None, 0, 0, 0            # kalem sıra no / ardışık numara (kisit.sira_no_mu bitişik)
        for i, v in enumerate(k.deger):
            if v in k.bos or i in disla:
                continue
            t, d = k.cozum[v]
            if t != "sayi":
                continue
            m += 1
            art = onceki is not None and d == onceki + 1
            uyan += d == 1 or art
            artan += art
            onceki = d
        if m and uyan >= 0.95 * m and artan >= 0.1 * m:
            desen.append("sirali")
    if sayisal and tamsayi == sayi_n:
        desen.append("tamsayi")
    if negatif:
        desen.append("negatif")
    if metin_say and sinif["birim"] >= 0.8 * dolu:
        desen.append("birim_metni")
    if metin_say and sinif["para"] >= 0.8 * dolu:
        desen.append("para_birimi")
    if yer:
        desen.append("yer_tutucu_tarih")
    if dolu and max(sayi_n, tarih_n, metin_say) < 0.8 * dolu:
        desen.append("karisik_tur")
    en_sik = [{"deger": g[:SIHIRBAZ_HUCRE], "adet": n} for g, n in gorunen.most_common(SIHIRBAZ_EN_SIK) if n >= 2]
    kart = {"min": mn if sayisal else None, "max": mx if sayisal else None,
            "tarih_araligi": ({"min": tmin, "max": tmax, "yer_tutucu": sum(yer.values())} if tarihsel else None),
            "en_sik": en_sik, "desen": desen}
    if sayisal:
        uc = (_ilk_satir(k, mn_v, disla), _ilk_satir(k, mx_v, disla))
    elif tarihsel and tmin is not None:
        uc = (_ilk_satir(k, tmin_v, disla), _ilk_satir(k, tmax_v, disla))
    else:
        uc = (None, None)
    return kart, ((yer, gelecek) if tarihsel else ({}, {})), uc


def _satir_ozeti(r: List[Any], genislik: int) -> List[str]:
    return [_goster(r[c] if c < len(r) else None)[:SIHIRBAZ_HUCRE] for c in range(genislik)]


def _sihirbaz_veri_turu(sonuc: Dict[str, Any]) -> str:
    tur = sonuc.get("tur_onerisi") or {}
    for dt in tur.get("veri_turleri") or []:
        if dt in DATA_TYPES:
            return dt
    return tur.get("tur") if tur.get("tur") in DATA_TYPES else "orders"


def _esli(mapping: Dict[str, Any], *alanlar) -> tuple:
    for a in alanlar:
        c = (mapping or {}).get(a)
        if isinstance(c, int) and not isinstance(c, bool):
            return c, a
    return None, None


def _carpim_saglamasi(kolonlar: List[_Kolon], disla, mapping: Dict[str, Any]) -> Dict[str, Any]:
    """Miktar × birim fiyat ≈ tutar SATIR SATIR (karışık para birimi bozmaz: her satır kendi içinde sınanır).
    Tolerans kisit.yakin (±%1, en az 0,02 — kuruş yuvarlaması); KDV dahil tutarda kisit.KDV_CARPANLARI. Gerekli
    sütunlardan biri eşlenmemişse durum 'yapilamadi' (hata değil, neden metniyle)."""
    m, _ = _esli(mapping, "quantity")
    f, _ = _esli(mapping, "unit_price", "price")
    t, t_alan = _esli(mapping, "amount_excl_tax", "amount_incl_tax", "fatura_tutari")
    eksik = [ad for ad, c in (("Tutar", t), ("Miktar", m), ("Birim fiyat", f)) if c is None]
    if not eksik and max(m, f, t) >= len(kolonlar):
        eksik = ["Tutar"]
    if eksik:
        return {"durum": "yapilamadi", "neden": f"{', '.join(eksik)} sütunu eşlenmedi — çarpım sağlaması yapılamadı",
                "sutunlar": {"miktar": m, "fiyat": f, "tutar": t}, "tutan": None, "toplam": None, "atlanan": None,
                "ornekler": []}
    kdv = t_alan == "amount_incl_tax"
    tutan, toplam, atlanan, ornekler = _carpim_say(kolonlar[m], kolonlar[f], kolonlar[t], disla, kdv, ornek=3)
    return {"durum": "hesaplandi" if toplam else "yapilamadi",
            "neden": None if toplam else "Miktar, birim fiyat ve tutarı birlikte okunan satır yok",
            "sutunlar": {"miktar": m, "fiyat": f, "tutar": t}, "kdv_dahil": kdv, "tolerans": "±%1 (en az 0,02)",
            "tutan": tutan if toplam else None, "toplam": toplam if toplam else None, "atlanan": atlanan,
            "ornekler": ornekler}


def _carpim_say(km: _Kolon, kf: _Kolon, kt: _Kolon, disla, kdv: bool, ornek: int = 0,
                satirlar: Optional[List[int]] = None) -> tuple:
    """(tutan, sınanan, atlanan, örnekler: önce tutmayan sonra tutan, en çok `ornek`). `satirlar` verilirse yalnız o
    satırlar (yer değiştirme ön elemesi)."""
    tutan = toplam = atlanan = 0
    tutmayan, tutanlar = [], []
    for i in (range(len(km.deger)) if satirlar is None else satirlar):
        if i in disla:
            continue
        x, y, z = km.coz(i), kf.coz(i), kt.coz(i)
        if x[0] == "bos" and y[0] == "bos" and z[0] == "bos":
            continue
        if x[0] != "sayi" or y[0] != "sayi" or z[0] != "sayi":
            atlanan += 1
            continue
        toplam += 1
        beklenen = x[1] * y[1]
        ok = kisit_svc.yakin(beklenen, z[1]) or (kdv and any(kisit_svc.yakin(beklenen * k, z[1])
                                                            for k in kisit_svc.KDV_CARPANLARI))
        tutan += ok
        if ornek:
            hedef = tutanlar if ok else tutmayan
            if len(hedef) < ornek:
                hedef.append({"sira": i + 1, "miktar": x[1], "fiyat": y[1], "tutar": z[1],
                              "beklenen": round(beklenen, 6), "fark": round(z[1] - beklenen, 6), "tutuyor": bool(ok)})
    return tutan, toplam, atlanan, (tutmayan + tutanlar)[:ornek]


# ─── T27A: kur ve para birimi sağlaması (uyarı verir, Uygula'yı DURDURMAZ) ─────────────────────────────────────────
# Para birimi başına satır, kendi para biriminde tutar, TL karşılığı (programın kuralıyla: metrikler.KUR_KURALI —
# TL olduğu gibi, döviz × satırın geçerli kuru), kur dağılımı; TL'ye çevrilemeyen tutar para birimi cinsinden.
# Para birimi tanıma metrikler.para_birimi (tek yardımcı) — içe aktarmanın ve sorguların kullandığı AYNI kural.
# T30A: kur durumu (gecerli/yok/supheli) metrikler.kur_durumu'dan — eşik ve kat orada TEK yerde. Teklif türünde tutar
# sütunu yoksa teklif fiyatı (price) okunur (sağlama satır başına; çevrim kuralı aynı).
KUR_ORNEK = 3


def _kur_saglamasi(kolonlar: List[_Kolon], disla, mapping: Dict[str, Any]) -> Dict[str, Any]:
    from app.services.analytics import metrikler as M
    p, _ = _esli(mapping, "currency")
    r, _ = _esli(mapping, "exchange_rate")
    t, t_alan = _esli(mapping, "amount_excl_tax", "amount_incl_tax", "price")
    sut = {"para_birimi": p, "kur": r, "tutar": t}
    if p is None or t is None or max(p, t, -1 if r is None else r) >= len(kolonlar):
        eksik = [ad for ad, c in (("Para birimi", p), ("Tutar", t)) if c is None] or ["Para birimi"]
        return {"durum": "yapilamadi", "neden": f"{', '.join(eksik)} sütunu eşlenmedi — kur sağlaması yapılamadı",
                "sutunlar": sut, "para_birimleri": [], "uyarilar": []}
    kp, kt = kolonlar[p], kolonlar[t]
    kr = kolonlar[r] if r is not None else None
    grup: Dict[str, Dict[str, Any]] = {}
    tl_kur, kur_yok, supheli, taninmayan = [], [], [], Counter()
    gecerli: Dict[str, List[tuple]] = {}
    for i in range(len(kp.deger)):
        if i in disla:
            continue
        z = kt.coz(i)
        if z[0] != "sayi":
            continue
        ham = kp.deger[i]
        ham_s = None if kp.coz(i)[0] == "bos" else _goster(ham)
        kod = M.para_birimi(ham_s)
        if ham_s and not M.para_birimi_taninir(ham_s):
            taninmayan[ham_s[:40]] += 1
        x = kr.coz(i) if kr is not None else ("bos",)
        kur = x[1] if x[0] == "sayi" else None
        g = grup.setdefault(kod, {"para_birimi": kod, "satir": 0, "tutar": 0.0, "tl_karsiligi": 0.0,
                                  "cevrilemeyen_tutar": 0.0})
        g["satir"] += 1
        g["tutar"] += z[1]
        durum = M.kur_durumu(ham_s, kur)
        if kod == M.YEREL_PB:
            g["tl_karsiligi"] += z[1]
            if kur is not None and kur != 1.0:
                tl_kur.append({"sira": i + 1, "para_birimi": ham_s or "", "kur": kur, "tutar": z[1]})
        elif durum == "gecerli":
            g["tl_karsiligi"] += z[1] * kur
            gecerli.setdefault(kod, []).append((i, kur, z[1]))
        else:                            # T30A: 'yok' ve '≤1 şüpheli' aynı dayanak — toplama GİRMEZ
            g["cevrilemeyen_tutar"] += z[1]
            (kur_yok if durum == "yok" else supheli).append({"sira": i + 1, "para_birimi": kod, "kur": kur,
                                                              "tutar": z[1]})
    ters = []
    for kod, xs in gecerli.items():
        kurlar = sorted(k for _, k, _ in xs)
        med = statistics.median(kurlar)
        grup[kod]["kur"] = {"gecerli": len(kurlar), "min": kurlar[0], "medyan": med, "maks": kurlar[-1]}
        ters += [{"sira": i + 1, "para_birimi": kod, "kur": k, "tutar": tt, "medyan": med}
                 for i, k, tt in xs if M.kur_durumu(kod, k, med) == "supheli"]
    ters.sort(key=lambda o: o["sira"])
    for g in grup.values():
        g.setdefault("kur", None)
        for a in ("tutar", "tl_karsiligi", "cevrilemeyen_tutar"):
            g[a] = round(g[a], 2)

    def _haric(xs) -> Dict[str, float]:
        h: Dict[str, float] = {}
        for o in xs:
            h[o["para_birimi"]] = h.get(o["para_birimi"], 0.0) + o["tutar"]
        return h

    def _haric_liste(h: Dict[str, float]) -> List[Dict[str, Any]]:
        return [{"para_birimi": k, "tutar": round(v, 2)} for k, v in sorted(h.items())]

    haric = _haric(kur_yok + supheli)
    uyarilar = []
    if tl_kur:
        uyarilar.append({"tur": "tl_kur_bir_degil", "satir": len(tl_kur), "ornekler": tl_kur[:KUR_ORNEK],
                         "metin": f"{len(tl_kur)} TL satırında kur 1 değil — TL tutar olduğu gibi alınır, kur kullanılmaz"})
    if kur_yok:
        h = _haric(kur_yok)
        uyarilar.append({"tur": "doviz_kur_yok", "satir": len(kur_yok), "ornekler": kur_yok[:KUR_ORNEK],
                         "haric": _haric_liste(h),
                         "metin": f"{len(kur_yok)} döviz satırında kur boş, ≤0 ya da 1,0 — TL toplamına GİRMEZ "
                                  f"({M.kur_yok_metni(_haric_liste(h))})"})
    if supheli:
        h = _haric(supheli)
        uyarilar.append({"tur": "doviz_kur_supheli", "satir": len(supheli), "ornekler": supheli[:KUR_ORNEK],
                         "haric": _haric_liste(h),
                         "metin": f"{len(supheli)} döviz satırında kur 1'in altında — ters yazılmış olabilir; TL "
                                  f"toplamına GİRMEZ ({M.kur_yok_metni(_haric_liste(h))})"})
    if ters:
        uyarilar.append({"tur": "ters_kur", "satir": len(ters), "ornekler": ters[:KUR_ORNEK],
                         "metin": f"{len(ters)} satırda kur, para biriminin medyan kurundan {M.KUR_SUPHE_KAT:g} kattan "
                                  f"fazla sapıyor — ters yazılmış olabilir (TL toplamına bu kurla girer)"})
    if taninmayan:
        uyarilar.append({"tur": "taninmayan_para_birimi", "satir": sum(taninmayan.values()),
                         "degerler": [{"deger": d, "adet": n} for d, n in taninmayan.most_common(KUR_ORNEK)],
                         "metin": f"{sum(taninmayan.values())} satırda para birimi tanınmadı — döviz sayılır, TL değil"})
    pbs = sorted(grup.values(), key=lambda g: (-g["satir"], g["para_birimi"]))
    return {"durum": "hesaplandi" if pbs else "yapilamadi",
            "neden": None if pbs else "Para birimi ve tutarı birlikte okunan satır yok",
            "sutunlar": sut, "tutar_alani": t_alan, "para_birimleri": pbs,
            "tl_karsiligi": round(sum(g["tl_karsiligi"] for g in pbs), 2),
            "cevrilemeyen": [{"para_birimi": k, "tutar": round(v, 2)} for k, v in sorted(haric.items())],
            "uyarilar": uyarilar, "kural": M.KUR_KURALI}


YER_DEGISTIRME_ALT = 0.50       # çarpım uyumu bunun altındaysa yer değiştirme aranır
YER_DEGISTIRME_UST = 0.90       # değiştirilmiş eşlemede uyum bunun üstündeyse öneri döner
YER_DEGISTIRME_ON = 300         # ön eleme: ilk N sınanabilir satır (kisit.ON_KONTROL deseni); kazanan TÜM dosyada


def _yer_degistirme(kolonlar: List[_Kolon], kartlar: Dict[int, Dict[str, Any]], disla, mapping: Dict[str, Any],
                    carpim: Dict[str, Any], headers: List[Any]) -> Optional[Dict[str, Any]]:
    """Mesaj 16 dönüşü (B↔E): çarpım uyumu < %50 iken çarpımın bir sütunu (miktar / fiyat / tutar) başka bir sayısal
    sütunla yer değiştirince uyum > %90 oluyorsa öneri {a_sutun (şu an eşli), b_sutun, onceki_oran, sonraki_oran
    (yüzde)}, yoksa None. Uygulanmaz — kullanıcı onaylar ('B ile E'yi değiştir' / 'Böyle bırak')."""
    if carpim.get("durum") != "hesaplandi" or not carpim.get("toplam"):
        return None
    onceki = carpim["tutan"] / carpim["toplam"]
    if onceki >= YER_DEGISTIRME_ALT:
        return None
    s = carpim["sutunlar"]
    roller = {"miktar": s["miktar"], "fiyat": s["fiyat"], "tutar": s["tutar"]}
    # Tur 20C (DENETIM-20 şüphe 2): tutar Fatura Tutarı'ndan geliyorsa 'tutar' rolü takas edilmez — 'Değiştir' satır
    # tutarı sütununu fatura_tutari ALANINA yazardı (fatura toplamı çarpımı zaten tutmaz; doğrusu satır tutarını eşlemek)
    fatura = _esli(mapping, "amount_excl_tax", "amount_incl_tax", "fatura_tutari")[1] == "fatura_tutari"
    kdv = bool(carpim.get("kdv_dahil"))
    adaylar = [c for c, k in kartlar.items() if k.get("min") is not None and c not in roller.values()]
    if not adaylar:
        return None
    on = [i for i in range(len(kolonlar[s["miktar"]].deger)) if i not in disla][:YER_DEGISTIRME_ON]
    elenen = []
    for rol, a in roller.items():
        if rol == "tutar" and fatura:
            continue
        for b in adaylar:
            r = {**roller, rol: b}
            tut, n, _, _ = _carpim_say(kolonlar[r["miktar"]], kolonlar[r["fiyat"]], kolonlar[r["tutar"]], disla, kdv,
                                       satirlar=on)
            if n and tut >= YER_DEGISTIRME_UST * n:
                elenen.append((tut / n, rol, a, b, r))
    en_iyi = None
    for _, rol, a, b, r in sorted(elenen, key=lambda e: -e[0])[:3]:
        tut, n, _, _ = _carpim_say(kolonlar[r["miktar"]], kolonlar[r["fiyat"]], kolonlar[r["tutar"]], disla, kdv)
        if n and tut / n > YER_DEGISTIRME_UST and (en_iyi is None or tut / n > en_iyi[0]):
            en_iyi = (tut / n, rol, a, b, tut, n)
    if en_iyi is None:
        return None
    oran, rol, a, b, tut, n = en_iyi
    ters = {c: alan for alan, c in (mapping or {}).items() if isinstance(c, int) and not isinstance(c, bool)}
    ad = {c: (_goster(headers[c]) if c < len(headers) else "") or f"Sütun {c + 1}" for c in (a, b)}
    return {"a_sutun": a, "b_sutun": b, "rol": rol, "a_alan": ters.get(a), "b_alan": ters.get(b),
            "a_baslik": ad[a], "b_baslik": ad[b],
            "onceki_oran": round(100 * onceki, 1), "sonraki_oran": round(100 * oran, 1), "tutan": tut, "toplam": n,
            "metin": f"'{ad[a]}' ile '{ad[b]}' yer değiştirmiş olabilir: değiştirince çarpım uyumu "
                     f"%{round(100 * onceki)} → %{round(100 * oran)}"}


def _kayit_karti(satirlar: List[List[Any]], kolonlar: List[_Kolon], disla, headers: List[Any], dt: str,
                 mapping: Dict[str, Any], genislik: int) -> List[Dict[str, Any]]:
    """2-3 temsili satır, KAYDEDİLECEĞİ biçimde: önerilen eşlemeyle alan → içe aktarmanın okuduğu değer (sayı float,
    tarih ISO; 1990 öncesi yer tutucu ve okunamayan değer boş yazılır — `not` nedenini söyler) + eşlenmeyen dolu
    sütunlar serbest alan. Temsili: eşlenmiş alanları EN DOLU satırlar arasından baş / orta / son."""
    alanlar = [(a, c) for a in (DATA_TYPES.get(dt, {}).get("fields") or {})
               for c in [(mapping or {}).get(a)] if isinstance(c, int) and not isinstance(c, bool) and c < genislik]
    if not alanlar or not satirlar:
        return []
    kolon = sorted({c for _, c in alanlar})
    bayrak = [[v not in kolonlar[c].bos for v in kolonlar[c].deger] for c in kolon]
    doluluk = [sum(t) for t in zip(*bayrak)]
    for i in disla:
        if i < len(doluluk):
            doluluk[i] = -1
    en = max(doluluk, default=0)
    if en <= 0:
        return []
    aday = [i for i, d in enumerate(doluluk) if d == en]
    secilen = sorted({aday[0], aday[len(aday) // 2], aday[-1]})
    etiket = DATA_TYPES[dt]["fields"]
    eslenen = set(kolon)
    out = []
    for i in secilen:
        r = satirlar[i]
        kalem = []
        for a, c in alanlar:
            v = r[c] if c < len(r) else None
            ham = _goster(v)[:SIHIRBAZ_HUCRE]
            not_ = None
            if a in NUMERIC_FIELDS:
                try:
                    deger = _imp_sayi([v], 0)
                except Exception:
                    deger = None
            elif a in DATE_FIELDS:
                try:
                    deger = _imp_tarih([v], 0)
                except Exception:
                    deger = None
                hc = _hucre_coz(v)
                if deger is None and hc[0] == "tarih" and hc[1] < MIN_REAL_DATE:
                    not_ = f"{MIN_REAL_DATE[:4]} öncesi tarih yer tutucudur — boş yazılır"
            else:
                deger = ham or None
            if not_ is None and ham and deger is None:
                not_ = "okunamadı — boş yazılır"
            kalem.append({"alan": a, "etiket": (etiket.get(a) or {}).get("label", a), "sutun": c,
                          "baslik": _goster(headers[c]) if c < len(headers) else "", "ham": ham, "deger": deger,
                          "not": not_})
        serbest = [{"sutun": c, "baslik": _goster(headers[c]) if c < len(headers) else "",
                    "deger": _goster(r[c])[:SIHIRBAZ_HUCRE]}
                   for c in range(genislik) if c not in eslenen and c < len(r) and dosya_svc._dolu(r[c])]
        out.append({"sira": i + 1, "veri_turu": dt, "alanlar": kalem, "serbest": serbest})
    return out


def _sihirbaz_verisi(sonuc: Dict[str, Any], satirlar: List[List[Any]], dz: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Mesaj 16 Data — bkz. bölüm başı. `sonuc` önizleme yanıtı (headers, suggested_mappings, tanima, tur_onerisi)."""
    headers = list(sonuc.get("headers") or [])
    satirlar = list(satirlar or [])
    n = len(satirlar)
    genislik = max([len(headers)] + [len(r) for r in satirlar])
    dt = _sihirbaz_veri_turu(sonuc)
    mapping = (sonuc.get("suggested_mappings") or {}).get(dt) or {}
    kolonlar = _kolonlar(satirlar, genislik)
    haric = _toplam_satirlari(satirlar, kolonlar, mapping)
    bos = None                                       # tamamen boş satır: her sütunda boş (aday kümesi daralarak)
    for k in kolonlar:
        bos = {i for i in (range(n) if bos is None else bos) if k.deger[i] in k.bos}
        if not bos:
            break
    bos = (bos or set()) - set(haric)
    disla = set(haric) | bos
    bugun_sinir = (datetime.date.today() + datetime.timedelta(days=SIHIRBAZ_GELECEK_GUN)).isoformat()

    kartlar, uc_satir = {}, {}
    supheli, tmin, tmax = [], None, None
    for c, k in enumerate(kolonlar):
        kart, (yer, gelecek), uc = _sutun_karti(k, disla, bugun_sinir)
        kartlar[c] = kart
        for yon, i in zip(("min", "max"), uc):
            if i is not None:
                uc_satir.setdefault(i, []).append({"sutun": c, "yon": yon})
        ta = kart["tarih_araligi"]
        if ta:
            tmin = ta["min"] if ta["min"] and (tmin is None or ta["min"] < tmin) else tmin
            tmax = ta["max"] if ta["max"] and (tmax is None or ta["max"] > tmax) else tmax
        baslik = _goster(headers[c]) if c < len(headers) else ""
        supheli += [{"sutun": c, "baslik": baslik, "deger": d, "adet": m, "neden": "yer_tutucu"} for d, m in yer.items()]
        supheli += [{"sutun": c, "baslik": baslik, "deger": d, "adet": m, "neden": "uzak_gelecek"}
                    for d, m in gelecek.items()]
    supheli.sort(key=lambda s: (-s["adet"], s["sutun"], s["deger"]))
    tanima = sonuc.get("tanima")
    if isinstance(tanima, dict):
        for s in tanima.get("sutunlar") or []:
            kart = kartlar.get(s.get("sutun"))
            if kart:
                s.update(kart)

    # örnek satırlar: ilk N + dağıtık (uç değer satırları + baş/orta/son eşit aralık)
    ilk = [{"sira": i + 1, "degerler": _satir_ozeti(satirlar[i], genislik), "toplam_satiri": i in haric}
           for i in range(min(SIHIRBAZ_ILK, n))]
    dagitik = []
    if n > SIHIRBAZ_ILK:
        uc = {i: u for i, u in uc_satir.items() if i not in disla}
        dilim = {(j * (n - 1)) // max(1, SIHIRBAZ_DILIM - 1) for j in range(SIHIRBAZ_DILIM)} | {n - 1}
        dilim = {i for i in dilim if i >= SIHIRBAZ_ILK and i not in disla}
        secim = sorted(uc)[:SIHIRBAZ_DAGITIK]
        secim += sorted(dilim - set(secim))[:SIHIRBAZ_DAGITIK - len(secim)]
        for i in sorted(secim):
            bolge = "bas" if i < n / 3 else ("orta" if i < 2 * n / 3 else "son")
            dagitik.append({"sira": i + 1, "degerler": _satir_ozeti(satirlar[i], genislik), "bolge": bolge,
                            "uc": uc.get(i, [])})

    # toplam: dosyadaki veri satırı · yazılacak kayıt · dip toplam satırı (ayıklanmış ya da tabloda işaretli)
    ayiklanan = [a for a in ((dz or {}).get("ayiklanan") or []) if a.get("tur") in ("toplam", "ara_toplam")] \
        if (dz or {}).get("uygulandi") else []
    adaylar = [{"sira": None, "dosya_satiri": a["satir"] + 1, "metin": a.get("metin") or "", "tur": a["tur"],
                "genel": any(_norm_words(p) in ("genel toplam", "grand total")
                             for p in (a.get("metin") or "").split(" · ")),
                "ayiklandi": True} for a in ayiklanan]
    adaylar += [{"sira": i + 1, "dosya_satiri": None, "metin": h["metin"], "tur": h["tur"], "genel": h["genel"],
                 "ayiklandi": False} for i, h in sorted(haric.items())]
    genel = [a for a in adaylar if a["genel"]]
    duz = [a for a in adaylar if a["tur"] == "toplam"]
    dip = (genel or duz or [None])[-1]
    toplam = {"dosya": n - len(bos) + len(ayiklanan), "yazilacak": n - len(bos) - len(haric),
              "dip_toplam_satiri": dip, "toplam_satiri": len(adaylar)}

    carpim = _carpim_saglamasi(kolonlar, disla, mapping)
    return {"ornek_satirlar": {"ilk": ilk, "dagitik": dagitik},
            "saglama": {"carpim": carpim,
                        "yer_degistirme": _yer_degistirme(kolonlar, kartlar, disla, mapping, carpim, headers),
                        "tarih": {"min": tmin, "max": tmax, "supheli": supheli[:SIHIRBAZ_SUPHELI]},
                        "toplam": toplam,
                        "kur": _kur_saglamasi(kolonlar, disla, mapping)},
            "kayit_karti": _kayit_karti(satirlar, kolonlar, disla, headers, dt, mapping, genislik),
            "sihirbaz_veri_turu": dt}


_ACIKLAMALAR_BASLIGI = ["Kısa başlık", "Tam ad"]


def _disa_aktarim_tam_adlari(y: _Yukleme, sayfa: Optional[str], headers: List[Any]) -> List[Any]:
    """Tur 63-K (DOGRULAMA-63-SON B2): Denk'in KENDİ dışa aktardığı Excel geri yüklenince eşleme önerisi kısa başlıkla
    değil TAM AD ile yapılır — kısa başlık öncesiyle (main) birebir aynı öneri. Kaynak dosyanın "Açıklamalar" sayfası
    (export.aciklamalar_sayfasi: kısa → tam ad); yalnız başlığı BİREBİR bir kısaya eşit sütun çevrilir, bulanık
    eşlemeden önce. Sözlükten (KATALOG_KISA) ters çeviri YAPILMAZ: kısa adlar ERP'nin gerçek başlıklarıyla çakışır
    ("Teslim durumu", "Güncel bakiye", "Tutar") — dışa aktarım dışındaki dosyanın önerisi değişirdi. Yanıttaki `headers`
    dosyadaki gibi kalır (yalnız öneri girdisi). Sayfa yok / biçim farklı / okunamıyor → başlıklar aynen."""
    from app.routers.export import ACIKLAMALAR
    if not sayfa or sayfa == ACIKLAMALAR or ACIKLAMALAR not in (y.sayfalar or []):
        return headers
    try:
        ham = _ham_al(y, ACIKLAMALAR)
    except Exception:                               # ek bilgi: okunamazsa öneri bugünkü gibi dosya başlığıyla
        return headers
    sozluk = _aciklamalar_sozlugu(ham)
    if sozluk is None:
        return headers
    return [sozluk.get(h.strip(), h) if isinstance(h, str) else h for h in headers]


def _aciklamalar_sozlugu(ham) -> Optional[Dict[str, str]]:
    """"Açıklamalar" sayfasının ham satırlarından kısa başlık → tam ad (biçim farklı / boş → None)."""
    if not ham or [str(c or "").strip() for c in list(ham[0])[:2]] != _ACIKLAMALAR_BASLIGI:
        return None
    sozluk: Dict[str, str] = {}
    for r in ham[1:]:
        r = list(r) + [None, None]
        kisa, tam = (str(r[0]).strip() if r[0] is not None else ""), (str(r[1]).strip() if r[1] is not None else "")
        if kisa and tam:
            sozluk.setdefault(kisa, tam)
    return sozluk


def _kaynak_tam_adlari(kaynak, kp: Optional[Dict[str, Any]]) -> Optional[Dict[str, str]]:
    """Tur 65-B: içe aktarma HATTI için aynı sözlük (kısa → tam ad) — eşlenmemiş sütunun SERBEST ALAN adı tam addan
    kurulur (öneri yolu _disa_aktarim_tam_adlari ile aynı kaynak: dosyanın kendi "Açıklamalar" sayfası; sözlükten ters
    çeviri yok). Eşleme değişmez; yalnız importer'ın serbest alan etiketi. Sayfa yok / okunamıyor → None (eski davranış)."""
    from app.routers.export import ACIKLAMALAR
    sayfalar = getattr(kaynak, "sayfalar", None)
    if not callable(sayfalar) or (kp or {}).get("sayfa") == ACIKLAMALAR:
        return None
    try:
        if ACIKLAMALAR not in (sayfalar() or []):
            return None
        return _aciklamalar_sozlugu(kaynak._ham({"sayfa": ACIKLAMALAR})) or None
    except Exception:                               # ek bilgi: okunamazsa serbest alan adı dosya başlığıyla
        return None


def _onizleme_hesapla(y: _Yukleme, sheet: str, otomatik_baslik: bool, header_row: Optional[int],
                      baslik_yok: Optional[bool], izinli, iptal=None) -> Dict[str, Any]:
    """Önizleme sonucu (önbellekten ya da hesaplanır). Anahtar: sayfa + başlık kararı + firma kapsamı + veri izi.
    `iptal` (yalnız ısıtma, T17G): aşamalar arasında True dönerse _IsitmaIptal — sonuç saklanmaz."""
    excel = y.suffix in (".xlsx", ".xls")
    sayfa = (sheet or y.etkin or None) if excel else None
    anahtar = (sayfa, bool(otomatik_baslik), header_row, baslik_yok, None if izinli is None else tuple(sorted(izinli)),
               _veri_izi())
    with y.kilit:
        kilit = y.kilitler.setdefault(anahtar, threading.Lock())
    with kilit:                                     # aynı anahtarı iki iş birden hesaplamaz (ısıtma + istek)
        with y.kilit:
            hazir = y.sonuc.get(anahtar)
        if hazir is not None:
            return hazir
        if otomatik_baslik and header_row is None and baslik_yok is not None:
            # "İlk satır" sorusunda otomatik kararın AYNISI seçildi: okuma birebir aynıdır (başlık kararı, ayıklama,
            # tanıma) — yalnız 'kullanıcı yanıtladı' işareti farklı. Otomatik sonuç varsa yeniden hesaplanmaz.
            with y.kilit:
                oto = y.sonuc.get(anahtar[:3] + (None,) + anahtar[4:])
            if oto is not None and bool((oto.get("dosya") or {}).get("baslik_yok")) == bool(baslik_yok):
                tureme = {**oto, "dosya": {**oto["dosya"], "baslik_secildi": True}}
                with y.kilit:
                    y.sonuc[anahtar] = tureme
                return tureme
        try:
            ham = _ham_al(y, sayfa)
        except KaynakHatasi as e:
            raise HTTPException(400, str(e))
        except Exception as e:                      # Tur 18E3: bozuk dosya (zip değil / eksik kitap) 500 değil 400
            raise HTTPException(400, dosya_okunamadi_metni(e))
        if iptal is not None and iptal():
            raise _IsitmaIptal()
        kaynak = _OnbellekliKaynak(SimpleNamespace(tur="excel" if excel else "csv", ad=y.ad), ham)
        if header_row is None and baslik_yok is None and not otomatik_baslik:     # 16H: bayraksız dış istemci
            baslik_yok = True if _baslik_karari(kaynak, sayfa) is False else None   # başlıklı: bugünkü kesim
        try:
            result, samples, ayr = preview_with_samples(kaynak, {"sayfa": sayfa}, ayrinti=True,
                                                        otomatik_baslik=otomatik_baslik, baslik_satiri_elle=header_row,
                                                        baslik_yok=baslik_yok)
        except KaynakHatasi as e:
            raise HTTPException(400, str(e))
        if iptal is not None and iptal():
            raise _IsitmaIptal()
        result["filename"] = y.ad
        if excel:
            result["sheets"] = y.sayfalar
            result["sheet"] = sayfa
        result["dosya"] = ayr["dosya"]
        basliklar = _disa_aktarim_tam_adlari(y, sayfa, result["headers"]) if excel else result["headers"]
        result.update(_oneriler(basliklar, samples, satirlar=ayr["satirlar"], izinli=izinli,
                                basliksiz=bool((ayr["dosya"] or {}).get("baslik_yok"))))
        if iptal is not None and iptal():
            raise _IsitmaIptal()
        try:                                        # Tur 20A: sihirbaz verisi ek bilgidir; önizlemeyi düşürmez
            result.update(_sihirbaz_verisi(result, ayr["satirlar"], ayr["dosya"]))
        except Exception as e:
            result["sihirbaz_hata"] = f"{type(e).__name__}: {e}"[:300]
        with y.kilit:
            y.sonuc[anahtar] = result
        return result


# T17G: ısıtma (arka plan, ~2-3 sn işlemci) hemen ardından gelen uygulamayla yarışıyordu (tek süreç, GIL). Uygulama
# başlayınca ısıtma DURUR: başlamadan önce kısa gecikmede ve hesap aşamaları arasında uygulama izi denetlenir. Durdurulan
# ısıtma yarım sonuç saklamaz (sonuç yalnız hesap bitince yazılır); o seçenek istenirse istekte hesaplanır (bugünkü yol).
# Uygulamadan sonra veri izi (_veri_izi) değiştiği için ısıtmanın sonucu zaten kullanılamazdı — erteleme değil iptal.
_UYGULAMA = {"nesil": 0, "etkin": 0}
_UYGULAMA_KILIT = threading.Lock()


class _IsitmaIptal(Exception):
    pass


def _uygulama_izi():
    """/apply bağımlılığı: istek süresince 'uygulama sürüyor' işareti (ısıtma bunu görünce durur)."""
    with _UYGULAMA_KILIT:
        _UYGULAMA["nesil"] += 1
        _UYGULAMA["etkin"] += 1
    try:
        yield
    finally:
        with _UYGULAMA_KILIT:
            _UYGULAMA["etkin"] -= 1


def _uygulama_durumu() -> tuple:
    with _UYGULAMA_KILIT:
        return _UYGULAMA["nesil"], _UYGULAMA["etkin"]


def _isit(y: _Yukleme, sheet: str, secenekler: List[bool], izinli) -> None:
    """Büyük dosya: ilk yanıttan SONRA 'İlk satır' sorusunun öteki seçeneği hesaplanır — seçim anında hazırdır
    (otomatik kararın aynısı zaten otomatik sonuçtan türer). T17G: uygulama başlarsa (ya da sürüyorsa) durur."""
    nesil0 = _uygulama_durumu()[0]

    def iptal() -> bool:
        nesil, etkin = _uygulama_durumu()
        return nesil != nesil0 or etkin > 0
    bitis = time.monotonic() + ISITMA_GECIKME_SN
    while True:
        if iptal():
            return
        kalan = bitis - time.monotonic()
        if kalan <= 0:
            break
        time.sleep(min(0.1, kalan))
    for yok in secenekler:
        try:
            _onizleme_hesapla(y, sheet, True, None, yok, izinli, iptal=iptal)
        except Exception:                           # ısıtma ek iştir; hata (ve iptal) kullanıcının isteğinde yeniden söylenir
            return


# 17I: ANALİZ ısıtması — sunucu yeni açılınca ilk Özet ~3,5-4,5 sn, Bulgular ~2,3 sn; içe aktarma uygulamasından
# hemen sonra aynı (veri sürümü değişti, önbellek boş). Özet + Bulgular'ın önbellekli hesapları (risk, özet ek, bulgu
# kuralları; ortak kalem nesnesi) arka planda kurulur. Anahtar kullanıcının ilk isteğiyle AYNI: kısıtsız kapsam
# (yönetici), süzgeçsiz, risk limit 20 — yeni iş parçacığı boş bağlamla (contextvars varsayılanı) başlar. Yarış yok:
# aynı anahtarı isteyen kullanıcı isteği T17D tek-yapım kilidiyle ısıtmanın sonucunu bekler (hesap iki kez yapılmaz).
# 17G iptal deseni: uygulama başlarsa/sürüyorsa, veri sürümü değişirse ya da yeni ısıtma istenirse aşamalar arasında
# durur. Isıtma ek iştir: hatası yutulur, kullanıcı isteği bugünkü yoldan hesaplar. Testte kapalı (conftest).
ANALIZ_ISITMA = True
ANALIZ_ISITMA_BEKLEME_TAVAN_SN = 120               # uygulama bu kadar sürerse ısıtma vazgeçer (sonraki uygulama tetikler)
_ANALIZ_ISIT = {"nesil": 0}
_ANALIZ_ISIT_KILIT = threading.Lock()


def _analiz_isitma_adimlari():
    from app.routers import analiz_ekranlari as ae, analytics as an
    from app.services import bulgular as bul

    def bulgular():
        conn = get_db()
        try:
            bul.hesapla(conn, None, None)          # durumsuz kural hesabı (durum tablosuna yazmaz)
        finally:
            conn.close()
    from app.services import arama
    # Tur 35C: arama dizini en önde (ucuz, ilk arama 1,6 sn soğuktu); sonra analizler
    return (arama.dizin_isit, lambda: an.risk_analysis(None, None, 20, 0), lambda: ae.analiz_ozet_ek(None, None),
            bulgular)


def _analiz_isit(nesil_istek: int, gecikme: float) -> None:
    from app.services.analytics import icgoru

    def eskidi() -> bool:
        with _ANALIZ_ISIT_KILIT:
            return _ANALIZ_ISIT["nesil"] != nesil_istek
    tavan = time.monotonic() + ANALIZ_ISITMA_BEKLEME_TAVAN_SN
    bitis = time.monotonic() + gecikme
    while True:                                    # uygulama sürerken bekle; bittikten `gecikme` sonra başla
        if eskidi() or time.monotonic() > tavan:
            return
        if _uygulama_durumu()[1] > 0:
            bitis = time.monotonic() + gecikme
        elif time.monotonic() >= bitis:
            break
        time.sleep(0.05)
    try:
        uyg0, surum0 = _uygulama_durumu(), icgoru.veri_surumu()
    except Exception:
        return

    def iptal() -> bool:
        return eskidi() or _uygulama_durumu() != uyg0 or icgoru.veri_surumu() != surum0
    for adim in _analiz_isitma_adimlari():
        try:
            if iptal():
                return
            adim()
        except Exception:
            return


def isitma_nesli() -> int:
    """Tur 63-C: ısıtma tetik sayacı — veri değişikliği ara katmanı (main.VeriDegisinceIsit) uç kendisi ısıtmayı
    başlattıysa ikinci kez başlatmasın diye istek öncesi/sonrası karşılaştırır."""
    with _ANALIZ_ISIT_KILIT:
        return _ANALIZ_ISIT["nesil"]


def analiz_isit_baslat(gecikme: float = ISITMA_GECIKME_SN) -> Optional[threading.Thread]:
    """17I: analiz ısıtmasını arka planda başlatır (sunucu açılışı + içe aktarma uygulaması sonrası). Önceki ısıtma
    sürüyorsa bir sonraki aşamada durur (yeni nesil)."""
    if not ANALIZ_ISITMA:
        return None
    with _ANALIZ_ISIT_KILIT:
        _ANALIZ_ISIT["nesil"] += 1
        nesil = _ANALIZ_ISIT["nesil"]
    t = threading.Thread(target=_analiz_isit, args=(nesil, gecikme), name="denk-analiz-isit", daemon=True)
    t.start()
    return t


@router.post("/preview")
async def preview(background: BackgroundTasks, file: Optional[UploadFile] = File(None), sheet: str = Form(""),
                  otomatik_baslik: bool = Form(False), header_row: Optional[int] = Form(None),
                  baslik_yok: Optional[bool] = Form(None), yukleme: Optional[str] = Form(None),
                  user=Depends(iceri_aktar_yetkisi)):
    """Dosyayı okuyup başlıkları + ilk 5 satırı döner (mapping wizard için).
    Çok sayfalı Excel: `sheets` sayfa listesi, `sheet` okunan sayfa (Form `sheet` ile seçilir; her sayfa ayrı tanınır).
    Tur 14D `dosya` (K1): başlık satırı / iki satırlı başlık / ayıklanan toplam-alt bilgi satırları / kontrol toplamı
    ÖNERİSİ + `parametreler` (uygulamaya geri gönderilir: header_row, baslik_satir_sayisi, ayikla_json).
    otomatik_baslik=true: öneri bu önizlemeye uygulanır (`dosya.uygulandi`); false: bugünkü kesim (1. satır başlık).
    header_row (0 tabanlı, Tur 15C "Başlık satırını değiştir"): kullanıcının seçtiği satır başlık olur, ayıklama ona göre
    yeniden hesaplanır ve uygulanır (`dosya.elle` true, `dosya.oneri_satiri` motorun önerisi).
    baslik_yok (Tur 16D "İlk satır: başlık / veri"): true = başlık satırı yok, 1. satır KAYIT, sütunlar 'Sütun 1…N';
    false = başlıklı; boş = otomatik_baslik açıkken K1 kararı (`dosya.baslik_var` false ise başlıksız; null → arayüz
    sorar). Başlıksızda `dosya.parametreler.baslik_yok` true — uygulamaya aynen geri gönderilir.
    Tur 16F: yanıtta `yukleme_belirteci` — aynı dosyanın sonraki önizlemeleri (başlık kararı, sayfa) `file` yerine
    Form `yukleme` ile istenir; dosya yeniden yüklenmez, okunmaz. Belirteç yalnız yükleyen kullanıcıda geçerli,
    süreli (son erişimden 15 dk) ve bellek sınırlı; geçersizse 410 (dosyayı yeniden gönderin). Tanıma büyük dosyada
    tabakalı örnekle (`tanima.ornek`); büyük dosyada 'İlk satır' sorusunun öteki seçeneği yanıt sonrası önceden hesaplanır."""
    if header_row is not None and header_row < 0:
        raise HTTPException(400, "header_row 0 ya da büyük olmalı")
    if header_row is not None and baslik_yok:
        raise HTTPException(400, "Başlık satırı seçimi ile 'ilk satır veri (başlık yok)' birlikte gönderilemez")
    sahip = _sahip(user)
    if file is None:
        if not yukleme:
            raise HTTPException(400, "Dosya ya da yükleme belirteci (yukleme) gönderilmeli")
        y = _ONBELLEK.al(yukleme, sahip)
        if y is None:
            raise HTTPException(410, ONBELLEK_YOK_METNI)
        belirtec: Optional[str] = yukleme
    else:
        suffix = os.path.splitext(file.filename or "")[1].lower()
        if suffix not in IZINLI_UZANTILAR:
            raise HTTPException(400, UZANTI_METNI)
        content = await dosya_oku(file)
        if _parola_korumali(suffix, content):
            raise HTTPException(400, PAROLA_METNI)
        if (zip_red := zip_red_nedeni(suffix, content)):
            raise HTTPException(400, zip_red)
        try:
            y = await run_in_threadpool(_yukleme_kur, file.filename, suffix, content, sahip, sheet)
        except KaynakHatasi as e:                   # 94-G H4: bozuk zip üyesi 500 değil 400
            raise HTTPException(400, str(e))
        belirtec = _ONBELLEK.ekle(y)
        for ham in list(y.ham.values()):            # T17D: açılışta okunan sayfa — ağırlık `_ham_al`daki gibi eklenir
            _ONBELLEK.agirlik_ekle(y, sum(len(r) for r in ham) * HUCRE_BAYT)
    izinli = izinli_firmalar(user)
    # CPU işi olay döngüsünü kilitlemez (16F: büyük dosya okunurken sunucunun diğer istekleri donmasın)
    result = await run_in_threadpool(_onizleme_hesapla, y, sheet, otomatik_baslik, header_row, baslik_yok, izinli)
    prm = (result.get("dosya") or {}).get("parametreler")
    if isinstance(prm, dict):                       # 17E 4d: uygulama belirteçle gelirse bu karar kullanılır
        with y.kilit:
            y.son_karar[result.get("sheet") or None] = dict(prm)
    if (file is not None and belirtec and otomatik_baslik and header_row is None and baslik_yok is None
            and (result.get("total_rows") or 0) >= ISITMA_ESIGI):
        karar = bool((result.get("dosya") or {}).get("baslik_yok"))
        background.add_task(_isit, y, result.get("sheet") or "", [not karar], izinli)
    return {**result, "yukleme_belirteci": belirtec}


@router.delete("/yukleme/{belirtec}")
def yukleme_kaldir(belirtec: str, user=Depends(iceri_aktar_yetkisi)):
    """Tur 18F: içe aktarma sihirbazında dosya kaldırıldı / değiştirildi — önizleme belirteci (yükleme önbelleği) serbest
    bırakılır, dosya baytları ve ham satırlar bellekte beklemez. Yalnız yükleyen kullanıcı kaldırabilir; başkasının ya da
    olmayan / süresi dolmuş belirteç AYNI yanıtı alır (404) — varlık sızdırılmaz. Veri yazmaz."""
    if not _ONBELLEK.cikar(belirtec, _sahip(user)):
        raise HTTPException(404, "Yükleme bulunamadı (kaldırılmış, süresi dolmuş ya da size ait değil)")
    return {"kaldirildi": True}


@router.post("/apply")
async def apply(
    request: Request,
    user=Depends(iceri_aktar_yetkisi),
    file: UploadFile = File(...),
    mapping_json: str = Form(""),
    data_type: str = Form(""),
    header_row: Optional[int] = Form(None),
    skip_rows: int = Form(0),
    mode: str = Form("merge"),
    rates_json: str = Form(""),
    match_key: str = Form("order_no"),
    dry_run: bool = Form(False),
    store_unmapped: bool = Form(True),
    sheet: str = Form(""),
    baslik_satir_sayisi: int = Form(1),
    ayikla_json: str = Form(""),
    sablon_id: Optional[int] = Form(None),
    reddedilen_json: str = Form(""),
    gerekce: str = Form(""),
    baslik_yok: Optional[bool] = Form(None),
    replace_onay: bool = Form(False),
    yukleme: Optional[str] = Form(None),
    _iz=Depends(_uygulama_izi),                     # T17G: uygulama sürerken önizleme ısıtması durur
):
    """
    Mapping ile dosyayı parse edip veritabanına yazar.
    mapping_json: JSON string, örn. '{"order_no": 3, "supplier_name": 8, ...}'
    data_type: 'orders' | 'requisitions' | 'quotes' | 'ledger' (eski 'orders_sa' / 'orders_sd' → 'orders')
    mode: 'merge' (yeni kayıt ekle/güncelle) | 'replace' (mevcut veriyi sil, tümünü yaz)
    rates_json: JSON string, örn. '{"USD": 44.5, "EUR": 52.0}' — kur sütunu eksik satırlar için
    store_unmapped: eşlenmeyen dolu sütunlar serbest alan olarak saklanır (varsayılan true)
    sheet: çok sayfalı Excel'de okunacak sayfa (boş: etkin sayfa)
    Tur 14D (önizlemenin `dosya.parametreler`i geri gönderilir): baslik_satir_sayisi 2 = iki satırlı başlık ·
    ayikla_json '[41, 42]' tabloya girmeyecek toplam/alt bilgi satırları (0 tabanlı ham satır) — yanıtta
    `kontrol_toplami` (kayıtların toplamı ↔ dosyanın toplam satırı; eşit değilse `uyari`) ·
    sablon_id: gerçek uygulamada o profilin imzası (K2) bu dosyanın başlıklarıyla güncellenir ·
    reddedilen_json '{"alan": sütun}' önerilip kullanıcının kabul etmediği eşlemeler (K8 olumsuz). Gerçek uygulamada
    eşlenen başlıklar K8 olumlu olarak öğrenilir; yanıtta `ogrenilen: {olumlu, olumsuz}`.
    Tur 14G K9: yanıtta `kapi` {onceki_run_id, olculer[], uyarilar[{olcu, onceki, simdi, oran, metin}], metin} —
    aynı profilin (sablon_id; yoksa karşılaştırma yok) önceki başarılı yüklemesiyle karşılaştırma + kontrol toplamı.
    Gerçek uygulamada uyarı varken `gerekce` zorunlu (boşsa 400, hiçbir şey yazılmaz); gerekçe yönetim denetimine.
    Tur 17A H3: mode=replace gerçek uygulamada `replace_onay=true` zorunlu (yoksa 400, hiçbir şey başlamaz).
    Gerçek içe aktarmadan sonra ürün kategorileri veriden yeniden hesaplanır (elle atamalar korunur).
    Her çağrı (kuru çalıştırma dahil) yükleme kaydına (import_runs) düşer.
    Tur 16D baslik_yok (ya da header_row = -1): başlık satırı yok — 1. satır KAYIT olarak yazılır; okuma parametresi
    yükleme kaydına girer (yeniden eşleme aynı kesimle okur). Öğrenme (K8) düzen + sütun konumu anahtarıyla, profil
    imzası (K2) sütun sayısı + tip dizisiyle.
    """
    data_type = veri_turu(data_type)          # T16B: eski orders_sa / orders_sd istemcisi → orders
    tumunu_degistir_kapisi(mode, user)                          # Tur 53-P7 Ş2: replace yalnız yönetici
    _replace_onay_denetle(mode, dry_run, replace_onay)          # 17A H3
    if data_type not in DATA_TYPES:
        raise HTTPException(400, f"Geçersiz data_type. Seçenekler: {list(DATA_TYPES)}")
    mapping = _json_param(mapping_json, "mapping_json")
    esleme_denetle(mapping)                             # 18G: negatif sütun → 400, dosya okunmadan
    fallback_rates = _rates(rates_json)
    if header_row is not None and header_row < -1:
        raise HTTPException(400, "header_row -1 (başlık yok) ya da büyük olmalı")
    suffix = os.path.splitext(file.filename or "")[1].lower()
    if suffix not in IZINLI_UZANTILAR:                  # 94-G B3: önizlemedeki uzantı denetimi
        raise HTTPException(400, UZANTI_METNI)
    content = await dosya_oku(file)
    if (zip_red := zip_red_nedeni(suffix, content)):
        raise HTTPException(400, zip_red)
    # Tur 68-A: uygulama (okuma + yazma, 8000 satırda ~8 sn) iş parçacığında — olay döngüsünde çalışınca süresince
    # BÜTÜN kullanıcıların her isteği (index.html dahil) bekliyordu (ölçüm: iç kayıt).
    # Paket uygulaması (import_paket) aynı işlevi zaten iş parçacığında çağırır.
    try:
        return await run_in_threadpool(
            dosya_uygula, request, user, ad=file.filename, content=content, mapping=mapping, data_type=data_type,
            header_row=header_row, skip_rows=skip_rows, mode=mode, fallback_rates=fallback_rates,
            match_key=match_key, dry_run=dry_run, store_unmapped=store_unmapped, sheet=sheet,
            baslik_satir_sayisi=baslik_satir_sayisi, ayikla_json=ayikla_json, sablon_id=sablon_id,
            reddedilen=_json_param(reddedilen_json, "reddedilen_json"), gerekce=gerekce,
            baslik_yok=baslik_yok, yukleme=yukleme)
    except KaynakHatasi as e:                       # 94-G H4: bozuk zip üyesi (ve hat dışı okuma) 500 değil 400
        raise HTTPException(400, str(e))
    except ZIP_UYE_HATALARI as e:                   # kap açılamıyor: önizlemeyle aynı metin
        raise HTTPException(400, dosya_okunamadi_metni(e))


class _HaricKaynak(Kaynak):
    """Tur 21A: paketteki mükerrer satır seçimi (atla / güncelle). `haric` aralıklarındaki ([[baş, son], …], 0 tabanlı
    HAM satır, uçlar dahil) veri satırları BOŞALTILIR — `ayikla` gibi satır numaraları kaymaz, boş satır olarak atlanır —
    ama `Okuma.ayiklanan`a GİRMEZ: kimlik_koru onları "kimlikli satır" diye geri koymasın, kontrol toplamına katılmasın.
    Aralıklar kaynak parametresinde (`kaynak_parametreleri.haric`) yükleme kaydına yazılır: yeniden eşleme aynı
    satırları yine atlar (aksi hâlde yeniden eşleme atlanan mükerreri sessizce yazardı)."""

    def __init__(self, ic, haric):
        self._ic = ic
        self.tur, self.ad = getattr(ic, "tur", ""), getattr(ic, "ad", "")
        self._bas = sorted((int(a), int(b)) for a, b in haric)

    def __getattr__(self, ad):                       # yol, sayfalar … iç kaynaktan
        return getattr(self.__dict__["_ic"], ad)

    def _ham(self, parametreler):
        return self._ic._ham(parametreler)

    def _haric_mi(self, i: int) -> bool:
        import bisect
        j = bisect.bisect_right(self._bas, (i, float("inf"))) - 1
        return j >= 0 and self._bas[j][0] <= i <= self._bas[j][1]

    def oku(self, parametreler=None):
        o = self._ic.oku(parametreler)
        if o.bos:
            return o
        basliklar, veri = o
        ilk = o.ilk_veri_satiri - 1

        def sar():
            for j, r in enumerate(veri):
                yield [None] * len(r) if self._haric_mi(ilk + j) else r
        return Okuma(basliklar, sar(), uyarilar=o.uyarilar, ilk_veri_satiri=o.ilk_veri_satiri,
                     ayiklanan=o.ayiklanan)


def haric_sar(kaynak, kp: Optional[Dict[str, Any]]):
    """Kaynak parametresinde `haric` varsa kaynağı sarar (Tur 21A); yoksa kaynağın kendisi — eski davranış birebir."""
    haric = (kp or {}).get("haric")
    return _HaricKaynak(kaynak, haric) if haric else kaynak


# Tur 68-A denetimi: /apply artık iş parçacığında; iki uygulama aynı anda yazarsa uzun yazma işlemi SQLite bekleme
# tavanını (5 sn) aşıp ikinciyi "database is locked" ile düşürebilir. Uygulamalar sıraya girer (eskiden olay döngüsü
# zaten sıraya sokuyordu); diğer kullanıcıların okuma istekleri beklemez. RLock: paket yolu yeniden girerse kilitlenmez.
_UYGULAMA_KILIDI = threading.RLock()


def dosya_uygula(*a, **k):
    with _UYGULAMA_KILIDI:
        return _dosya_uygula_govde(*a, **k)


def _dosya_uygula_govde(request, user, *, ad: str, content: bytes, mapping: Dict, data_type: str, header_row: Optional[int],
                 skip_rows: int, mode: str, fallback_rates: Dict[str, float], match_key: str, dry_run: bool,
                 store_unmapped: bool, sheet: str, baslik_satir_sayisi: int, ayikla_json: str,
                 sablon_id: Optional[int], reddedilen: Dict, gerekce: str, baslik_yok: Optional[bool],
                 yukleme: Optional[str], esleme_ek: Optional[Dict[str, Any]] = None,
                 denetim_ek: Optional[Dict[str, Any]] = None, haric: Optional[List[List[int]]] = None):
    """/apply'ın dosya gövdesi (Tur 18C: toplu içe aktarma her kaynağı AYNI yoldan uygular — kopya yok). Girdi
    doğrulaması (veri türü, replace onayı, header_row alt sınırı) çağıranda yapılmış olmalı. `esleme_ek` /
    `denetim_ek` yalnız paket işaretini taşır (yükleme kaydı esleme.paket + denetim kaydı); tek dosya akışında boş.
    Tur 21A `haric`: paketin mükerrer seçimiyle atlanacak ham satır aralıkları (yalnız paketten; tek dosyada None)."""
    esleme_denetle(mapping)                             # 18G: negatif sütun → 400 (eskiden kapıda 500)
    kp: Dict[str, Any] = {"sayfa": sheet or None}
    file = SimpleNamespace(filename=ad)
    if header_row is None and baslik_yok is None:        # 16H: başlık bilgisi yok → K1 tespiti (belirsizse 422)
        # 17E 4d: yalnız "başlık var/yok" değil önizlemenin TÜM başlık kararı (başlık satırı, iki satırlı başlık,
        # toplam/alt bilgi ayıklama) — önce yükleme belirtecindeki son önizleme kararı, yoksa aynı K1 kararı.
        karar = _onizleme_karari(yukleme, user, sheet)
        if karar is None:
            with _GeciciDosya(file, content) as k0:
                karar = _k1_karari(k0, sheet)
        baslik_yok = bool(karar.get("baslik_yok"))
        if not baslik_yok:
            header_row = int(karar.get("baslik_satiri") or 0)
            if baslik_satir_sayisi == 1:
                baslik_satir_sayisi = int(karar.get("baslik_satir_sayisi") or 1)
            if not ayikla_json and karar.get("ayikla"):
                ayikla_json = json.dumps(list(karar["ayikla"]))
    header_row = 0 if header_row is None else header_row
    if baslik_yok or header_row == -1:
        baslik_yok, header_row = True, -1
        kp["baslik_yok"] = True
    elif baslik_satir_sayisi == 2:
        kp["baslik_satir_sayisi"] = 2
    ayikla = _json_param(ayikla_json, "ayikla_json") if ayikla_json else []
    if not isinstance(ayikla, list) or not all(isinstance(x, int) and not isinstance(x, bool) for x in ayikla):
        raise HTTPException(400, "ayikla_json tam sayı listesi olmalı")
    if ayikla:
        kp["ayikla"] = sorted(set(ayikla))
    if haric:
        kp["haric"] = [list(a) for a in haric]
    with _GeciciDosya(file, content) as kaynak0:
        kaynak = haric_sar(kaynak0, kp)
        ogrenme: Dict[str, Any] = {"sablon_id": sablon_id, "reddedilen": reddedilen}
        if baslik_yok:
            try:
                bh, bs_ = kaynak.oku(dict(kp, atla=skip_rows))
                imza_ = dosya_svc.basliksiz_imza(list(bs_), len(bh))
                ogrenme.update(imza=imza_, basliklar=dosya_svc.ogrenme_basliklari(imza_, len(bh)))
            except KaynakHatasi:
                pass                        # aynı hatayı hat kendisi verir
        kapi, ek, dek = _kapi_hazirla(kaynak, dict(kp, baslik_satiri=header_row, atla=skip_rows),
                                      data_type=data_type, mapping=mapping, sablon_id=sablon_id, dry_run=dry_run,
                                      gerekce=gerekce, sutun_siniri=True)
        result = _hat(kaynak, data_type=data_type, mapping=mapping, header_row=header_row,
                      skip_rows=skip_rows, mode=mode, fallback_rates=fallback_rates, match_key=match_key,
                      dry_run=dry_run, store_unmapped=store_unmapped, user=user, request=request,
                      kaynak_parametreleri=kp,
                      saklanacak={"yol": kaynak.yol, "ad": kaynak.ad},
                      ogrenme=ogrenme, esleme_ek={**ek, **(esleme_ek or {}), "dosya_karmasi": hashlib.sha256(content).hexdigest()}, denetim_ek={**dek, **(denetim_ek or {})})
        if isinstance(result, dict):
            result["kapi"] = kapi
            if not dry_run and result.get("ok") and esleme_ek is None:
                analiz_isit_baslat()                # 17I: uygulama (bu istek) bitince arka planda (paket: sonda bir kez)
        return result


# ─── Pano (yapıştır) ─────────────────────────────────────────────────────────

class PanoIstek(BaseModel):
    metin: str
    ilk_satir_baslik: Optional[bool] = None          # None: sezgi
    basliklar: Optional[List[str]] = None            # kullanıcının verdiği sütun adları
    binlik_nokta: Optional[bool] = None              # '1.234' belirsizliği: True binlik, False ondalık/metin


class PanoUygula(PanoIstek):
    data_type: str

    @field_validator("data_type")
    @classmethod
    def _eski_tur(cls, v: str) -> str:            # T16B: eski orders_sa / orders_sd → orders
        return veri_turu(v)

    sablon_id: Optional[int] = None                          # Tur 14D K2: profil imzası güncellenir
    reddedilen: Dict[str, Optional[int]] = Field(default_factory=dict)   # K8 olumsuz
    mapping: Dict[str, Optional[int]] = Field(default_factory=dict)
    skip_rows: int = 0
    mode: str = "merge"
    rates: Dict[str, float] = Field(default_factory=dict)
    match_key: str = "order_no"
    dry_run: bool = False
    store_unmapped: bool = True
    gerekce: str = ""                                        # Tur 14G K9: kapı uyarısı varken zorunlu
    replace_onay: bool = False                               # Tur 17A H3: replace gerçek uygulamada zorunlu


def _pano_parametre(req: PanoIstek, sayisal_sutunlar=(), onizleme: bool = False) -> Dict:
    p = {"ilk_satir_baslik": req.ilk_satir_baslik, "basliklar": req.basliklar, "onizleme": onizleme}
    if req.binlik_nokta is True:
        p["binlik_nokta_sutunlari"] = list(sayisal_sutunlar)
    elif req.binlik_nokta is False:
        p["ondalik_nokta_sutunlari"] = list(sayisal_sutunlar)
    return p


def _baslik_zorunlu(req: PanoIstek):
    """Uygulamada ilk satırın başlık olup olmadığı AÇIKÇA gönderilir (önizleme yalnız tahmin döner);
    aksi halde yanlış tahmin ilk veri satırını sessizce düşürebilir."""
    if req.ilk_satir_baslik is None:
        raise HTTPException(422, "ilk_satir_baslik zorunlu (true/false) — önizlemedeki tahmini kullanıcıya "
                                 "onaylatıp gönderin")


def _pano(metin: str, **kw) -> PanoKaynak:
    try:
        return PanoKaynak(metin, **kw)
    except KaynakHatasi as e:
        raise HTTPException(e.durum, str(e))


@pano_router.post("/paste/preview")
def paste_preview(req: PanoIstek, user=Depends(iceri_aktar_yetkisi)):
    """Yapıştırılan metin → başlıklar + ilk 5 satır + eşleme önerisi + tür önerisi (tam kayıt / zenginleştirme).
    Hiçbir şey yazmaz, yükleme kaydı DÜŞMEZ."""
    kaynak = _pano(req.metin)
    params = _pano_parametre(req, onizleme=True)
    try:
        result, samples = preview_with_samples(kaynak, params)
    except KaynakHatasi as e:
        raise HTTPException(e.durum, str(e))
    sezgi = kaynak.baslik_sezgisi()
    result["baslik"] = {"ilk_satir_baslik": (req.ilk_satir_baslik if req.ilk_satir_baslik is not None
                                             else sezgi["ilk_satir_baslik"]),
                        "zorlandi": req.ilk_satir_baslik is not None, "sezgi": sezgi}
    result.update(_oneriler(result["headers"], samples, kaynak, params, izinli=izinli_firmalar(user)))
    # K3 veri türü önerisi yapıştırmada `veri_turu_onerisi` adıyla (buradaki `tur_onerisi` tam kayıt/zenginleştirme)
    result["veri_turu_onerisi"] = result.pop("tur_onerisi", None)
    result["tur_onerisi"] = zen_svc.tur_oner(result["headers"], samples)
    result["kaynak"] = kaynak.bilgi()
    return result


@pano_router.post("/paste/apply")
def paste_apply(req: PanoUygula, request: Request, user=Depends(iceri_aktar_yetkisi)):
    """Tam kayıt yapıştırması — dosya içe aktarmasıyla AYNI hat (_hat): dry_run, kalite, yedek, kategori,
    yükleme kaydı (kaynak_tur='pano')."""
    if req.data_type not in DATA_TYPES:
        raise HTTPException(400, f"Geçersiz data_type. Seçenekler: {list(DATA_TYPES)}")
    tumunu_degistir_kapisi(req.mode, user)                                  # Tur 53-P7 Ş2: replace yalnız yönetici
    _replace_onay_denetle(req.mode, req.dry_run, req.replace_onay)          # 17A H3
    _baslik_zorunlu(req)
    sayisal = sorted({int(v) for k, v in req.mapping.items()
                      if k in NUMERIC_FIELDS and v is not None and not isinstance(v, bool)})
    kaynak = _pano(req.metin)
    params = _pano_parametre(req, sayisal)
    try:                                    # tırnak hatası burada 422 — denetim/yedek BAŞLAMADAN
        belirsiz = [u for u in kaynak.oku(params).uyarilar
                    if u.get("tur") == "binlik" and u["sutun"] in sayisal]
    except KaynakHatasi as e:
        raise HTTPException(e.durum, str(e))
    if belirsiz and req.binlik_nokta is None:
        # Kırmızı çizgi 1: "1.234" tutarı sessizce 1,234 okunmaz — karar istenir
        raise HTTPException(422, {"mesaj": "Sayısal sütunda '1.234' biçimi binlik mi ondalık mı belirsiz; "
                                           "binlik_nokta true (binlik) ya da false (ondalık) gönderin",
                                  "sutunlar": belirsiz})
    kapi, ek, dek = _kapi_hazirla(kaynak, dict(params, atla=req.skip_rows), data_type=req.data_type,
                                  mapping=req.mapping, sablon_id=req.sablon_id, dry_run=req.dry_run,
                                  gerekce=req.gerekce)
    result = _hat(kaynak, data_type=req.data_type, mapping=req.mapping, header_row=0, skip_rows=req.skip_rows,
                  mode=req.mode, fallback_rates=_rates(req.rates), match_key=req.match_key, dry_run=req.dry_run,
                  store_unmapped=req.store_unmapped, user=user, request=request, kaynak_parametreleri=params,
                  saklanacak={"metin": req.metin, "ad": "pano"}, esleme_ek={"binlik_nokta": req.binlik_nokta, **ek},
                  ogrenme={"sablon_id": req.sablon_id, "reddedilen": req.reddedilen}, denetim_ek=dek)
    if isinstance(result, dict):
        result["kapi"] = kapi
        if not req.dry_run and result.get("ok"):
            analiz_isit_baslat()                    # 17I
    return result


# ─── Zenginleştirme ──────────────────────────────────────────────────────────

class SatirKarari(BaseModel):
    satir: int
    alan: Optional[str] = None
    karar: str


class ZenginIstek(PanoIstek):
    anahtar_tur: Optional[str] = None                # urun_kodu | vkn | tedarikci_kodu | siparis_no
    anahtar_sutun: Optional[int] = None
    alanlar: Dict[str, str] = Field(default_factory=dict)   # {"sütun": alan | "serbest" | "atla"}
    oneri_kabul: Union[bool, List[int], None] = None       # yazım farkı önerileri: true | [satır no]
    catismada: Union[str, List[SatirKarari], None] = None  # yeniyi_al | eskiyi_koru | satır listesi


class ZenginUygula(ZenginIstek):
    dry_run: bool = False


def _zengin(req: ZenginIstek, *, commit: bool, onizleme: bool = False):
    kaynak = _pano(req.metin, sayilari_cevir=False)          # anahtar/kod hücresine tip çıkarımı YOK
    catismada = ([k.model_dump() for k in req.catismada]
                 if isinstance(req.catismada, list) else req.catismada)
    conn = get_db()
    conn.isolation_level = None
    try:
        conn.execute("BEGIN")
        try:
            sonuc = zen_svc.calistir(
                conn, kaynak, kaynak_parametreleri=_pano_parametre(req, onizleme=onizleme),
                anahtar_tur=req.anahtar_tur,
                anahtar_sutun=req.anahtar_sutun, alanlar=req.alanlar, catismada=catismada,
                oneri_kabul=req.oneri_kabul, yaz=True, kapsam=True)
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        conn.execute("COMMIT" if commit else "ROLLBACK")
    except KaynakHatasi as e:
        raise HTTPException(e.durum, str(e))
    except zen_svc.ZenginlestirmeHatasi as e:
        raise HTTPException(400, str(e))
    finally:
        conn.close()
    return kaynak, sonuc


@pano_router.post("/enrich/preview")
def enrich_preview(req: ZenginIstek, _=Depends(iceri_aktar_yetkisi)):
    """Zenginleştirme önizlemesi: işlem içinde yazar, kategorileri yeniden hesaplar, kapsamı ölçer ve
    GERİ ALIR. Veri ve yükleme kaydı yazılmaz."""
    _, sonuc = _zengin(req, commit=False, onizleme=True)
    sonuc["dry_run"] = True
    return sonuc


@pano_router.post("/enrich/apply")
def enrich_apply(req: ZenginUygula, request: Request, user=Depends(iceri_aktar_yetkisi)):
    """Zenginleştirmeyi uygular: yedek → yaz → kategori (ürün grubu geldiyse, aynı işlemde) → yükleme kaydı.
    Siparişlerin şema sütunlarına / tutarlara dokunmaz. dry_run: veri yazılmaz, yükleme kaydı yazılır."""
    mode = "satir_bazli" if isinstance(req.catismada, list) else (req.catismada or "varsayilan")
    _baslik_zorunlu(req)
    on = _pano(req.metin, sayilari_cevir=False)
    if on.tirnak_hatasi:                    # biçim hatası denetim/yedek BAŞLAMADAN reddedilir
        raise HTTPException(422, f"Yapıştırma okunamadı: {on.tirnak_hatasi['neden']}")

    def kaydet(sonuc, backup, hata=None):
        try:
            if sonuc is None:
                return yukleme_kaydi_yaz(kaynak_tur="pano", kaynak_ad="pano", data_type="zenginlestirme",
                                         mode=mode, dry_run=req.dry_run, hata=1,
                                         kalite={"istisna": str(hata)[:500]},
                                         yedek_ad=(backup or {}).get("name"), kullanici=_kullanici(user))
            return yukleme_kaydi_yaz(
                kaynak_tur="pano", kaynak_ad="pano", data_type=f"zenginlestirme:{sonuc['anahtar']['hedef']}",
                mode=mode, dry_run=req.dry_run, satir=sonuc["satir"], eklenen=0,
                guncellenen=0 if req.dry_run else sonuc["degisen_kayit"],
                atlanan=(sonuc["eslesmeyen"]["sayi"] + sonuc["belirsiz"]["sayi"] + sonuc["anahtarsiz"]["sayi"]
                         + sonuc["ic_celiski"]["sayi"]),
                hata=len(sonuc["hatalar"]), kalite=zen_svc.kayit_ozeti(sonuc),
                yedek_ad=(backup or {}).get("name"), kullanici=_kullanici(user))
        except Exception:
            return None

    def calis(backup):
        try:
            _, sonuc = _zengin(req, commit=not req.dry_run)
        except HTTPException as e:
            kaydet(None, backup, e.detail)
            raise
        except Exception as e:
            kaydet(None, backup, e)
            raise
        sonuc["dry_run"] = req.dry_run
        sonuc["backup"] = ({"name": backup["name"], "size": backup["size"],
                            "retention_deleted": backup["retention_deleted"]} if backup else None)
        sonuc["import_run_id"] = kaydet(sonuc, backup)
        return sonuc

    if req.dry_run:
        return calis(None)
    # Fail-closed denetim (ice_aktarma ile aynı): kayıt yazılamazsa yedek de zenginleştirme de YOK.
    # detail'e yalnız SAYILAR girer — anahtar/değer (kod, grup adı, VKN) YAZILMAZ.
    with yonetim_denetimi(request, "zenginlestir", user=user, target=req.anahtar_tur or "otomatik",
                          detail={"kaynak_tur": "pano", "catisma_karari": mode}) as kayit:
        try:
            with backup_svc.import_guard():
                try:
                    info = backup_svc.create_backup("zenginlestirme")
                except backup_svc.BackupError as e:
                    kaydet(None, None, f"yedek alınamadı: {e}")
                    raise HTTPException(500, f"Zenginleştirme YAPILMADI — önce alınması gereken yedek alınamadı: {e}")
                kayit.detail["yedek"] = info.get("name")
                sonuc = calis(info)
        except backup_svc.BusyError as e:
            raise HTTPException(409, str(e))
        kayit.target = sonuc["anahtar"]["hedef"]
        kayit.detail |= {
            "anahtar_tur": sonuc["anahtar"]["tur"], "satir": sonuc["satir"], "eslesen": sonuc["eslesen"],
            "eslesmeyen": sonuc["eslesmeyen"]["sayi"], "belirsiz": sonuc["belirsiz"]["sayi"],
            "ic_celiski": sonuc["ic_celiski"]["sayi"], "catisma": sonuc["catisma"]["sayi"],
            "catisma_yeniyi_alan": sonuc["catisma"]["yeniyi_alan"],
            "catisma_eskiyi_koruyan": sonuc["catisma"]["eskiyi_koruyan"],
            "degisen_kayit": sonuc["degisen_kayit"], "hata_sayisi": len(sonuc["hatalar"]),
            "import_run_id": sonuc.get("import_run_id")}
        kayit.ok = True
    return sonuc


router.include_router(pano_router)      # route sınıfı (_BoyutSinirliRoute) korunur


# ─── Yükleme kaydı ───────────────────────────────────────────────────────────

@router.get("/runs")
def runs(sayfa: int = Query(1, ge=1), adet: int = Query(50, ge=1, le=200),
         tur: Optional[str] = Query(None, max_length=64), kullanici: Optional[str] = Query(None, max_length=200),
         baslangic: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$"),
         bitis: Optional[str] = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$"), _=Depends(iceri_aktar_yetkisi)):
    """Yükleme kaydı — en yeni önce, sayfalı. Süzgeç (T11G): tur (data_type), kullanici, baslangic/bitis
    (YYYY-MM-DD, dahil). Her kayıtta `elle_duzeltilecek` (T11G): yeniden eşlemenin temizlemediği ve değeri hâlâ
    duran kayıt sayısı; ayrıntı `temizlenmedi`."""
    out = yukleme_kayitlari(sayfa, adet, tur=tur, kullanici=kullanici, baslangic=baslangic, bitis=bitis)
    ye_svc.kayitlara_temizlenmedi_ekle(out["kayitlar"])
    # Tur 53 R5 ek: adım adım geri alma — "geri alındı" (denetim kaydından, şemasız) ve geri alınabilir TEK yükleme
    # (süzgeçten bağımsız, sunucunun kapısıyla aynı tanım). Ön yüz Geri al düğmesini yalnız o satıra koyar.
    from app.routers import settings_ as _ayar
    conn = get_db()
    try:
        ga = _ayar.geri_alinan_yuklemeler(conn)
        son = _ayar.son_geri_alinabilir(conn, ga)
    finally:
        conn.close()
    for k in out["kayitlar"]:
        k["geri_alindi"] = k.get("id") in ga
    out["son_geri_alinabilir"] = son["id"] if son else None
    return out


class YenidenEsleIstek(BaseModel):
    mapping: Dict[str, Optional[int]]
    dry_run: bool = True                           # varsayılan: yalnız fark (veri yazılmaz)
    binlik_nokta: Optional[bool] = None            # pano: '1.234' kararı (verilmezse saklanan karar)
    gerekce: str = ""                              # 14H: K9 kapı uyarısı varken gerçek uygulamada zorunlu


@router.get("/runs/{run_id}")
def run_detay(run_id: int, ozet: bool = Query(False), _=Depends(iceri_aktar_yetkisi)):
    """Tek yükleme kaydı: özet + esleme (uygulama parametreleri) + dosya_var + yeniden_eslenebilir/engel
    + basliklar (saklanan dosyanın sütun başlıkları; yeniden eşlenemiyorsa null) + kalan_satir (Tur 20-D: damgayı hâlâ
    taşıyan veri satırı). `ozet=true`: saklı dosya okunmaz, basliklar null (paket sonucunun durum sorgusu)."""
    d = ye_svc.run_getir(run_id, ozet=ozet)
    if d is None:
        raise HTTPException(404, "Yükleme kaydı bulunamadı")
    return d


# Tur 36-D2 (DENETIM-36D Ş2): Yükleme çekmecesi "Yeni" / "Yeni tedarikçiler" — SALT-OKUR, şema ve içe aktarma değişmez.
_YENI_TABLO = {   # data_type → (tablo, numara, tarih, tedarikçi sütunu)
    "orders": ("purchase_orders", "order_no", "order_date", "supplier_id"),
    "requisitions": ("requisitions", "req_no", "request_date", None),
    "quotes": ("quotes", "COALESCE(NULLIF(rfq_no, ''), internal_req_no)", "quote_date", "supplier_id"),
    "ledger": ("ledger_balances", "cari_code", "period", "supplier_id"),
}
_TEDARIKCI_TABLOLARI = ("purchase_orders", "quotes", "ledger_balances")
YENI_TANIM = ("Yeni kayıt: bu yüklemenin damgasını taşıyan ve yüklemeden önce var olmayan kayıt (kimliği önceki "
              "yüklemelerin kayıtlarından büyük; yükleme kaydındaki 'eklenen' sayısı kadar, en yeni kimlikler). Yeni "
              "tedarikçi: yeni kayıtlarda geçen ve daha önceki hiçbir kayıtta görülmeyen tedarikçi. Damga son yazana "
              "geçer: sonraki yüklemenin güncellediği yeni kayıt burada görünmez (sayısı `kesik`te).")


def yukleme_yenileri(conn, run_id: int, tur: str, izinli, sayfa: int, boy: int) -> Optional[dict]:
    run = conn.execute("SELECT id, data_type, eklenen, dry_run FROM import_runs WHERE id = ?", (run_id,)).fetchone()
    if run is None:
        return None
    out = {"run_id": run_id, "tur": tur, "tablo": None, "satirlar": [], "toplam": 0, "sayfa": sayfa,
           "sayfa_boyu": boy, "kesik": None, "neden": None, "tanim": YENI_TANIM}
    t = _YENI_TABLO.get(run["data_type"])
    if t is None or run["dry_run"]:
        out["neden"] = "bu yükleme türü kayıt damgası taşımaz — yeni kayıt listesi yok"
        return out
    tablo, no, tarih, ted = t
    out["tablo"] = tablo
    oncesi = conn.execute(f"SELECT MAX(id) FROM {tablo} WHERE import_run_id < ? OR import_run_id IS NULL",
                          (run_id,)).fetchone()[0] or 0
    aday = conn.execute(f"SELECT id FROM {tablo} WHERE import_run_id = ? AND id > ? ORDER BY id DESC",
                        (run_id, oncesi)).fetchall()
    eklenen = run["eklenen"]
    yeni_ids = [r[0] for r in (aday if eklenen is None else aday[:eklenen])]
    if eklenen is not None and len(aday) < eklenen:
        out["kesik"] = (f"bu yüklemede {eklenen} kayıt eklendi; {eklenen - len(aday)} tanesi sonraki bir yüklemede "
                        "güncellendi (damgası değişti) — burada görünmez")
    yeni = set(yeni_ids)
    satirlar = []
    if yeni_ids:
        ph = ",".join("?" * len(yeni_ids))
        ted_sql = f"x.{ted}" if ted else "NULL"
        satirlar = [dict(r) for r in conn.execute(f"""
            SELECT x.id AS kimlik, {no} AS no, {tarih} AS tarih, x.company_id AS firma_id, c.name AS firma,
                   {ted_sql} AS tedarikci_id, s.name AS tedarikci
            FROM {tablo} x LEFT JOIN companies c ON c.id = x.company_id
            LEFT JOIN suppliers s ON s.id = {ted_sql}
            WHERE x.id IN ({ph}) ORDER BY x.id""", yeni_ids)]
    gorunur = [r for r in satirlar if izinli is None or r["firma_id"] in izinli]     # firma kapsamı (seçimden SONRA)
    if tur == "tedarikci":
        if not ted:
            out["neden"] = "bu yükleme türünde tedarikçi alanı yok"
            return out
        # "önceden görülmüş" de firma kapsamında aranır: yetkisiz firmanın kaydı listeyi ne ekleyerek ne düşürerek etkiler
        fk, fp = ("", []) if izinli is None else (
            f" AND company_id IN ({','.join('?' * len(izinli)) or 'NULL'})", sorted(izinli))
        eski = set()
        for tb in _TEDARIKCI_TABLOLARI:
            eski |= {r[0] for r in conn.execute(
                f"SELECT DISTINCT supplier_id FROM {tb} WHERE supplier_id IS NOT NULL AND "
                f"(import_run_id < ? OR import_run_id IS NULL){fk}", [run_id, *fp])}
        # bu yüklemenin güncellediği (yeni olmayan) kayıtların tedarikçisi de önceden görülmüştür
        eski |= {r[0] for r in conn.execute(
            f"SELECT supplier_id, id FROM {tablo} WHERE supplier_id IS NOT NULL AND import_run_id = ?{fk}",
            [run_id, *fp]) if r[1] not in yeni}
        sayi: Dict[int, int] = {}
        ad: Dict[int, Optional[str]] = {}
        for r in gorunur:
            if r["tedarikci_id"] is not None:
                sayi[r["tedarikci_id"]] = sayi.get(r["tedarikci_id"], 0) + 1
                ad[r["tedarikci_id"]] = r["tedarikci"]
        liste = [{"tedarikci_id": s, "ad": ad[s], "kayit": n}
                 for s, n in sorted(sayi.items(), key=lambda kv: (-kv[1], kv[0])) if s not in eski]
        out["satirlar"], out["toplam"] = liste[(sayfa - 1) * boy:sayfa * boy], len(liste)
        return out
    out["satirlar"], out["toplam"] = gorunur[(sayfa - 1) * boy:sayfa * boy], len(gorunur)
    return out


@router.get("/runs/{run_id}/yeniler")
def run_yenileri(run_id: int, tur: Literal["kayit", "tedarikci"] = Query("kayit"), sayfa: int = Query(1, ge=1),
                 sayfa_boyu: int = Query(50, ge=1, le=500), user=Depends(iceri_aktar_yetkisi)):
    """Tur 36-D2: bu yüklemede İLK kez görülen kayıtlar (`tur=kayit`) ya da tedarikçiler (`tur=tedarikci`), sayfalı.
    Yetki: yükleme geçmişiyle aynı (yönetici + iceri_aktar ekranı) ve firma kapsamı (yetkisiz firmanın kaydı/tedarikçisi
    ne listede ne sayıda). Tanım `tanim`da."""
    conn = get_db()
    try:
        d = yukleme_yenileri(conn, run_id, tur, izinli_firmalar(user), sayfa, sayfa_boyu)
    finally:
        conn.close()
    if d is None:
        raise HTTPException(404, "Yükleme kaydı bulunamadı")
    return d


@router.post("/runs/{run_id}/yeniden-esle")
def yeniden_esle(run_id: int, req: YenidenEsleIstek, request: Request, user=Depends(iceri_aktar_yetkisi)):
    """Saklanan dosyayı YENİ eşlemeyle içe aktarma hattından (apply_mapping) yeniden geçirir — birleştirme modu.
    Yalnız bu yüklemenin yazdığı (damgasını taşıyan) satırlar yazılır; sonraki yüklemenin değiştirdiği satıra
    dokunulmaz (`yeniden_esleme.dokunulmayan_satir`), satır eklenmez. Tanınan sütun ve sipariş kalemi bu yüklemenin
    satırında yeniden yazılır; teklif grubu bütünüyle bu yüklemenin ise silinip yeniden yazılır (T11E). Başlık/talep/
    cari/ürün serbest alanı TEMİZLENMEZ — `yeniden_esleme.temizlenmedi` kayıt sayısıyla söyler. Anahtar sütunu
    değişemez (422). Eşzamanlı ikinci yeniden eşleme sırasını bekler, ilki yazdıysa 409 alır.
    dry_run (varsayılan true): alan başına fark (`yeniden_esleme.fark`: degisecek/bosalacak/dolacak), veri yazılmaz.
    Gerçek: önce yedek → uygula → yeni yükleme kaydı (kaynak_tur='yeniden_esleme', onceki_run_id)."""
    # T11E Ş1: hazırlık (sahiplik / 409 kontrolü) içe aktarma kilidinin İÇİNDE ve yeniden eşleme kilidi altında —
    # eşzamanlı iki yeniden eşlemenin ikisi birden kontrolden geçip aynı kayda iki halef bağlayamaz.
    with ye_svc.kilit():
        try:
            with backup_svc.import_guard():
                try:
                    hz = ye_svc.hazirla(run_id, req.mapping, binlik_nokta=req.binlik_nokta)
                except ye_svc.YenidenEslemeHatasi as e:
                    raise HTTPException(e.durum, e.mesaj)
                except KaynakHatasi as e:
                    raise HTTPException(e.durum, str(e))
                hz.kaynak = haric_sar(hz.kaynak, hz.params)     # Tur 21A: paketin atladığı mükerrer yine atlanır
                e = hz.esleme
                # 14H #3: yeniden eşleme de K9 kapısından geçer — önceki = KAYNAK yüklemenin eşlemesiyle aynı dosyanın
                # ölçüleri (profil aranmaz). Uyarı varken gerçek uygulamada gerekçe yoksa 400, yedek/yazma BAŞLAMADAN.
                try:
                    _b, eski_satir = hz.kaynak.oku(hz.params)
                    onceki = {"run_id": run_id, "ts": (hz.run or {}).get("ts"),
                              "olculer": kapi_svc.olculer(list(eski_satir), e.get("mapping") or {})}
                except KaynakHatasi:
                    onceki = None
                kapi, _ek, dek = _kapi_hazirla(hz.kaynak, hz.params, data_type=hz.data_type, mapping=hz.mapping,
                                               sablon_id=e.get("sablon_id"), dry_run=req.dry_run,
                                               gerekce=req.gerekce, onceki=onceki)
                kw = dict(header_row=e.get("baslik_satiri") or 0, skip_rows=e.get("atla") or 0, mode="merge",
                          fallback_rates=e.get("yedek_kurlar") or {}, match_key=e.get("match_key") or "order_no",
                          store_unmapped=e.get("store_unmapped", True), kaynak_parametreleri=hz.params)
                if not req.dry_run and hz.esleme_ayni:
                    # T11G Y2: eşleme aynıysa ÖNCE kuru kontrol — fark yoksa 409 ve yedek ALINMAZ (kayıt da yazılmaz)
                    try:
                        on = apply_mapping(hz.kaynak, hz.data_type, hz.mapping, dry_run=True, run_kaydi=None,
                                           yeniden_esleme=hz.baglam_kur(), **kw)
                    except KaynakHatasi as ke:
                        raise HTTPException(400, str(ke))
                    if (on.get("yeniden_esleme") or {}).get("degisiklik_yok"):
                        raise HTTPException(409, {"mesaj": "Yeni eşleme hiçbir değeri değiştirmiyor — uygulanmadı",
                                                  "degisiklik_yok": True})
                result = _hat(hz.kaynak, data_type=hz.data_type, mapping=hz.mapping, dry_run=req.dry_run,
                              user=user, request=request, yeniden=hz, denetim_ek=dek, **kw)
                if isinstance(result, dict):
                    result["kapi"] = kapi
                return result
        except backup_svc.BusyError as e:
            raise HTTPException(409, str(e))


def _recategorize():
    """Gerçek içe aktarmadan sonra kategori kuralları veriden yeniden uygulanır (elle atamalar ezilmez).
    İçe aktarma zaten yazıldı; kategori adımı düşerse içe aktarma geri alınmaz, hata yanıtta söylenir."""
    conn = get_db()
    try:
        out = cat_svc.apply(conn)
        conn.commit()
        return {"by_source": out["by_source"], "uncategorized": out["uncategorized"],
                "products": out["products"], "products_changed": out["products_changed"],
                "categories_created": out["categories_created"],
                "keywords_warning": out["keywords_warning"]}
    except Exception as e:
        conn.rollback()
        return {"error": f"Kategoriler güncellenemedi (içe aktarma yazıldı): {e}"}
    finally:
        conn.close()


@router.get("/data-types")
def get_data_types(_=Depends(iceri_aktar_yetkisi)):
    """Desteklenen veri türleri ve beklenen alanlar."""
    return DATA_TYPES


# ─── Boş şablon (sade set) ───────────────────────────────────────────────────
# KAPI kararı (iç kayıt): "min. sütun, max. analiz". Şablon yalnız analizin okuduğu
# sütunları yazar; içe aktarma motoru (importer.DATA_TYPES) DEĞİŞMEZ — şablondan çıkarılan bir sütun dökümde varsa
# yine tanınır ve eşlenir. Siparişler tek şablondur (T16B: SA/SD ayrımı yok; ayrım Sipariş Tipi sütunundan).
# Sütun: (alan anahtarı, sınıf) — Z = ZORUNLU · o = opsiyonel · b = bağlantı (opsiyonel, notlu). Başlık metni
# `etiket_turu`nün DATA_TYPES etiketinden okunur (şablon → öneri gidiş-dönüşü tek kaynaktan).
SABLON_BAGLANTI_NOTU = "opsiyonel · yalnız talep/teklif dosyası da yüklenecekse"
SABLONLAR: Dict[str, Dict[str, Any]] = {
    "siparisler": {
        "ad": "Siparişler", "etiket_turu": "orders", "turler": ("orders",),
        "sutunlar": [
            ("order_no", "Z"), ("company_code", "Z"), ("company_name", "o"), ("tesis_kodu", "o"), ("tesis_aciklamasi", "o"), ("supplier_name", "Z"), ("product_name", "Z"),
            ("supplier_vkn", "o"), ("product_code", "o"), ("request_date", "o"), ("order_date", "o"),
            ("approval_date", "o"), ("order_type", "o"), ("quantity", "o"), ("unit", "o"), ("unit_price", "o"), ("currency", "o"),
            ("exchange_rate", "o"), ("amount_excl_tax", "o"), ("payment_method", "o"), ("payment_terms", "o"),
            ("delivery_status", "o"), ("invoice_status", "o"), ("received_qty", "o"), ("stock_entry_date", "o"),
            ("invoice_date", "o"), ("requestor", "o"), ("approval_info", "o"),
            # Tur 13 (şema sözleşmesi §5): kalem düzeyi söz tarihi, fatura ve durum — 27 → 32
            ("termin_tarihi", "o"), ("fatura_tutari", "o"), ("fatura_no", "o"), ("siparis_durumu", "o"),
            ("kapanma_tarihi", "o"),
            ("req_no", "b"), ("rfq_no", "b"), ("internal_req_no", "b"),
        ],
    },
    "talepler": {
        "ad": "Talepler", "etiket_turu": "requisitions", "turler": ("requisitions",),
        "sutunlar": [
            ("req_no", "Z"), ("company_code", "Z"), ("company_name", "o"), ("tesis_kodu", "o"), ("tesis_aciklamasi", "o"), ("product_code", "o"), ("product_name", "o"), ("quantity", "o"),
            ("unit", "o"), ("request_date", "o"), ("requestor", "o"), ("dept", "o"), ("req_type", "o"),
        ],
    },
    "teklifler": {
        "ad": "Teklifler", "etiket_turu": "quotes", "turler": ("quotes",),
        "sutunlar": [
            ("internal_req_no", "Z"), ("company_code", "Z"), ("company_name", "o"), ("tesis_kodu", "o"), ("tesis_aciklamasi", "o"), ("supplier_name", "Z"), ("rfq_no", "o"),
            ("product_name", "o"), ("price", "o"), ("quantity", "o"), ("unit", "o"), ("currency", "o"),
            ("quote_date", "o"),
            # Tur 13 (§5): ürün önce kodla, tedarikçi önce VKN ile bağlanır — 10 → 12
            ("product_code", "o"), ("supplier_vkn", "o"),
        ],
    },
    "borc_alacak": {
        "ad": "Borç-Alacak", "etiket_turu": "ledger", "turler": ("ledger",),
        "sutunlar": [
            ("company_code", "Z"), ("cari_code", "Z"), ("supplier_name", "Z"), ("supplier_vkn", "o"),
            ("debt_tl", "o"), ("credit_tl", "o"), ("balance_tl", "o"),
        ],
    },
}


def sablon_bul(data_type: str) -> Dict[str, Any]:
    """Veri türünün şablonu (eski orders_sa / orders_sd adı da → Siparişler)."""
    data_type = veri_turu(data_type)
    for s in SABLONLAR.values():
        if data_type in s["turler"]:
            return s
    raise KeyError(data_type)


# Açıklama sayfası "ne açar" sütunu: alanın hangi analizi/bağı beslediği (şablona özel anlam varsa önce o).
SABLON_NE_ACAR: Dict[str, str] = {
    "order_no": "siparişin kimliği; aynı numara yeniden yüklenince güncellenir",
    "company_code": "firma ayrımı ve firma yetkisi; tüm analizler firmaya göre süzülür",
    "company_name": "firmanın görünen adı; boşsa firma kodu görünür",
    "tesis_kodu": "tesis ayrımı ve tesis yetkisi; kimlik firma + tesis kodudur, boş kalem atanmamış kalır",
    "tesis_aciklamasi": "tesisin görünen adı; boşsa tesis kodu görünür",
    "supplier_name": "tedarikçi analizleri, yoğunlaşma, tedarikçi karnesi",
    "supplier_vkn": "tedarikçiyi adı farklı yazılsa da tek kişi olarak tanır",
    "product_name": "ürün bazlı harcama ve fiyat analizleri",
    "product_code": "teklif karşılaştırması ve fiyat geçmişinde ürünü eşler",
    "request_date": "talepten onaya geçen süre (süreç analizi)",
    "order_date": ("siparişin açıldığı tarih: talep → sipariş ve sipariş → onay (onay hızı) süreleri; onay tarihi "
                   "boşsa dönem (yıl/ay) analizleri bu tarihle yapılır"),
    "approval_date": "dönem (yıl/ay) analizleri, fiyat geçmişi, teklif penceresi",
    "order_type": "Sipariş Tipi doluysa siparişler tipe göre ayrılır (liste/özet süzgeci ve kırılım)",
    "quantity": "birim fiyat ve miktar analizleri",
    "unit": "aynı birimdeki fiyatların kıyası",
    "unit_price": "fiyat geçmişi, fiyat artışı ve tasarruf",
    "currency": "para birimi kırılımı; TL toplamı için kur çevrimi",
    "exchange_rate": "dövizli tutarın TL karşılığı (yoksa 'kur yok' sayılır)",
    "amount_excl_tax": "harcama toplamları (tüm pano)",
    "payment_method": "ödeme şekli kırılımı",
    "payment_terms": "vade analizi",
    "delivery_status": "teslim durumu ve açık siparişler",
    "invoice_status": "fatura durumu ve faturası gelmeyen siparişler",
    "received_qty": "eksik/fazla teslim analizi",
    "stock_entry_date": "onaydan stok girişine teslim süresi",
    "invoice_date": "onaydan faturaya geçen süre",
    "requestor": "talep eden kırılımı, uyum analizi",
    "approval_info": "onaylayan kırılımı, uyum analizi",
    "req_no": "siparişi talep dosyasındaki talebe bağlar (sipariş detayında talep)",
    "rfq_no": "siparişi teklif dosyasındaki teklif isteğine bağlar",
    "internal_req_no": "siparişi teklif dosyasına bağlar: teklif karşılaştırması, kazanım, tasarruf",
    "dept": "departman kırılımı",
    "req_type": "istek tipi kırılımı",
    "price": "teklif karşılaştırması, en düşük teklif, tasarruf",
    "quote_date": "teklif penceresi (talep no yoksa onaydan önceki teklifler)",
    "cari_code": "cari hesabın kimliği",
    "debt_tl": "tedarikçi borç bakiyesi",
    "credit_tl": "tedarikçi alacak bakiyesi",
    "balance_tl": "tedarikçi net bakiyesi",
    "termin_tarihi": "söz verilen teslim tarihi: zamanında teslim ve gecikme analizleri",
    "fatura_tutari": "sipariş–fatura tutar farkı, faturalanmamış tutar, üçlü eşleşme (kalemin para biriminde)",
    "fatura_no": "mükerrer fatura tespiti (aynı tedarikçi + aynı fatura no)",
    "siparis_durumu": "açık / kapandı / iptal: iptal kalem açık kalem ve gecikme sayılarından çıkar",
    "kapanma_tarihi": "kalemin kapanma ya da iptal tarihi: kapanma süresi",
}
SABLON_NE_ACAR_TUR: Dict[str, Dict[str, str]] = {
    "talepler": {"req_no": "talebin kimliği; siparişin Talep No'su bununla bağlanır. Her satır bir talep kalemidir "
                           "(aynı Talep No'lu satırlar tek talebin kalemleri)",
                 "product_name": "talep kalemi: talep edilen malzeme",
                 "quantity": "talep kalemi miktarı (talep ile sipariş miktarı farkı)",
                 "request_date": "talep tarihi; talep → sipariş süresi",
                 "requestor": "talep eden kırılımı"},
    "teklifler": {"internal_req_no": "teklifi aynı Dahili Sipariş No'lu siparişe bağlar (teklif karşılaştırması)",
                  "rfq_no": "teklif isteği no; siparişin Teklif No'su ile bağlanır",
                  "supplier_name": "teklif veren tedarikçi; kazanan/kaybeden",
                  "quantity": "teklif tutarı (fiyat × miktar)",
                  "product_code": "teklifteki ürünü adı farklı yazılsa da kodla tanır",
                  "supplier_vkn": "teklif veren tedarikçiyi adı farklı yazılsa da VKN ile tanır"},
    "borc_alacak": {"supplier_name": "cari hesabın tedarikçisi",
                    "supplier_vkn": "cari hesabı tedarikçiyle VKN üzerinden eşler"},
}


def sablon_basliklari(data_type: str) -> List[Dict[str, str]]:
    """[{alan, baslik, not, ne_acar}] — şablonun başlık satırı, sırasıyla (not: başlık hücresinin notu)."""
    s = sablon_bul(data_type)
    ad = next(k for k, v in SABLONLAR.items() if v is s)
    alanlar = DATA_TYPES[s["etiket_turu"]]["fields"]
    notlar = {"Z": "ZORUNLU", "o": "opsiyonel", "b": SABLON_BAGLANTI_NOTU}
    ozel = SABLON_NE_ACAR_TUR.get(ad, {})
    return [{"alan": k, "baslik": alanlar[k]["label"], "not": notlar[c],
             "ne_acar": ozel.get(k) or SABLON_NE_ACAR.get(k, "")} for k, c in s["sutunlar"]]


@router.get("/template/{data_type}")
def download_template(data_type: str, _=Depends(iceri_aktar_yetkisi)):
    """Seçili veri türü için sade boş Excel şablonu (yalnız analizin okuduğu sütunlar; eski orders_sa/sd → orders).

    T11B (KAPI): şablonda YALNIZ başlık satırı vardır — veri 2. satırdan başlar. Eskiden 2. satıra yazılan
    "ZORUNLU/opsiyonel" notu veri sayılıyor ve "ZORUNLU" adlı sipariş/firma açıyordu (DENETIM-T11 B3). Zorunluluk artık
    başlık hücresinin biçiminde (kalın + renkli dolgu) ve hücre notunda; ayrıntı İKİNCİ sayfada ("Açıklama"). Veri
    sayfası ilk ve etkin sayfadır (içe aktarma sayfa seçilmezse etkin sayfayı okur)."""
    data_type = veri_turu(data_type)
    if data_type not in DATA_TYPES:
        raise HTTPException(400, f"Geçersiz data_type. Seçenekler: {list(DATA_TYPES)}")
    try:
        sablon = sablon_bul(data_type)
    except KeyError:
        raise HTTPException(400, f"Bu veri türünün boş şablonu yok: {data_type}")
    sutunlar = sablon_basliklari(data_type)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sablon["ad"][:31]

    zorunlu_font  = Font(bold=True, color="FFFFFF", size=11)
    diger_font    = Font(bold=False, color="FFFFFF", size=11)
    header_fill   = PatternFill("solid", fgColor="1E3A5F")
    req_fill      = PatternFill("solid", fgColor="2563EB")
    center_align  = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for col_idx, s in enumerate(sutunlar, start=1):
        zorunlu = s["not"] == "ZORUNLU"
        cell = ws.cell(row=1, column=col_idx, value=s["baslik"])
        cell.font   = zorunlu_font if zorunlu else diger_font
        cell.fill   = req_fill if zorunlu else header_fill
        cell.alignment = center_align
        not_metni = "ZORUNLU" if zorunlu else ("yalnız talep/teklif dosyası da yüklenecekse"
                                                if s["not"] == SABLON_BAGLANTI_NOTU else "opsiyonel")
        cell.comment = Comment(not_metni, "Denk")
        ws.column_dimensions[cell.column_letter].width = max(len(s["baslik"]) + 4, 16)

    ws.row_dimensions[1].height = 28
    ws.freeze_panes = "A2"

    # İkinci sayfa: sütun · zorunlu mu · ne açar (içe aktarma bu sayfayı OKUMAZ — etkin sayfa veri sayfasıdır)
    ac = wb.create_sheet("Açıklama")
    for col_idx, b in enumerate(("Sütun", "Zorunlu mu", "Ne açar"), start=1):
        c = ac.cell(row=1, column=col_idx, value=b)
        c.font, c.fill, c.alignment = zorunlu_font, header_fill, center_align
    for row_idx, s in enumerate(sutunlar, start=2):
        zorunlu = s["not"] == "ZORUNLU"
        ac.cell(row=row_idx, column=1, value=s["baslik"]).font = Font(bold=zorunlu)
        ac.cell(row=row_idx, column=2, value="ZORUNLU" if zorunlu else (
            "opsiyonel — yalnız talep/teklif dosyası da yüklenecekse" if s["not"] == SABLON_BAGLANTI_NOTU
            else "opsiyonel")).font = Font(bold=zorunlu, color="2563EB" if zorunlu else "444444")
        ac.cell(row=row_idx, column=3, value=s["ne_acar"])
    ac.column_dimensions["A"].width = 26
    ac.column_dimensions["B"].width = 34
    ac.column_dimensions["C"].width = 80
    ac.freeze_panes = "A2"
    wb.active = 0

    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)

    # Türkçe ad (filename*) + ASCII yedek (eski istemci): "Boş şablon - Siparişler.xlsx" / "bos-sablon-siparisler.xlsx"
    ascii_ad = next(k for k, v in SABLONLAR.items() if v is sablon).replace("_", "-")
    filename = f"Boş şablon - {sablon['ad']}.xlsx"
    return StreamingResponse(
        bio,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition":
                 f"attachment; filename=\"bos-sablon-{ascii_ad}.xlsx\"; filename*=UTF-8''{quote(filename)}"},
    )


# ─── Öğrenilen başlıklar (Tur 14D K8; arayüz: Ayarlar › Öğrenilen başlıklar, 14G) ─────────────────────────────

@router.get("/ogrenilen")
def ogrenilen_listele(_=Depends(iceri_aktar_yetkisi)):
    """Öğrenilen başlık → alan kayıtları (olumlu 1 = onaylandı, 0 = reddedildi / o alana önerilmez)."""
    conn = get_db()
    try:
        return {"kayitlar": ogrenme_svc.listele(conn)}
    finally:
        conn.close()


@router.delete("/ogrenilen/{kayit_id}")
def ogrenilen_sil(kayit_id: int, request: Request, user=Depends(iceri_aktar_yetkisi)):
    """Yanlış öğrenilen kaydı siler (sonraki önizlemede tanıma bu başlığı yeniden sözlük/içerikle değerlendirir)."""
    with yonetim_denetimi(request, "ogrenilen_sil", user=user, target=kayit_id):
        conn = get_db()
        try:
            if not ogrenme_svc.sil(conn, kayit_id):
                raise HTTPException(404, "Kayıt bulunamadı")
            conn.commit()
        finally:
            conn.close()
    return {"ok": True}
