"""
Yayın profili — programın kime/nereden açık olduğu (kurulum yöneticisinin seçimi, karar 2026-09-25).

  yerel     yalnız bu bilgisayar (127.0.0.1) — VARSAYILAN
  ozel-ag   şirket ağı / VPN (Tailscale, WireGuard…) — internete açık değil
  internet  ters vekil (reverse proxy) arkasında HTTPS ile internete açık

Kaynak sırası: ortam değişkeni DENK_PROFIL > proje kökünde denk.ini ([yayin] profil=...) > 'yerel'.
Veri klasörü ve kapı (port) aynı dosyanın [program] bölümünden okunur (veri_klasoru_coz, yukle → port).
Profil süreç başlarken okunur; Ayarlar'dan yapılan değişiklik denk.ini'ye yazılır ve YENİDEN
BAŞLATINCA geçerli olur. Kurulum rehberi: docs/YAYIN.md.

`internet` profili şartlar (internet_kontrol) karşılanmadan başlamaz — bkz. internet_sartlarini_zorla.
"""
import configparser
import io
import ipaddress
import os
import re
import socket
from dataclasses import dataclass

PROFILLER = ("yerel", "ozel-ag", "internet")
VARSAYILAN_PROFIL = "yerel"

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
INI_PATH = os.path.join(ROOT, "denk.ini")
ORTAM_DEGISKENI = "DENK_PROFIL"
PORT = 9000                           # varsayılan kapı; denk.ini [program] port= ile değişir

# Veri klasörü (Tur 94-B): veritabanı, yedekler, yüklemeler, gelen raporlar, pano özeti, günlük TEK kökten türer.
# Öncelik: DENK_VERI ortam değişkeni > denk.ini [program] veri_klasoru > <program>/data (geriye uyum: ayarsız
# kurulum bugünkü yerini kullanır). Kurulum dosyası denk.ini'ye veri_klasoru = %ProgramData%\... yazar.
VERI_ORTAM_DEGISKENI = "DENK_VERI"
PROGRAM_BOLUMU = "program"
VARSAYILAN_VERI_KLASORU = os.path.join(ROOT, "data")

# Oturum süresi (saat): yerel 30 gün; ağa açılan profillerde 12 saat
_OTURUM_SAAT = {"yerel": 30 * 24, "ozel-ag": 12, "internet": 12}


class YayinHatasi(ValueError):
    """Profil ayarı okunamadı / geçersiz."""


class BaslatmaHatasi(RuntimeError):
    """`internet` profilinde şartlar eksik — sunucu başlamaz."""


@dataclass(frozen=True)
class Yayin:
    profil: str
    kaynak: str                       # 'ortam' | 'denk.ini' | 'varsayilan'
    izinli_alanlar: tuple = ()        # internet: TrustedHost listesi
    guvenilen_vekil: tuple = ()       # internet: X-Forwarded-* kabul edilen vekil IP/ağları
    guvenli_cerez: bool = False       # SECURE_COOKIES=1 ya da denk.ini guvenli_cerez=evet
    bagla: str = ""                   # internet: dinlenecek adres (boş = 127.0.0.1, vekil aynı makinede)
    port: int = PORT                  # denk.ini [program] port=

    @property
    def dinle(self) -> str:
        """yerel → 127.0.0.1 · ozel-ag → 0.0.0.0 · internet → 127.0.0.1 (ters vekil aynı makinede);
        vekil başka makinedeyse denk.ini `bagla = 0.0.0.0` ile AÇIKÇA değiştirilir (başlangıçta uyarı)."""
        if self.profil == "ozel-ag":
            return "0.0.0.0"
        if self.profil == "internet" and self.bagla:
            return self.bagla
        return "127.0.0.1"

    @property
    def bagla_uyarisi(self) -> str:
        if self.profil == "internet" and self.dinle not in ("127.0.0.1", "::1"):
            return (f"UYARI: internet profili {self.dinle} adresini dinliyor (denk.ini bagla=). Program "
                    f"kapısı ({self.port}) ağa ŞİFRESİZ açık — güvenlik duvarında yalnız ters vekilin IP'sine "
                    "izin verin (docs/YAYIN.md).")
        return ""

    @property
    def oturum_saat(self) -> int:
        return _OTURUM_SAAT[self.profil]

    @property
    def samesite(self) -> str:
        return "lax" if self.profil == "yerel" else "strict"

    @property
    def hsts(self) -> bool:
        return self.profil == "internet"

    @property
    def docs_kapali(self) -> bool:
        """/api/docs ve /openapi.json yalnız yerel'de açık."""
        return self.profil != "yerel"


