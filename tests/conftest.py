import os
import sys

import pytest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
# Tur 94-G: üretim şifre özeti 600 bin tur (~0,4 sn); testler 1000 turla koşar (app.auth.guncel_tur yalnız pytest'te okur)
os.environ.setdefault("DENK_PBKDF2_TUR", "1000")


@pytest.fixture(autouse=True)
def yayin_yalitimi(tmp_path, monkeypatch):
    """Her test 'yerel' profilde ve kendi denk.ini yolunda başlar: geliştiricinin denk.ini'si ya da
    DENK_PROFIL/SECURE_COOKIES ortamı testi etkilemez; testler proje köküne denk.ini YAZMAZ.
    Giriş denemesi sayaçları (bellek içi) testler arası sıfırlanır."""
    import app.config as config
    from app import auth
    monkeypatch.delenv("DENK_PROFIL", raising=False)
    monkeypatch.delenv("SECURE_COOKIES", raising=False)
    monkeypatch.setattr(config, "INI_PATH", str(tmp_path / "denk.ini"))
    monkeypatch.setattr(config, "_aktif", None)
    auth.giris_sayaclarini_sifirla()
    yield
    auth.giris_sayaclarini_sifirla()


class _PaylasilanPortal:
    """Tur 37 asılma kök nedeni (faulthandler yığını, 2026-10-03): `with` OLMADAN kullanılan TestClient her istekte
    yeni bir anyio portalı = yeni asyncio döngüsü açar; Windows'ta her döngü kendi self-pipe'ı için
    `socket._fallback_socketpair` (localhost dinle → bağlan → accept) kurar. Detektör binlerce istek atar; eşzamanlı
    pytest süreçleri altında bloklamasız connect sessizce düşünce `accept` sonsuza dek bekler (CPU 0). Çözüm: `with`'siz
    istemciler süreç boyunca TEK portal paylaşır (istek başına socketpair yok). `with TestClient(...)` davranışı aynen."""
    _cm = None
    _portal = None

    @classmethod
    def al(cls):
        if cls._portal is None:
            import anyio.from_thread
            cls._cm = anyio.from_thread.start_blocking_portal(backend="asyncio")
            cls._portal = cls._cm.__enter__()
        return cls._portal

    @classmethod
    def kapat(cls):
        if cls._cm is not None:
            cls._cm.__exit__(None, None, None)
            cls._cm = cls._portal = None


def _portali_paylas():
    import contextlib

    from starlette.testclient import TestClient

    @contextlib.contextmanager
    def _portal_factory(self):
        yield self.portal if self.portal is not None else _PaylasilanPortal.al()

    TestClient._portal_factory = _portal_factory


_portali_paylas()


def _zaman_asimi_dokumunu_guvenli_yap():
    """Tam set parça ölümü (2026-11-09, access violation 3221225477): `faulthandler_timeout`u aşan testte pytest
    `faulthandler.dump_traceback_later` kurar; bu C bekçisi GIL TUTMADAN öteki iş parçacıklarının çerçevelerini yürür,
    çerçeve o an boşalırsa süreci öldürür (kalan testler koşmaz). Aynı döküm Python zamanlayıcısıyla GIL tutarak alınır:
    çerçeveler döküm boyunca sabit, süreç ölmez, test sürer. Bedel: GIL'i bırakmayan asılmada döküm çıkmaz."""
    import faulthandler
    import threading

    etkin = []

    def iptal():
        while etkin:
            etkin.pop().cancel()

    def sonra(timeout, file, **_):
        iptal()

        def dok():
            os.write(file, f"Timeout ({timeout:.0f} sn)!\n".encode())
            faulthandler.dump_traceback(file=file, all_threads=True)
        t = threading.Timer(timeout, dok)
        t.name, t.daemon = "zaman-asimi-dokumu", True
        t.start()
        etkin.append(t)

    faulthandler.dump_traceback_later = sonra
    faulthandler.cancel_dump_traceback_later = iptal


_zaman_asimi_dokumunu_guvenli_yap()


