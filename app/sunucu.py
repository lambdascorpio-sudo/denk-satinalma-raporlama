"""
Sunucu kipi (Tur 94-B) — konsolsuz çalıştırılabilir giriş noktası.

  python -m app.sunucu            başlat: denk.ini profil/bagla/port; günlük <veri>/logs/denk-sunucu.log
                                  (dönen dosya); tarayıcı AÇMAZ. Görev Zamanlayıcı: pythonw.exe -m app.sunucu
  python -m app.sunucu --konsol   aynısı, günlük konsola da yazar (start.bat, geliştirici)
  python -m app.sunucu --durdur   çalışan sunucuyu düzgün durdurur (veri klasörüne durdurma işareti bırakır;
                                  sunucu açık istekleri bitirip kapanır, pid dosyasını siler)

Çıkış kodu: 0 normal · 1 başlatılamadı (neden günlükte, Türkçe) · 2 kapı dolu · 3 durdurulamadı ya da hâlâ kapanıyor.
"""
import argparse
import json
import logging
import logging.config
import os
import socket
import sys
import tempfile
import threading
import time

PID_ADI = "denk-sunucu.pid"
DUR_ADI = "denk-sunucu.dur"
GUNLUK_KLASORU = "logs"
GUNLUK_ADI = "denk-sunucu.log"
GUNLUK_BOYUT = 5 * 1024 * 1024
GUNLUK_ADET = 5
DURDURMA_BEKLEME_SN = 30.0
YOKLAMA_SN = 0.5
KAPANIYOR = "Sunucu kapanıyor, açık işlerin bitmesi bekleniyor. Biraz sonra yeniden deneyin."

log = logging.getLogger("denk.sunucu")


# ── Yollar ───────────────────────────────────────────────────────────────────

def veri_klasoru() -> str:
    from app import database
    return os.path.dirname(os.path.abspath(database.DB_PATH))


def pid_yolu() -> str:
    return os.path.join(veri_klasoru(), PID_ADI)


def dur_yolu() -> str:
    return os.path.join(veri_klasoru(), DUR_ADI)


def gunluk_yolu() -> str:
    return os.path.join(veri_klasoru(), GUNLUK_KLASORU, GUNLUK_ADI)


# ── Günlük ───────────────────────────────────────────────────────────────────

GUNLUK_BICIMI = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def gunluk_ayari(dosya: str, konsol: bool) -> dict:
    """uvicorn + uygulama günlüğü tek dönen dosyaya (konsolsuz pythonw'da stdout/stderr yoktur).
    uvicorn.Config(log_config=...) sözlükte `formatters.default` ve `formatters.access` anahtarlarını ister
    (use_colors yazar); ikisi de aynı düz biçim — erişim satırı kaydın kendi iletisinden okunur. Tek dosya işleyicisi:
    aynı dosyaya iki dönen işleyici Windows'ta döndürmede birbirini kilitler."""
    isleyiciler = {"dosya": {"class": "logging.handlers.RotatingFileHandler", "filename": dosya,
                             "maxBytes": GUNLUK_BOYUT, "backupCount": GUNLUK_ADET, "encoding": "utf-8",
                             "delay": True, "formatter": "default"}}
    if konsol and sys.stderr is not None:
        isleyiciler["konsol"] = {"class": "logging.StreamHandler", "stream": "ext://sys.stderr",
                                 "formatter": "default"}
    bicim = {"()": "uvicorn.logging.DefaultFormatter", "fmt": GUNLUK_BICIMI, "use_colors": False}
    return {
        "version": 1,
        "disable_existing_loggers": False,
        "formatters": {"default": dict(bicim), "access": dict(bicim)},
        "handlers": isleyiciler,
        "root": {"handlers": list(isleyiciler), "level": "INFO"},
        "loggers": {"uvicorn": {"handlers": [], "level": "INFO", "propagate": True},
                    "uvicorn.error": {"level": "INFO"},
                    "uvicorn.access": {"handlers": [], "level": "INFO", "propagate": True}},
    }