def _liste(deger: str) -> tuple:
    return tuple(p.strip() for p in (deger or "").replace(";", ",").split(",") if p.strip())


def _evet(deger) -> bool:
    return str(deger or "").strip().lower() in ("1", "evet", "true", "yes", "acik", "açık", "on")


def _ini_oku(path: str) -> configparser.RawConfigParser:
    """Interpolasyon KAPALI (RawConfigParser): değerdeki '%' hata/500 üretmez. utf-8-sig: Not
    Defteri'nin eklediği BOM okunur."""
    cp = configparser.RawConfigParser()
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8-sig") as f:
                cp.read_file(f)
        except (configparser.Error, UnicodeDecodeError) as e:
            raise YayinHatasi(f"denk.ini okunamadı: {e}") from e
    return cp


def _profil_dogrula(deger: str, kaynak: str) -> str:
    p = (deger or "").strip().lower()
    if p not in PROFILLER:
        raise YayinHatasi(
            f"Geçersiz yayın profili '{deger}' (kaynak: {kaynak}). Geçerli: {', '.join(PROFILLER)}")
    return p


def _program_degeri(cp: configparser.RawConfigParser, anahtar: str) -> str:
    return (cp.get(PROGRAM_BOLUMU, anahtar, fallback="") or "").strip() if cp.has_section(PROGRAM_BOLUMU) else ""


def _port_dogrula(deger: str) -> int:
    try:
        port = int(str(deger).strip())
    except ValueError:
        port = 0
    if not 1 <= port <= 65535:
        raise YayinHatasi(f"denk.ini port='{deger}' geçerli bir kapı numarası değil (1-65535, örn. 9000)")
    return port


def _klasor_yolu(deger: str, kaynak: str) -> str:
    """%ProgramData% / ~ açılır; göreli yol program klasörüne göredir. Açılamayan %DEGISKEN% sessizce adı '%..%' olan
    klasöre dönüşmez → YayinHatasi."""
    ham = deger.strip().strip('"')
    yol = os.path.expanduser(os.path.expandvars(ham))
    if re.search(r"%[^%\\/]+%", yol):
        raise YayinHatasi(f"veri klasörü '{ham}' (kaynak: {kaynak}) içindeki ortam değişkeni bulunamadı")
    _ag_yolu_reddet(ham, yol, kaynak)
    if not os.path.isabs(yol):
        yol = os.path.join(ROOT, yol)
    yol = os.path.abspath(yol)
    _ag_yolu_reddet(ham, yol, kaynak)
    return yol


DRIVE_REMOTE = 4


def _surucu_turu(kok: str) -> int:
    """Windows GetDriveTypeW (4 = ağ sürücüsü). Windows dışında 0 (denetim atlanır)."""
    if os.name != "nt":
        return 0
    import ctypes
    return int(ctypes.windll.kernel32.GetDriveTypeW(ctypes.c_wchar_p(kok)))


def _ag_yolu_reddet(ham: str, yol: str, kaynak: str):
    """Tur 94-D: veri klasörü yalnız yerel sürücüde olur. UNC (\\\\sunucu\\paylasim, //sunucu, \\\\?\\UNC\\) ve ağ sürücüsü
    harfi reddedilir: yönetici hesabıyla çalışan '--durdur' ağ yoluna yazıp kimlik bilgisini (NTLM) sızdırmasın."""
    if yol.startswith(("\\\\", "//", "\\/", "/\\")):
        raise YayinHatasi(f"veri klasörü '{ham}' (kaynak: {kaynak}) ağ yolu; yalnız bu bilgisayardaki bir sürücü "
                          f"(örn. C:\\ProgramData\\...) kullanılabilir")
    surucu = os.path.splitdrive(yol)[0]
    if len(surucu) == 2 and surucu[1] == ":" and _surucu_turu(surucu + "\\") == DRIVE_REMOTE:
        raise YayinHatasi(f"veri klasörü '{ham}' (kaynak: {kaynak}) ağ sürücüsünde ({surucu}); yalnız bu "
                          f"bilgisayardaki bir sürücü kullanılabilir")


