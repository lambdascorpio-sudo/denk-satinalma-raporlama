"""
Denk Satınalma Raporlama — FastAPI uygulaması giriş noktası.
Çalıştır: start.bat (yayın profiline göre adres seçer) ya da
          uvicorn app.main:app --host 127.0.0.1 --port 9000 --no-proxy-headers
Yayın profili (yerel / ozel-ag / internet): app/config.py, kurulum: docs/YAYIN.md
"""
import logging
import mimetypes
import os
from contextlib import asynccontextmanager
from typing import Optional
from urllib.parse import urlsplit
from fastapi import FastAPI, Depends, HTTPException, Request
from pydantic import BaseModel
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.gzip import GZipResponder
from starlette.middleware.trustedhost import TrustedHostMiddleware
from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware

from app import config
from app import surum as surum_m
from app.database import init_db
from app.auth import (get_current_user, firma_kapsami, ekran_kapisi, EkranKapali, OnizlemeSaltOkunur,
                      SCOPE_VERI_YETKISI, VERI_YETKISI_BASLIGI)
from app.filters import alan_suzgec_kapsami, secim_kapsami
from app.routers import orders, suppliers, analytics, import_, settings_, auth, quotes, export, categories, capabilities, products, icgoru
from app.routers import filters as filters_r, views
from app.routers import analiz_ekranlari
from app.routers import import_paket
from app.routers import raporlar
from app.routers import bulgular as bulgular_r
from app.routers import karsilastir, secim, listeler
from app.routers import veri_duzeltme
from app.routers import talepler as talepler_r
from app.routers import tablolar as tablolar_r
from app.routers import ekip as ekip_r
from app.routers import yetki_profilleri
from app.routers import yonetici as yonetici_r
from app.routers import ara as ara_r
from app.routers import acik_siparisler as acik_siparisler_r
from app.routers import ayarlar as ayarlar_r
from app.routers import kurulum as kurulum_r

HERE = os.path.dirname(os.path.abspath(__file__))


def _pano_ozet_tetikle() -> None:
    """Tur 80 (madde 9): `pano_ozet.json` arka planda yenilenir. Testte analiz ısıtmasıyla aynı bayrakla kapalı. Hatası çağıranı düşürmez."""
    if not import_.ANALIZ_ISITMA:
        return
    try:
        from app.services import pano_ozet
        pano_ozet.tetikle()
    except Exception:
        logging.getLogger("denk.pano_ozet").exception("pano_ozet tetiklenemedi")


@asynccontextmanager
async def lifespan(app):
    ayar = config.reload()
    init_db(program_acilisi=True)       # Tur 94-B: sürüm değiştiyse göçten önce yedek
    # internet profilinde şart eksikse BaslatmaHatasi → uvicorn "startup failed" ile çıkar
    config.internet_sartlarini_zorla(ayar)
    if ayar.bagla_uyarisi:
        logging.getLogger("denk.yayin").warning(ayar.bagla_uyarisi)
    import_.analiz_isit_baslat()        # 17I: ilk Özet/Bulgular soğuk başlamasın (arka plan, istekle yarışmaz)
    _pano_ozet_tetikle()                # Tur 80: açılışta bir kez
    # Raporlar 3/3: zamanlanmış raporlar (uygulama açıkken; kaçırılan vade açılışta bir kez) → "Gelen raporlar"
    from app.services import rapor_paylasim
    rapor_paylasim.baslat()
    yield
    rapor_paylasim.durdur()


app = FastAPI(title=surum_m.URUN_ADI, version=surum_m.SURUM, docs_url="/api/docs", lifespan=lifespan)