def pytest_unconfigure(config):
    _PaylasilanPortal.kapat()


def pytest_configure(config):
    config.addinivalue_line("markers", "anahtarsiz: T15A anahtar tamamlama kancası KAPALI — test, ham SQL ile yazılmış "
                                       "anahtarsız (NULL) satırı uygulama yolunda görmek zorunda")
    config.addinivalue_line("markers", "teklif_evrak_varsayilan: T45E teklif analizi evrak tipi kapsamı ÜRETİM "
                                       "varsayılanıyla (PO001) — işaretsiz test kısıtsız (boş liste = tüm tipler)")


class _AnahtarTamamlayanSqlite3:
    """T15A: yalnız `app.database` modülünün gördüğü sqlite3. `connect(DB_PATH)` (get_db, init_db) bağlantıyı
    vermeden ÖNCE ayrı bir ham bağlantıda `database.anahtar_tamamla` koşar ve kaydeder. Neden: analiz bağları artık
    SAKLI anahtar sütunlarına bakar (req_key, internal_req_key, rfq_key, invoice_key, order_key); üretimde bu
    sütunları importer ve göç yazar, oysa ~40 test dosyası fixture'ı doğrudan SQL ile kurar (anahtar NULL kalır).
    Üretim kodu değişmez; testin kendi `sqlite3.connect`i etkilenmez. Şema henüz kurulmamışsa (init_db öncesi /
    T13K öncesi veritabanı) atlanır. Anahtarsız satırı görmesi gereken test `@pytest.mark.anahtarsiz` taşır."""

    def __init__(self, gercek, database):
        self._gercek, self._database = gercek, database

    def __getattr__(self, ad):
        return getattr(self._gercek, ad)

    def _eksik_var(self, c) -> bool:
        """Ucuz ön sınama (her istekte tam tamamlama testleri ~%40 yavaşlatıyordu): ham numarası dolu, anahtarı boş
        satır var mı. Çakışma işaretli kimlik satırı (anahtar_cakisma=1) sayılmaz — onu T13K testleri kendisi sınar."""
        d = self._database
        for tablo, ham, anahtar, _ in d.T13K_KIMLIK:
            if c.execute(f"SELECT 1 FROM {tablo} WHERE {anahtar} IS NULL AND {ham} IS NOT NULL "
                         f"AND anahtar_cakisma = 0 LIMIT 1").fetchone():
                return True
        return any(c.execute(f"SELECT 1 FROM {tablo} WHERE {anahtar} IS NULL AND {ham} IS NOT NULL LIMIT 1").fetchone()
                   for tablo, ham, anahtar in d.T13K_BAG)

    def connect(self, yol, *a, **k):
        if isinstance(yol, str) and yol == self._database.DB_PATH and os.path.exists(yol):
            c = self._gercek.connect(yol, timeout=5)
            try:
                if self._eksik_var(c):
                    self._database.anahtar_tamamla(c)
                    c.commit()
            except self._gercek.OperationalError as e:
                if "no such" not in str(e):      # şema eksik → atla; başka hata (kilit vb.) KIRMIZI
                    raise
            finally:
                c.close()
        return self._gercek.connect(yol, *a, **k)


@pytest.fixture(autouse=True)
def sakli_anahtar_tamamla(request, monkeypatch):
    import sqlite3

    import app.database as database
    if request.node.get_closest_marker("anahtarsiz") is None:
        monkeypatch.setattr(database, "sqlite3", _AnahtarTamamlayanSqlite3(sqlite3, database))
    yield