def veri_klasoru_coz(ini_path: str = None) -> tuple:
    """(yol, kaynak) — kaynak: 'ortam' | 'denk.ini' | 'varsayilan'. Okunamayan denk.ini YayinHatasi verir; ayarlı
    klasör yerine sessizce varsayılana düşülmez (boş bir veritabanı açılıp 'veri yok' denmesin)."""
    ortam = os.environ.get(VERI_ORTAM_DEGISKENI, "").strip()
    if ortam:
        return _klasor_yolu(ortam, f"ortam değişkeni {VERI_ORTAM_DEGISKENI}"), "ortam"
    deger = _program_degeri(_ini_oku(ini_path or INI_PATH), "veri_klasoru")
    if deger:
        return _klasor_yolu(deger, "denk.ini"), "denk.ini"
    return VARSAYILAN_VERI_KLASORU, "varsayilan"


def yukle(ini_path: str = None) -> Yayin:
    """Ortam > denk.ini > varsayılan. Geçersiz değer SESSİZCE 'yerel'e düşmez, YayinHatasi verir."""
    ini_path = ini_path or INI_PATH
    cp = _ini_oku(ini_path)
    port_degeri = _program_degeri(cp, "port")
    port = _port_dogrula(port_degeri) if port_degeri else PORT
    bolum = cp["yayin"] if cp.has_section("yayin") else {}

    ortam = os.environ.get(ORTAM_DEGISKENI, "").strip()
    if ortam:
        profil, kaynak = _profil_dogrula(ortam, f"ortam değişkeni {ORTAM_DEGISKENI}"), "ortam"
    elif bolum.get("profil", "").strip():
        profil, kaynak = _profil_dogrula(bolum.get("profil"), "denk.ini"), "denk.ini"
    else:
        profil, kaynak = VARSAYILAN_PROFIL, "varsayilan"

    bagla = (bolum.get("bagla", "") or "").strip()
    if bagla:
        try:
            ipaddress.ip_address(bagla)
        except ValueError:
            raise YayinHatasi(f"denk.ini bagla='{bagla}' geçerli bir IP adresi değil (örn. 0.0.0.0)")
    return Yayin(
        profil=profil,
        kaynak=kaynak,
        bagla=bagla,
        port=port,
        izinli_alanlar=_liste(bolum.get("izinli_alanlar", "")),
        guvenilen_vekil=_liste(bolum.get("guvenilen_vekil", "")),
        guvenli_cerez=os.environ.get("SECURE_COOKIES") == "1" or _evet(bolum.get("guvenli_cerez")),
    )


_aktif = None


def current() -> Yayin:
    """Çalışan sürecin profili (başlangıçta bir kez okunur)."""
    global _aktif
    if _aktif is None:
        _aktif = yukle()
    return _aktif


def reload() -> Yayin:
    global _aktif
    _aktif = yukle()
    return _aktif


# ── denk.ini'ye yazma (Ayarlar → Yayın) ──────────────────────────────────────

BILINEN_ANAHTARLAR = ("profil", "izinli_alanlar", "guvenilen_vekil", "guvenli_cerez", "bagla")
_YASAK_KARAKTER = set("\r\n[]=%;#")


def deger_gecerli(v: str) -> bool:
    """denk.ini'ye yazılacak tek değer: satır sonu, bölüm/atama/yorum işaretleri ve kontrol karakteri
    YOK (denetim bulgusu: 'denk.test\\rbagla = 0.0.0.0' ini'ye yeni satır enjekte ediyordu)."""
    return isinstance(v, str) and not any(c in _YASAK_KARAKTER or ord(c) < 32 or ord(c) == 127
                                           for c in v)


def ini_yaz(profil: str, izinli_alanlar=None, guvenilen_vekil=None, guvenli_cerez=None,
            ini_path: str = None):
    """[yayin] bölümünü YALNIZ bilinen anahtarlarla yeniden yazar (diğer bölümler korunur).
    Değerler deger_gecerli'den geçmek ZORUNDA. Atomik yazar (geçici dosya + değiştir)."""
    ini_path = ini_path or INI_PATH
    profil = _profil_dogrula(profil, "istek")
    cp = _ini_oku(ini_path)
    eski = dict(cp["yayin"]) if cp.has_section("yayin") else {}
    yeni = {k: eski[k] for k in BILINEN_ANAHTARLAR if k in eski}
    yeni["profil"] = profil
    if izinli_alanlar is not None:
        yeni["izinli_alanlar"] = ", ".join(izinli_alanlar)
    if guvenilen_vekil is not None:
        yeni["guvenilen_vekil"] = ", ".join(guvenilen_vekil)
    if guvenli_cerez is not None:
        yeni["guvenli_cerez"] = "evet" if guvenli_cerez else "hayir"
    for k, v in yeni.items():
        if not deger_gecerli(v):
            raise YayinHatasi(f"denk.ini '{k}' değeri geçersiz karakter içeriyor")
    if cp.has_section("yayin"):
        cp.remove_section("yayin")
    cp.add_section("yayin")
    for k, v in yeni.items():
        cp.set("yayin", k, v)
    tmp = ini_path + ".tmp"
    try:
        f = open(tmp, "w", encoding="utf-8")
    except PermissionError:
        # Tur 94-D: kurulumda sunucu LocalService ile koşar, program klasörüne dosya açamaz (yalnız denk.ini'ye izin var)
        metin = io.StringIO()
        cp.write(metin)
        _ini_yerinde_yaz(ini_path, metin.getvalue())
        return
    with f:
        cp.write(f)
    os.replace(tmp, ini_path)