# ─── Güvenlik başlıkları + profile bağlı katmanlar ───────────────────────────
# Tek CSP (Tur 4 M4, 2026-09-26): eski arayüz (static/) emekli ve silindi → onun istediği 'unsafe-inline',
# unpkg (lucide) ve Google Fonts istisnaları kalktı. Yeni arayüz (/app, Vite derlemesi) satır içi betik/stil
# etiketi ve dış kaynak kullanmaz; yazı tipleri yerel paketten (@fontsource; küçük alt kümeleri Vite CSS'e
# data:font/woff olarak gömer → font-src data: ŞART). React `style={{..}}` prop'u
# CSSOM ile yazıldığı için style-src'ye takılmaz (canlı Playwright taraması: iç kayıt).
# Servis çalışanı /app/sw.js ve manifest /app/manifest.webmanifest aynı kökten → worker-src/manifest-src 'self'.
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self' data:; "
       "img-src 'self' data:; connect-src 'self'; worker-src 'self'; manifest-src 'self'; "
       "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
HSTS = "max-age=31536000"
DOCS_YOLLARI = ("/api/docs", "/openapi.json", "/redoc")


def guvenlik_basliklari(ayar: config.Yayin) -> list:
    h = [("X-Content-Type-Options", "nosniff"),
         ("Referrer-Policy", "same-origin"),
         ("X-Frame-Options", "DENY"),
         ("Content-Security-Policy", CSP)]
    if ayar.hsts:
        h.append(("Strict-Transport-Security", HSTS))
    return h


class YayinKatmani:
    """Saf ASGI ara katman: her HTTP yanıtına güvenlik başlıkları; `internet` profilinde ayrıca
    X-Forwarded-* yalnız güvenilen vekilden (ProxyHeadersMiddleware), Host yalnız izinli alan
    adlarından (TrustedHostMiddleware) ve /api/docs + /openapi.json kapalı. Profil süreç başında
    okunur (config.current); zincir profil başına bir kez kurulur."""

    def __init__(self, app):
        self.app = app
        self._zincir = {}
        self._uyarildi = False

    def _ic(self, ayar: config.Yayin):
        if ayar.profil != "internet":
            return self.app
        z = self._zincir.get(ayar)
        if z is None:
            z = TrustedHostMiddleware(self.app, allowed_hosts=list(ayar.izinli_alanlar) or ["-"],
                                      www_redirect=False)
            z = ProxyHeadersMiddleware(z, trusted_hosts=list(ayar.guvenilen_vekil) or [])
            self._zincir = {ayar: z}
        return z

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        ayar = config.current()
        path = scope.get("path", "")
        basliklar = guvenlik_basliklari(ayar)
        # İstemci IP'si sunucu ayarına BAĞLI OLMASIN: çıplak `uvicorn app.main:app` (proxy başlıkları
        # açık) X-Forwarded-For'u uygulamadan ÖNCE scope["client"]'a (port=0 ile) yazar ve gerçek soket
        # adresi kaybolur. Bu iz görülürse istek "güvenilmeyen" işaretlenir → auth.istemci_ip ortak kova.
        # Bizim ProxyHeadersMiddleware'imiz (yalnız internet + güvenilen vekil) bu işaretten SONRA çalışır.
        ham = scope.get("client")
        if ham and ham[1] == 0 and any(k == b"x-forwarded-for" for k, _ in scope.get("headers", ())):
            scope["denk.dis_vekil_yazdi"] = True
            if not self._uyarildi:
                self._uyarildi = True
                logging.getLogger("denk.yayin").warning(
                    "Sunucu X-Forwarded-For başlığını kendisi uyguluyor (uvicorn --no-proxy-headers "
                    "olmadan çalışıyor). Giriş kilidi bu isteklerde ortak kova kullanır; start.bat ile başlatın.")

        async def gonder(message):
            if message["type"] == "http.response.start":
                h = MutableHeaders(scope=message)
                for k, v in basliklar:
                    h[k] = v
                # Sütun bazlı veri yetkisi (Tur 5 F takip): kural varken HER veri yanıtı (dosya dahil) gizli kayıt
                # türlerini söyler — auth.firma_kapsami scope'a koyar (sessiz boşluk yasak)
                vy = scope.get(SCOPE_VERI_YETKISI)
                if vy:
                    h[VERI_YETKISI_BASLIGI] = vy
            await send(message)

        if ayar.docs_kapali and any(path == d or path.startswith(d + "/") for d in DOCS_YOLLARI):
            return await JSONResponse({"detail": "Not Found"}, status_code=404)(scope, receive, gonder)
        await self._ic(ayar)(scope, receive, gonder)