@pytest.fixture(autouse=True)
def teklif_evrak_kisitsiz(request, monkeypatch):
    """T45E: teklif analizi evrak tipi kapsamının VARSAYILANI (PO001) testte KISITSIZ (= ayar `[]`, eski davranış).
    Gerekçe: mevcut fikstürlerin çoğu sipariş tipini (order_type) hiç yazmıyor; bu testler teklif hesabının kendisini
    sınıyor, evrak kapsamını değil. Ayar açıkça yazılırsa (settings) o geçerlidir. Üretim varsayılanını sınayan test
    `@pytest.mark.teklif_evrak_varsayilan` taşır (tests/test_t45e_teklif_evrak.py)."""
    if request.node.get_closest_marker("teklif_evrak_varsayilan") is None:
        import app.services.analytics.tasarruf as T
        monkeypatch.setattr(T, "TEKLIF_EVRAK_VARSAYILAN", ())
    yield


@pytest.fixture(autouse=True)
def analiz_isitma_kapali(monkeypatch):
    """17I: sunucu açılışı / uygulama sonrası analiz ısıtması testte KAPALI (arka plan iş parçacığı test DB'sini
    okuyup belirsizlik katmasın). Isıtmayı sınayan test açıkça True yapar."""
    import app.routers.import_ as imp
    monkeypatch.setattr(imp, "ANALIZ_ISITMA", False)
    # Tur 84: "Şimdi gönder" arkada koşar; testte istek bitişini bekler (belirlenimci). Arkada kalışı sınayan test küçültür.
    import app.routers.raporlar as raporlar_router
    monkeypatch.setattr(raporlar_router, "SIMDI_BEKLEME_SN", 300.0)
    # Raporlar 3/3: sunucu içi zamanlayıcı testte KAPALI (vadeyi testler sahte saatle kendisi çalıştırır)
    monkeypatch.setenv("DENK_ZAMANLAYICI", "0")


@pytest.fixture(autouse=True)
def kurulum_tamam_varsay(request, monkeypatch):
    """Tur 94-C: testlerin boş veritabanı "kurulum yapılmış" sayılır (TestClient istemcisi 'testclient', Host 'testserver'
    — yerel istek değildir; kurulum öncesi ağdan varsayılan hesap girişi 403 olurdu). İlk açılışı sınayan modül
    `ILK_ACILIS_GERCEK = True` taşır (tests/test_t94c_ilk_acilis.py)."""
    if not getattr(request.module, "ILK_ACILIS_GERCEK", False):
        import app.routers.kurulum as kurulum_r
        monkeypatch.setattr(kurulum_r, "kurulum_tamam_mi", lambda *a, **k: True)
    yield


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    """Her test kendi boş veritabanında koşar — gerçek veriye asla dokunmaz."""
    import app.database as database
    p = str(tmp_path / "test.db")
    monkeypatch.setattr(database, "DB_PATH", p)
    return p


@pytest.fixture
def client(db_path):
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c


@pytest.fixture
def admin_client(client):
    """Varsayılan şifreyi değiştirip veri uçlarına erişebilen admin oturumu."""
    r = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert r.status_code == 200
    r = client.post("/api/auth/change-password",
                    json={"old_password": "admin123", "new_password": "Test-Sifre-2026"})
    assert r.status_code == 200
    return client


@pytest.fixture
def kapali_tablolar(monkeypatch):
    """Tur 49-Y2 (karar 2026-10-13, karar C): kural artık tablo bazında — sipariş tipi teklif/talebi KAPATMAZ. Tur 5 F'nin
    "kapsam dışı kayıt yok diye iddia edilmez" makinesi (auth.kapsam_disi → None + kapsam_disi) yalnız kuralın tabloyu
    BÜTÜNÜYLE kapattığı durumda devrededir (üretimde: göçten kalmış doğrulanamayan alan; cari her kuralda). Bu fikstür o
    durumu BİLEREK kurar: teklif/talep tablosunda karşılığı olan alan haritası boşaltılır → her kural teklif/talebi `0`
    ile kapatır (karar C öncesi davranış). Makinenin testleri böylece sipariş görünürken sınanmaya devam eder."""
    from app import auth as _auth, filters as _filters
    monkeypatch.setattr(_filters, "KURAL_TABLO_ALANLARI", {})
    _auth._kapsam_disi_hesapla.cache_clear()
    yield
    _auth._kapsam_disi_hesapla.cache_clear()