def _ini_yerinde_yaz(ini_path: str, metin: str):
    """Geçici dosya açılamadığında denk.ini'yi yerinde yazar. Eski içerik bellekte tutulur; yazma yarıda kalırsa geri
    yazılmaya çalışılır ve hata yükseltilir (yarım ini sessizce kalmasın)."""
    with open(ini_path, "rb") as f:
        eski = f.read()
    try:
        with open(ini_path, "r+", encoding="utf-8") as f:
            f.seek(0)
            f.truncate()
            f.write(metin)
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        try:
            with open(ini_path, "r+b") as f:
                f.seek(0)
                f.truncate()
                f.write(eski)
                f.flush()
                os.fsync(f.fileno())
        except OSError:
            pass
        raise


# ── internet profili şartları ─────────────────────────────────────────────────

def vekil_listesi_gecerli(vekil) -> bool:
    """Güvenilen vekil listesi: her öğe IP ya da CIDR; "herkese güven" kapsamı reddedilir —
    IPv4'te /8'den geniş tek ağ, ya da ailesinin yarısını (/1) kapsayan toplam (örn. 0.0.0.0/1 +
    128.0.0.0/1 = herkes). Ad (testclient, vekil-adi) kabul edilmez."""
    if not vekil:
        return False
    toplam = {4: 0, 6: 0}
    for v in vekil:
        try:
            net = ipaddress.ip_network(str(v).strip(), strict=False)
        except ValueError:
            return False
        if net.prefixlen == 0 or (net.version == 4 and net.prefixlen < 8):
            return False
        toplam[net.version] += net.num_addresses
    return toplam[4] < 2 ** 31 and toplam[6] < 2 ** 127


_ETIKET = r"(?!-)[a-z0-9-]{1,63}(?<!-)"
_ALAN_TAM = re.compile(rf"^{_ETIKET}(\.{_ETIKET})*$", re.I)
_ALAN_JOKER = re.compile(rf"^\*\.{_ETIKET}(\.{_ETIKET})+$", re.I)


def alan_gecerli(a: str) -> bool:
    """İzinli alan adı: tam ad (denk.sirket.com, localhost, 127.0.0.1) ya da `*.alan.uzanti`
    (joker dışında en az iki etiket). `*`, `*.com`, `*.*`, `a.*.com` reddedilir."""
    return isinstance(a, str) and bool(_ALAN_TAM.match(a) or _ALAN_JOKER.match(a))


def alan_listesi_gecerli(alanlar) -> bool:
    """Kendi kuralımız + TrustedHostMiddleware'in kendi doğrulaması (ilk istekte AssertionError olmasın)."""
    if not alanlar or not all(alan_gecerli(a) for a in alanlar):
        return False
    from starlette.middleware.trustedhost import TrustedHostMiddleware
    try:
        TrustedHostMiddleware(None, allowed_hosts=list(alanlar), www_redirect=False)
    except AssertionError:
        return False
    return True


def varsayilan_sifreli_hesaplar() -> list:
    """Şifresi hâlâ varsayılan (admin123) olan hesaplar — pasif hesaplar dahil."""
    from app.auth import varsayilan_sifre_mi          # 94-G H3: özet anahtarlı önbellek
    from app.database import get_db
    conn = get_db()
    try:
        rows = conn.execute("SELECT username, salt, password_hash FROM users").fetchall()
    finally:
        conn.close()
    return [r["username"] for r in rows
            if varsayilan_sifre_mi(r["salt"], r["password_hash"])]