def _koken_ayni(origin: str, host: str) -> bool:
    """Origin (şema://ad[:kapı]) ile Host (ad[:kapı]) aynı makine+kapı mı. Kapı yazılmamışsa Origin şemasının
    varsayılanı (http 80, https 443) — TLS sonlandıran vekil arkasında Origin https, Host kapısız olabilir."""
    try:
        o = urlsplit(origin.strip())
        if o.scheme not in ("http", "https") or not o.hostname:
            return False
        varsayilan = 443 if o.scheme == "https" else 80
        h = urlsplit("//" + (host or "").strip())
        if not h.hostname:
            return False
        return o.hostname == h.hostname and (o.port or varsayilan) == (h.port or varsayilan)
    except ValueError:
        return False


class KokenKatmani:
    """Tur 94-G A1 — CSRF: durum değiştiren istek (POST/PUT/PATCH/DELETE) başka kökenden gelirse 403.
    `Origin` varsa Host ile aynı köken olmalı ("null" dahil uyuşmayan her değer red); `Origin` yoksa
    `Sec-Fetch-Site` cross-site/same-site ise red; ikisi de yoksa (tarayıcı dışı istemci) geçer. Host'a göre
    karşılaştırılır: IP ile, bilgisayar adıyla ya da alan adıyla açılan /app aynı kökenden istek atar.
    YayinKatmani'nın İÇİNDE: internet profilinde Host önce izinli alanlarla sınanır, 403 yanıtı güvenlik başlığı alır."""

    YAZMA = frozenset({"POST", "PUT", "PATCH", "DELETE"})

    def __init__(self, app):
        self.app = app

    @staticmethod
    def reddet_mi(scope) -> bool:
        h = Headers(scope=scope)
        origin = h.get("origin")
        if origin is not None:
            return not _koken_ayni(origin, h.get("host") or "")
        return (h.get("sec-fetch-site") or "").strip().lower() in ("cross-site", "same-site")

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope.get("method", "GET").upper() in self.YAZMA and self.reddet_mi(scope):
            return await JSONResponse({"detail": "İstek başka bir siteden geldi; reddedildi."},
                                      status_code=403)(scope, receive, send)
        await self.app(scope, receive, send)


app.add_middleware(KokenKatmani)
app.add_middleware(YayinKatmani)


class VeriDegisinceIsit:
    """Tur 63-C: iş verisini değiştiren HER yazma isteğinden sonra (veri düzeltme, kayıt düzenleme, ayar, silme…;
    içe aktarma uçları kendisi ısıtır) analiz önbelleği arka planda yeniden ısıtılır — önbellek boşken ilk açılışı (Bulgular 60 bin satırda
    ~8 sn) kullanıcı beklemez. Ölçüt uç listesi DEĞİL veri sürümüdür: istek öncesi/sonrası `veri_surumu()` farklıysa
    (veri dışı yazımlar — oturum, denetim, görünüm, bulgu durumu… — sürümü taşıdığı için tetiklemez). Isıtma
    `import_.analiz_isit_baslat`: arka plan iş parçacığı, yeni tetik eskisini aşamalar arasında durdurur; hesaplar
    içgörü önbelleğinde tek yapım (aynı anahtarı isteyen kullanıcı aynı hesabı bekler, ikinci kez başlatmaz).
    Tur 80: aynı ölçüt `pano_ozet.json`u da yeniler. Isıtmadan farkı içe aktarma uçlarını da kapsar: kuru çalıştırma ve önizleme
    veri sürümünü taşımaz; yeniden eşleme, zenginleştirme, paket ve geri alma tek istek = en fazla bir tetik."""

    OKUMA = frozenset({"GET", "HEAD", "OPTIONS"})
    # İçe aktarma uçları ısıtmayı KENDİSİ yönetir (gerçek uygulama bitince; kuru çalıştırma ve önizleme ısıtmaz —
    # uygulama hemen arkasından gelir, arka plan hesabı onunla yarışmasın: 17G/17I).
    KENDI_ISITAN = ("/api/import",)

    def __init__(self, app):
        self.app = app

    @staticmethod
    def _surum():
        try:
            from app.services.analytics.icgoru import veri_surumu
            return veri_surumu()
        except Exception:
            return None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method", "GET") in self.OKUMA:
            return await self.app(scope, receive, send)
        kendi_isitan = scope.get("path", "").startswith(self.KENDI_ISITAN)
        once, nesil = self._surum(), import_.isitma_nesli()
        try:
            await self.app(scope, receive, send)
        finally:
            sonra = self._surum()
            degisti = once is not None and sonra is not None and sonra != once
            if degisti:
                _pano_ozet_tetikle()
            # uç kendisi ısıtmayı başlattıysa (içe aktarma, silme, geri dönüş — nesil arttı) ikinci kez başlatılmaz
            if degisti and not kendi_isitan and import_.isitma_nesli() == nesil:
                try:
                    import_.analiz_isit_baslat()
                except Exception:
                    logging.getLogger("denk.isitma").exception("Veri değişikliği sonrası ısıtma başlatılamadı")