def _yedek_gunluk(mesaj: str):
    """Veri klasörü bile çözülemediyse (bozuk denk.ini): konsol + geçici klasörde tek satır."""
    if sys.stderr is not None:
        print(mesaj, file=sys.stderr)
    try:
        with open(os.path.join(tempfile.gettempdir(), "denk-sunucu-hata.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + mesaj + "\n")
    except OSError:
        pass


# ── Kapı ─────────────────────────────────────────────────────────────────────

def _yoklama_adresi(host: str) -> str:
    """Tüm adresleri dinleyen sunucuya aynı ailenin geri dönüş adresinden bağlanılır."""
    if host in ("0.0.0.0", ""):
        return "127.0.0.1"
    return "::1" if host == "::" else host


def dinleniyor_mu(host: str, port: int) -> bool:
    try:
        with socket.create_connection((_yoklama_adresi(host), port), timeout=1):
            return True
    except OSError:
        return False


def kapi_bos_mu(host: str, port: int) -> bool:
    """Kapı bağlanabilir mi? Windows'ta başka adrese bağlı dinleyici bind'i her zaman engellemez → bağlantı da yoklanır.
    Adres ailesi (IPv4/IPv6) getaddrinfo ile seçilir: '::1' / '::' AF_INET soketine bağlanamaz."""
    if dinleniyor_mu(host, port):
        return False
    try:
        aile, tur, proto, _ad, adres = socket.getaddrinfo(host or None, port, type=socket.SOCK_STREAM,
                                                          flags=socket.AI_PASSIVE)[0]
        s = socket.socket(aile, tur, proto)
    except OSError:
        return False
    try:
        s.bind(adres)
        return True
    except OSError:
        return False
    finally:
        s.close()


def _kapiyi_dinleyen_pidler(port: int):
    """Kapıyı dinleyen süreçlerin numaraları (Windows netstat). Belirlenemezse None. Dinleyen soketin karşı adresi
    ':0' ile biter — durum sütunu (LISTENING) Windows diline göre çevrildiği için ona bakılmaz."""
    if os.name != "nt":
        return None
    import subprocess
    try:
        r = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, timeout=15,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        r6 = subprocess.run(["netstat", "-ano", "-p", "TCPv6"], capture_output=True, timeout=15,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    pidler = set()
    for satir in (r.stdout + b"\n" + r6.stdout).decode("ascii", "replace").splitlines():
        p = satir.split()
        if len(p) < 4 or not p[0].upper().startswith("TCP") or not p[2].endswith(":0") or not p[-1].isdigit():
            continue
        if p[1].rsplit(":", 1)[-1] == str(port):
            pidler.add(int(p[-1]))
    return pidler


def _filetime_unix(ft) -> float:
    return ((ft.dwHighDateTime << 32) | ft.dwLowDateTime) / 1e7 - 11644473600.0


def surec_canli_mi(pid, sonra_dogan_degil: float = None):
    """pid numaralı süreç yaşıyor mu? True/False; belirlenemezse None (çağıran pid dosyasını SİLMEZ).
    sonra_dogan_degil (unix saniye, pid dosyasının yazılma anı): süreç bu andan SONRA doğduysa numara ilgisiz bir sürece
    geçmiştir → False. Windows: OpenProcess/GetExitCodeProcess (stdlib ctypes, dil bağımsız); diğerleri os.kill(pid, 0)."""
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return None
        return True
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        k32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    except (ImportError, OSError, AttributeError):
        return None
    h = k32.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        hata = ctypes.get_last_error()
        if hata == 87:                                   # ERROR_INVALID_PARAMETER: böyle süreç yok
            return False
        return True if hata == 5 else None              # ERROR_ACCESS_DENIED: var ama sorgulanamıyor
    try:
        kod = wintypes.DWORD()
        if not k32.GetExitCodeProcess(h, ctypes.byref(kod)):
            return None
        if kod.value != 259:                             # STILL_ACTIVE değil: çıkmış, tutamağı açık kalmış
            return False
        if sonra_dogan_degil is not None:
            dogus, cikis, cek, kul = (wintypes.FILETIME() for _ in range(4))
            if k32.GetProcessTimes(h, ctypes.byref(dogus), ctypes.byref(cikis), ctypes.byref(cek), ctypes.byref(kul)) \
                    and _filetime_unix(dogus) > sonra_dogan_degil + 1.0:
                return False
        return True
    finally:
        k32.CloseHandle(h)


def kapi_dolu_mesaji(port: int) -> str:
    return (f"Kapı {port} kullanımda: program zaten çalışıyor olabilir ya da başka bir program bu kapıyı tutuyor. "
            f"Çalışan programı 'python -m app.sunucu --durdur' ile kapatın ya da denk.ini [program] bölümünde "
            f"port = <başka numara> yazın.")


# ── Başlat ───────────────────────────────────────────────────────────────────

def _pid_yaz(host: str, port: int):
    yol = pid_yolu()
    with open(yol + ".tmp", "w", encoding="utf-8") as f:
        json.dump({"pid": os.getpid(), "host": host, "port": port}, f)
    os.replace(yol + ".tmp", yol)


def _sil(yol: str):
    try:
        os.remove(yol)
    except OSError:
        pass


def _durdurma_izleyici(server, isaret: str):
    while not server.should_exit:
        if os.path.exists(isaret):
            log.info("Durdurma isteği alındı; açık istekler bitince kapanıyor.")
            server.should_exit = True
            return
        time.sleep(YOKLAMA_SN)


def calistir(konsol: bool = False) -> int:
    try:
        from app import config
        veri = veri_klasoru()
        os.makedirs(os.path.join(veri, GUNLUK_KLASORU), exist_ok=True)
    except Exception as e:                          # bozuk denk.ini / yazılamayan veri klasörü
        _yedek_gunluk(f"Denk sunucu başlatılamadı: veri klasörü hazırlanamadı ({e})")
        return 1
    logging.config.dictConfig(gunluk_ayari(gunluk_yolu(), konsol))
    try:
        ayar = config.reload()
    except config.YayinHatasi as e:
        log.error("Sunucu başlatılamadı: %s", e)
        return 1
    host, port = ayar.dinle, ayar.port
    log.info("Veri klasörü: %s · profil: %s (%s) · dinlenen adres %s:%s", veri, ayar.profil, ayar.kaynak, host, port)
    if not kapi_bos_mu(host, port):
        log.error(kapi_dolu_mesaji(port))
        return 2
    _sil(dur_yolu())                                 # önceki oturumdan kalan işaret yeni sunucuyu hemen kapatmasın
    try:
        import uvicorn
        from app.main import app
        # proxy_headers=False: X-Forwarded-* başlıklarına yalnız uygulama karar verir (internet'te güvenilen vekil)
        cfg = uvicorn.Config(app, host=host, port=port, proxy_headers=False,
                             log_config=gunluk_ayari(gunluk_yolu(), konsol), use_colors=False)
        server = uvicorn.Server(cfg)
    except Exception:                                # günlük yukarıda kuruldu: neden + traceback dosyaya gider
        log.exception("Sunucu başlatılamadı: sunucu ayarları kurulamadı")
        return 1
    _pid_yaz(host, port)
    threading.Thread(target=_durdurma_izleyici, args=(server, dur_yolu()), name="denk-durdurma", daemon=True).start()
    try:
        server.run()
    except SystemExit as e:                          # uvicorn kapıyı bağlayamazsa sys.exit(1) der
        if not server.started:
            dolu = not kapi_bos_mu(host, port)
            log.error(kapi_dolu_mesaji(port) if dolu else f"Sunucu başlatılamadı (çıkış {e.code}).")
            return 2 if dolu else 1
        raise
    except Exception:
        log.exception("Sunucu beklenmeyen hatayla kapandı")
        return 1
    finally:
        _sil(pid_yolu())
        _sil(dur_yolu())
    if not server.started:
        log.error("Sunucu başlatılamadı: uygulama açılışı başarısız (ayrıntı yukarıda; internet profilinde eksik şartlar).")
        return 1
    log.info("Sunucu durdu.")
    return 0


# ── Durdur ───────────────────────────────────────────────────────────────────

def durdur(bekle_sn: float = DURDURMA_BEKLEME_SN) -> int:
    """Durdurma işareti bırakır, sunucunun pid dosyasını silmesini bekler. Süreç ÖLDÜRÜLMEZ (pid başka sürece geçmiş
    olabilir). Üç durum: (a) pid'deki süreç canlı ve kapıyı dinliyor → kapanmasını bekle; (b) süreç canlı ama kapıyı
    dinleyen yok → uvicorn dinleyiciyi kapatmış, açık istekleri bitiriyor: pid/durdurma dosyaları SİLİNMEZ, kod 3;
    (c) süreç ölü (çökme artığı) → dosyalar temizlenir; kapıyı başka süreç tutuyorsa o söylenir."""
    yol = pid_yolu()
    if not os.path.isfile(yol):
        print("Sunucu çalışmıyor.")
        return 0
    try:
        with open(yol, encoding="utf-8") as f:
            bilgi = json.load(f)
        host, port = str(bilgi.get("host") or "127.0.0.1"), int(bilgi["port"])
    except (OSError, ValueError, KeyError, TypeError):
        bilgi, host, port = {}, "127.0.0.1", None
    pid = bilgi.get("pid")

    def canli():
        try:
            yazildi = os.path.getmtime(yol)
        except OSError:
            yazildi = None
        return surec_canli_mi(pid, yazildi) is not False   # belirlenemedi = canlı say: dosya silinmez

    if port is not None and not dinleniyor_mu(host, port):
        if canli():
            print(KAPANIYOR)
            return 3
        _sil(yol)
        print("Sunucu çalışmıyor (eski pid dosyası temizlendi).")
        return 0
    with open(dur_yolu(), "w", encoding="utf-8") as f:
        f.write(str(bilgi.get("pid", "")))
    son = time.monotonic() + bekle_sn
    while time.monotonic() < son:
        if not os.path.isfile(yol):
            print("Sunucu durduruldu.")
            return 0
        time.sleep(YOKLAMA_SN)
    # pid numarası yalnız o numarada canlı süreç kapıyı dinliyorsa anılır (eski numara ilgisiz bir sürece geçmiş olabilir)
    dinleyenler = _kapiyi_dinleyen_pidler(port) if port is not None else None
    if isinstance(pid, int) and dinleyenler is not None and pid in dinleyenler:          # (a)
        print(f"Sunucu {int(bekle_sn)} sn içinde kapanmadı (pid {pid}). Görev Yöneticisi'nden kapatın.")
        return 3
    if canli():                                                                          # (b) ya da belirlenemedi
        if dinleyenler is None:
            print(f"Sunucu {int(bekle_sn)} sn içinde kapanmadı; kapıyı tutan program belirlenemedi.")
        else:
            print(KAPANIYOR)
        return 3
    _sil(yol)                                                                            # (c) süreç ölü
    _sil(dur_yolu())
    if port is not None and (dinleyenler or (dinleyenler is None and dinleniyor_mu(host, port))):
        print(f"Sunucu durdurulamadı: kapı {port} kullanımda, kapıyı başka bir program tutuyor "
              f"(eski pid dosyası temizlendi).")
        return 3
    print("Sunucu çalışmıyor (eski pid dosyası temizlendi).")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.sunucu", description="Denk Satınalma Raporlama sunucusu")
    p.add_argument("--durdur", action="store_true", help="çalışan sunucuyu düzgün durdur")
    p.add_argument("--konsol", action="store_true", help="günlüğü konsola da yaz")
    a = p.parse_args(argv)
    return durdur() if a.durdur else calistir(konsol=a.konsol)


if __name__ == "__main__":
    sys.exit(main())