def internet_kontrol(ayar: Yayin) -> list:
    """internet profilinin şart listesi — her madde {kod, madde, tamam, aciklama}.
    HSTS ve /api/docs kapatma kodla otomatik yapılır; listede bilgi için görünür."""
    alanlar = ayar.izinli_alanlar
    vekil = ayar.guvenilen_vekil
    riskli = varsayilan_sifreli_hesaplar()
    return [
        {"kod": "guvenli_cerez", "madde": "Güvenli çerez (SECURE_COOKIES) açık",
         "tamam": ayar.guvenli_cerez,
         "aciklama": "Oturum çerezi yalnız HTTPS üzerinden gider. denk.ini: guvenli_cerez = evet"},
        {"kod": "izinli_alanlar", "madde": "İzinli alan adları tanımlı",
         "tamam": alan_listesi_gecerli(alanlar),
         "aciklama": "Programa hangi adresle ulaşılacak (örn. denk.sirket.com ya da *.sirket.com). "
                     "denk.ini: izinli_alanlar = denk.sirket.com  ('*', '*.com' kabul edilmez)"},
        {"kod": "guvenilen_vekil", "madde": "Güvenilen ters vekil IP'si tanımlı",
         "tamam": vekil_listesi_gecerli(vekil),
         "aciklama": "HTTPS'i karşılayan vekilin (Caddy) IP'si; yalnız ondan gelen X-Forwarded-* "
                     "başlıklarına inanılır. denk.ini: guvenilen_vekil = 127.0.0.1 "
                     "(IP/CIDR; /8'den geniş ya da 'herkes'i kapsayan liste kabul edilmez)"},
        {"kod": "varsayilan_sifre", "madde": "Varsayılan şifreli (admin123) hesap yok",
         "tamam": not riskli,
         "aciklama": ("Şifresi değiştirilmemiş hesap: " + ", ".join(riskli)) if riskli
                     else "Tüm hesapların şifresi değiştirilmiş"},
        {"kod": "hsts", "madde": "HSTS başlığı (tarayıcı hep HTTPS kullanır)", "tamam": True,
         "aciklama": "internet profilinde otomatik açılır"},
        {"kod": "api_docs", "madde": "/api/docs kapalı", "tamam": True,
         "aciklama": "yerel dışındaki profillerde otomatik kapanır"},
    ]


def eksikler(ayar: Yayin) -> list:
    return [m for m in internet_kontrol(ayar) if not m["tamam"]]


def internet_sartlarini_zorla(ayar: Yayin):
    """internet profilinde eksik şart varsa BaslatmaHatasi — sunucu başlamaz."""
    if ayar.profil != "internet":
        return
    eksik = eksikler(ayar)
    if eksik:
        satirlar = "\n".join(f"  - {m['madde']}: {m['aciklama']}" for m in eksik)
        raise BaslatmaHatasi(
            "İNTERNET PROFİLİ BAŞLATILMADI — şu şartlar eksik:\n" + satirlar +
            "\nKurulum adımları: docs/YAYIN.md")


# ── Erişim adresleri (start.bat konsolu + Ayarlar › Sistem › Yayın) ─────────────

def _ipv4_adresleri() -> list:
    ipler = set()
    try:
        for bilgi in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ipler.add(bilgi[4][0])
    except OSError:
        pass
    ipler.discard("127.0.0.1")
    return sorted(ipler)


def erisim_adresleri(ayar: Yayin) -> list:
    port = ayar.port
    if ayar.profil == "yerel":
        return [f"http://127.0.0.1:{port}/"]
    if ayar.profil == "internet":
        return [f"https://{a}/" for a in ayar.izinli_alanlar] or ["(izinli alan adı tanımlı değil)"]
    return [f"http://127.0.0.1:{port}/ (bu bilgisayar)"] +            [f"http://{ip}:{port}/" for ip in _ipv4_adresleri()]


def ag_adresleri(ayar: Yayin) -> list:
    """ozel-ag: diğer bilgisayarların yazacağı adresler — bilgisayar adı + her IPv4. Diğer profillerde boş."""
    if ayar.profil != "ozel-ag":
        return []
    ad = socket.gethostname()
    return ([f"http://{ad}:{ayar.port}/app"] if ad else []) +            [f"http://{ip}:{ayar.port}/app" for ip in _ipv4_adresleri()]


def konsol_ozeti():
    ayar = current()
    print(f"Yayin profili : {ayar.profil}  (kaynak: {ayar.kaynak})")
    print(f"Dinlenen adres: {ayar.dinle}:{ayar.port}")
    if ayar.bagla_uyarisi:
        print(ayar.bagla_uyarisi)
    print("Erisim adresi :")
    for a in erisim_adresleri(ayar):
        print(f"   {a}")
    if ayar.profil == "ozel-ag":
        print("Telefon/tablet: VPN (Tailscale vb.) acikken yukaridaki ag adresini kullanin.")