app.add_middleware(VeriDegisinceIsit)


# ─── Yanıt sıkıştırma (Tur 68-A) ─────────────────────────────────────────────
# Yerel ağdan bağlanan PC'lerde gecikmenin ana kalemi aktarım: tek JS paketi 2,1 MB, Tedarikçiler listesi (karne)
# 2 MB JSON — ikisi de sıkıştırmasız gidiyordu (ölçüm: iç kayıt). JSON/JS/CSS/HTML gzip ile
# ~%70–90 küçülür. EN DIŞ katman: güvenlik başlıkları (YayinKatmani) ve docs 404'ü dahil her yanıtı görür; ısıtma
# tetikleyicisi (VeriDegisinceIsit) etkilenmez — gövdeye dokunmaz. Zaten sıkışık türler (xlsx/zip/görüntü/yazı tipi)
# ve kısmi yanıt (206, Range) dokunulmadan geçer; 1 KB altı sıkıştırılmaz (kazanç başlık maliyetinden az).
# Düzey 6: 9'a göre ~%2 büyük, ~3× hızlı (sıkıştırma olay döngüsünde çalışır). Starlette GZipResponder'ın
# `content_encoding_set` geçiş yolunu kullanır — fastapi 0.115.x / starlette 0.41 ile sabit (requirements.txt).
SIKISMAZ_TURLER = ("application/vnd.openxmlformats", "application/vnd.ms-excel", "application/zip",
                   "application/x-zip", "application/gzip", "application/octet-stream", "application/pdf",
                   "image/png", "image/jpeg", "image/gif", "image/webp", "font/", "application/font",
                   "text/event-stream")
SIKISTIRMA_ESIGI = 1024
mimetypes.add_type("font/woff2", ".woff2")      # Windows kayıt defterinde yok → text/plain gidiyordu
mimetypes.add_type("font/woff", ".woff")


class _SeciciGZip(GZipResponder):
    async def send_with_gzip(self, message):
        if message["type"] == "http.response.start":
            tur = Headers(raw=message["headers"]).get("content-type", "").lower()
            if message.get("status") == 206 or tur.startswith(SIKISMAZ_TURLER):
                self.initial_message = message
                self.content_encoding_set = True    # olduğu gibi geçir
                return
        await super().send_with_gzip(message)


class SikistirmaKatmani:
    def __init__(self, app, minimum_size: int = SIKISTIRMA_ESIGI, compresslevel: int = 6):
        self.app = app
        self.minimum_size = minimum_size
        self.compresslevel = compresslevel

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and "gzip" in Headers(scope=scope).get("accept-encoding", ""):
            return await _SeciciGZip(self.app, self.minimum_size, self.compresslevel)(scope, receive, send)
        await self.app(scope, receive, send)


app.add_middleware(SikistirmaKatmani)


# Tur 32-A: ekran kapısı ve önizleme ayrımlı 403 — arayüz "ekran kapalı" sayfasını / önizleme şeridini gövdeden ayırır
@app.exception_handler(EkranKapali)
async def _ekran_kapali(request: Request, exc: EkranKapali):
    # Tur 36-E2: Yönetici Göstergeleri uçlarında reddedilen erişim de denetim kaydına (gövde aynı kalır);
    # DOGRULAMA-60A Ş1: Yönetici ekranına bağlı Excel uçlarının reddi de (yonetici_r.red_kaydedilir)
    if yonetici_r.red_kaydedilir(request.url.path):
        await run_in_threadpool(yonetici_r.red_kaydi, request, exc.gereken)
    return JSONResponse({"detail": exc.detail, "ekran_kapali": True, "gereken_ekranlar": exc.gereken}, status_code=403)


@app.exception_handler(OnizlemeSaltOkunur)
async def _onizleme_salt_okunur(request: Request, exc: OnizlemeSaltOkunur):
    return JSONResponse({"detail": exc.detail, "onizleme": True}, status_code=403)

# ─── API Router'lar ───────────────────────────────────────────────────────────
# Auth: giriş/çıkış korumasız, kullanıcı yönetimi auth.py içinde korumalı
app.include_router(auth.router,       prefix="/api/auth",      tags=["auth"])
# Tur 46-A: kullanıcı düzenleyicisinin satınalmacı adı listesi (GET /api/users/satinalmaci-adlari) — require_admin
app.include_router(auth.users_router, prefix="/api/users",     tags=["auth"])
# Tur 32-A: yetki profilleri (Mesaj 22) — yönetim uçları require_admin; sözleşme docs/YETKI-API.md
app.include_router(yetki_profilleri.router, prefix="/api/auth", tags=["auth"])
# Tur 94-C: ilk açılış kurulumu (oturumsuz, yalnız yerel istek) + örnek veri (require_admin)
app.include_router(kurulum_r.router, prefix="/api/auth", tags=["auth"])

# Diğer tüm router'lar: oturum zorunlu + firma bazlı yetki (izinsiz company_id → 403; veri bağlantısı
# yalnız izinli firmaları görür — auth.firma_kapsami). Yeni veri router'ı BU listeyle eklenir.
# alan_suzgec_kapsami firma_kapsami'ndan SONRA: ?f= süzgeci yetkili kapsamda doğrulanır (Tur 5 D)
# Tur 32-A: ekran_kapisi firma kapısından ÖNCE — kapalı ekranın ucu 403 ekran_kapali (kapsam-dışı kayıt 404 ayrı)
_auth = [Depends(get_current_user), Depends(ekran_kapisi), Depends(firma_kapsami), Depends(alan_suzgec_kapsami)]
# Tur 14B seçim kapsamı (?secim=tedarikci:1|2 — yalnız daraltır). YALNIZ önbelleksiz hesaplı router'larda: önbellekli
# hesaplar (Bulgular, içgörü) anahtarlarında seçim taşımaz → bu bağımlılık onlara EKLENMEZ (filters.po_filter notu).
_auth_secim = _auth + [Depends(secim_kapsami)]
app.include_router(orders.router,     prefix="/api/orders",    tags=["orders"],    dependencies=_auth_secim)
app.include_router(suppliers.router,  prefix="/api/suppliers", tags=["suppliers"], dependencies=_auth_secim)
app.include_router(analytics.router,  prefix="/api/analytics", tags=["analytics"], dependencies=_auth_secim)
app.include_router(import_.router,    prefix="/api/import",    tags=["import"],    dependencies=_auth)
# Tur 18C: toplu içe aktarma (yükleme paketi) — aynı önek ve kapı
app.include_router(import_paket.router, prefix="/api/import", tags=["import"], dependencies=_auth)
app.include_router(settings_.router,  prefix="/api/settings",  tags=["settings"],  dependencies=_auth)
app.include_router(quotes.router,     prefix="/api/quotes",    tags=["quotes"],    dependencies=_auth)
# Dışa aktarma: her indirme denetim kaydına düşer (export._xlsx: kim, hangi liste, filtre anahtarları, satır)
app.include_router(export.router,     prefix="/api/export",    tags=["export"],    dependencies=_auth_secim)
app.include_router(categories.router, prefix="/api/categories", tags=["categories"], dependencies=_auth)
app.include_router(capabilities.router, prefix="/api/capabilities", tags=["capabilities"], dependencies=_auth)
app.include_router(products.router,   prefix="/api/products",  tags=["products"],  dependencies=_auth_secim)
app.include_router(icgoru.router,     prefix="/api/icgoru",    tags=["icgoru"],    dependencies=_auth)
# Gelişmiş süzgeç (alan/değer/sayı) ve kayıtlı görünümler (Tur 5 D)
app.include_router(filters_r.router,  prefix="/api/filters",   tags=["filters"],   dependencies=_auth)
app.include_router(views.router,      prefix="/api/views",     tags=["views"],     dependencies=_auth)
# Analizler merkezi ekranları (Tur 5 E2a): Fiyat · Tedarikçi portföyü · Nakit ve vade
app.include_router(analiz_ekranlari.router, prefix="/api/analiz", tags=["analiz"], dependencies=_auth_secim)
# Rapor motoru + kayıtlı raporlar (Tur 5 D3b): tanım → beyaz liste → parametreli SQL; alıcının yetkisiyle çalışır
app.include_router(raporlar.router, prefix="/api/raporlar", tags=["raporlar"], dependencies=_auth)
# Tur 5 Dalga 3: Bulgular — okuma yetkiyle süzülür (_auth), durum değiştirme yalnız yönetici (uçta require_admin)
app.include_router(bulgular_r.router, prefix="/api/bulgular", tags=["bulgular"], dependencies=_auth)
# Tur 14B (Mesaj 12): Karşılaştır · seçim kapsamı (Toplu analiz) · kayıtlı listeler (kişisel)
app.include_router(karsilastir.router, prefix="/api/karsilastir", tags=["karsilastir"], dependencies=_auth)
app.include_router(secim.router, prefix="/api/secim", tags=["secim"], dependencies=_auth)
app.include_router(listeler.router, prefix="/api/listeler", tags=["listeler"], dependencies=_auth)
# Tur 14E (Mesaj 12 R4): Veri düzeltme merkezi — yalnız yönetici (uçta require_admin)
app.include_router(veri_duzeltme.router, prefix="/api/veri-duzeltme", tags=["veri-duzeltme"], dependencies=_auth)
# Tur 31-A: Ekip / kişi KPI (Mesaj 21) — sözleşme docs/EKIP-API.md; ortak süzgeç + seçim + firma kapsamı
app.include_router(ekip_r.router, prefix="/api/ekip", tags=["ekip"], dependencies=_auth_secim)
# Tur 36-E: Yönetici Göstergeleri (Mesaj 26) — ekran anahtarı `yonetici` (varsayılan gizli); her erişim denetim kaydına
app.include_router(yonetici_r.router, prefix="/api/yonetici", tags=["yonetici"], dependencies=_auth)
# Tur 33-A: kapsamlı arama (Ara ekranı, Ctrl K) — sonuçlar tür bazında ekran kapısıyla süzülür (app/services/arama.py)
app.include_router(ara_r.router, prefix="/api/ara", tags=["ara"], dependencies=_auth)
# Tur 36-B: talep çekmecesi (kayıt çekmecesi zinciri; firma + sütun kuralı gölge görünümden)
app.include_router(talepler_r.router, prefix="/api/talepler", tags=["talepler"], dependencies=_auth)
# Mesaj 30: tablo sütun kataloğu / değer listesi / tablo görünümü varsayılanı (ekran kapısı tablo başına uçta)
app.include_router(tablolar_r.router, prefix="/api/tablolar", tags=["tablolar"], dependencies=_auth_secim)
# Tur 47-F (Mesaj 36): Açık siparişler — dört kuyruk (gelmesi gereken · gecikmiş açık · fatura sapmaları · yanlış bağlanma)
app.include_router(acik_siparisler_r.router, prefix="/api/acik-siparisler", tags=["acik-siparisler"], dependencies=_auth_secim)
# Tur 53 P0b (Mesaj 38): Ayarlar ana sayfası + Hesap kuralları — salt okur, require_admin (ESLEME `ayarlar`)
app.include_router(ayarlar_r.router, prefix="/api/ayarlar", tags=["ayarlar"], dependencies=_auth)

# ─── React arayüzü (web/dist) — /app altında (tek arayüz) ─────────────────────
# Derleme yoksa (npm run build yapılmamış) /app 404 döner.
# Yol çözümü her istekte yapılır: derleme sunucu açıkken de gelebilir.
class SurumYaniti(BaseModel):
    ad: str
    surum: str
    kaynak_sha: Optional[str] = None


@app.get("/api/surum", response_model=SurumYaniti, tags=["surum"])
def surum_ucu(user: dict = Depends(get_current_user)):
    """Tur 94-A: "Hakkında" penceresi — ürün adı, sürüm, paketin kaynak SHA'sı (SURUM.txt yoksa null). Oturum zorunlu."""
    return surum_m.surum_bilgisi()


WEB_DIST = os.path.join(HERE, '..', 'web', 'dist')
ASSET_ONBELLEK = "public, max-age=31536000, immutable"


@app.get("/app", include_in_schema=False)
@app.get("/app/{path:path}", include_in_schema=False)
def web_app(path: str = ""):
    dist = os.path.realpath(WEB_DIST)
    index = os.path.join(dist, "index.html")
    if not os.path.isfile(index):
        raise HTTPException(404, "Yeni arayüz derlenmemiş (web/dist yok)")
    if path:
        candidate = os.path.realpath(os.path.join(dist, path))
        # Yol dışına kaçış (../) engellenir; yalnız dist içindeki gerçek dosya sunulur
        if candidate.startswith(dist + os.sep) and os.path.isfile(candidate):
            # Tur 68-A: Vite derlemesinin assets/ dosyalarının adı içerik özetini taşır (index-NjKRMw1j.js) — içerik
            # değişirse ad değişir → tarayıcı bir yıl yeniden sormadan kullanır. index.html (aşağıda) no-cache kalır:
            # yeni derlemenin yeni adlarını o taşır. public/ kökü (sw.js, manifest, ikonlar) özetsiz → varsayılan.
            if path.startswith("assets/"):
                return FileResponse(candidate, headers={"Cache-Control": ASSET_ONBELLEK})
            return FileResponse(candidate)
        if path.startswith("assets/"):
            raise HTTPException(404, "Dosya bulunamadı")
    # SPA: istemci rotası (/app/ozet, /app/siparisler…) index.html'e düşer
    return FileResponse(index, headers={"Cache-Control": "no-cache"})


# ─── Eski arayüz emekli: kök ve eski derin bağlantılar /app'e ────────────────
# "/" ve eski adresler (/static/..., /siparisler gibi eski SPA yolları) /app'e yönlenir; sorgu dizesi
# korunur. Hedef SABİT "/app" — istek yolu Location'a girmez (açık yönlendirme yok). Eski hash rotaları
# (#orders) sunucuya gelmez; tarayıcı "/" → "/app" yönlendirmesinde parçayı taşır, yeni arayüz açılır.
# /api/* ASLA yönlenmez: bilinmeyen API ucu JSON 404 döner (istemci HTML'i JSON sanmasın).
def _app_adresi(request: Request) -> str:
    q = request.url.query
    return "/app?" + q if q else "/app"


@app.get("/", include_in_schema=False)
def root(request: Request):
    return RedirectResponse(_app_adresi(request), status_code=307)


@app.get("/{path:path}", include_in_schema=False)
def eski_adres(path: str, request: Request):
    if path == "api" or path.startswith("api/"):
        raise HTTPException(404, "Not Found")
    return RedirectResponse(_app_adresi(request), status_code=307)
