"""
Kimlik doğrulama yardımcıları ve FastAPI bağımlılıkları.
Harici kütüphane yok — sadece stdlib (hashlib, secrets, hmac).
"""
import hashlib
import hmac
import json
import logging
import os
import secrets
import sys
import threading
import time
from contextlib import contextmanager
from functools import lru_cache

from fastapi import Cookie, HTTPException, Depends, Request, Response
from app import config
from typing import FrozenSet, Optional

from app.database import (get_db, firma_kapsami_ayarla, sutun_kapsami_ayarla, satinalmaci_kapsami_ayarla, siparis_kapsami_ayarla,
                          tesis_kapsami_ayarla, aktif_izinli, aktif_sutun, aktif_tesis, sutun_kurallari_normalle,
                          tesisli_kayit_turleri)

_log = logging.getLogger("denk.denetim")


# ── Şifre ────────────────────────────────────────────────────────────────────

# Tur 94-G A5: özet metni `pbkdf2_sha256$<tur>$<hex>` (aynı sütun; tuz kendi sütununda). Öneksiz eski özet = 200 bin tur;
# başarılı girişte önekli güncel turla yeniden yazılır (routers/auth.py `login`).
OZET_ONEK = "pbkdf2_sha256"
ESKI_TUR = 200_000
PBKDF2_TUR = 600_000
_TUR_ALT, _TUR_UST = 1_000, 10_000_000                     # bozuk/aşırı önek reddedilir (DoS ve 0-tur önlenir)


def guncel_tur() -> int:
    """Üretimde PBKDF2_TUR. DENK_PBKDF2_TUR yalnız pytest koşusunda okunur — üretim yolu ortam değişkenini yok sayar."""
    if "pytest" in sys.modules:
        deger = os.environ.get("DENK_PBKDF2_TUR", "")
        if deger.isdigit() and _TUR_ALT <= int(deger) <= _TUR_UST:
            return int(deger)
    return PBKDF2_TUR


# Tur 94-G H1: süreç içinde aynı anda en çok OZET_ESZAMANLI PBKDF2 hesabı (giriş, şifre değiştirme, fabrika sıfırlama,
# kullanıcı ekleme, varsayılan şifre denetimi — hepsi `_ozet`ten geçer). Sıra beklemesi sınırlı; aşınca 429.
OZET_ESZAMANLI = 2
OZET_BEKLEME_SANIYE = 1.0   # kısa: kuyrukta bekleyen istek iş parçacığı havuzunu uzun tutmasın (94-G denetimi)
OZET_MESGUL_METNI = "Sunucu yoğun — birkaç saniye sonra yeniden deneyin"
_ozet_siniri = threading.BoundedSemaphore(OZET_ESZAMANLI)


class OzetMesgul(HTTPException):
    def __init__(self):
        super().__init__(429, OZET_MESGUL_METNI)


def _ozet(password: str, salt: str, tur: int) -> str:
    if not _ozet_siniri.acquire(timeout=OZET_BEKLEME_SANIYE):
        raise OzetMesgul()
    try:
        return hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), tur).hex()
    finally:
        _ozet_siniri.release()


def hash_password(password: str, salt: str = None):
    if salt is None:
        salt = secrets.token_hex(16)
    tur = guncel_tur()
    return salt, f"{OZET_ONEK}${tur}${_ozet(password, salt, tur)}"


def _hex64(s: str) -> bool:
    return len(s) == 64 and all(ch in "0123456789abcdef" for ch in s)


def ozet_turu(stored_hash) -> Optional[int]:
    """Özetin tur sayısı: öneksiz eski özet ESKI_TUR; bozuk/bilinmeyen biçim None."""
    if not isinstance(stored_hash, str) or not stored_hash:
        return None
    if "$" not in stored_hash:
        return ESKI_TUR if _hex64(stored_hash) else None
    parca = stored_hash.split("$")
    if len(parca) != 3 or parca[0] != OZET_ONEK or not parca[1].isascii() or not parca[1].isdigit() \
            or not _hex64(parca[2]):
        return None
    tur = int(parca[1])
    return tur if _TUR_ALT <= tur <= _TUR_UST else None


def verify_password(password: str, salt: str, stored_hash: str) -> bool:
    """Önekli ve öneksiz (eski, 200 bin tur) özeti doğrular; bozuk biçim sessizce False (istisna yok)."""
    tur = ozet_turu(stored_hash)
    if tur is None or not isinstance(salt, str):
        _ozet(password, SAHTE_TUZ, guncel_tur())               # bozuk satırda da aynı maliyet (A2 zamanlama)
        return False
    beklenen = stored_hash if "$" not in stored_hash else stored_hash.split("$", 2)[2]
    return hmac.compare_digest(_ozet(password, salt, tur).encode(), beklenen.encode())   # bytes: ASCII dışı metin istisna atmaz


def yeniden_ozet_gerekli(stored_hash) -> bool:
    """Doğrulanmış özet eski biçimde ya da güncel turun altındaysa True."""
    tur = ozet_turu(stored_hash)
    return tur is not None and ("$" not in stored_hash or tur < guncel_tur())


# Tur 94-G A2: olmayan/pasif kullanıcı adında da aynı PBKDF2 maliyeti ödenir — yanıt süresi hesabın varlığını sızdırmaz
# (kullanım: routers/auth.py `_sifre_dogru_mu`). A5: sahte özet de güncel turla (600 bin) hesaplanır.
SAHTE_TUZ = secrets.token_hex(16)
SAHTE_OZET = f"{OZET_ONEK}${PBKDF2_TUR}${'0' * 64}"


# Tur 94-G H3: "şifre hâlâ varsayılan mı" (açılış denetimi, GET /settings/yayin) sonucu (password_hash, salt) anahtarlı
# önbellekten — özet değişince anahtar değişir, yeniden hesaplanır. Aynı özet için PBKDF2 bir kez.
_VARSAYILAN_TAVAN = 4096
_varsayilan_onbellek: dict = {}
_varsayilan_kilit = threading.Lock()


def varsayilan_sifre_mi(salt, stored_hash) -> bool:
    from app.database import DEFAULT_ADMIN_PASSWORD
    k = (stored_hash, salt)
    with _varsayilan_kilit:
        if k in _varsayilan_onbellek:
            return _varsayilan_onbellek[k]
    sonuc = verify_password(DEFAULT_ADMIN_PASSWORD, salt, stored_hash)
    with _varsayilan_kilit:
        if len(_varsayilan_onbellek) >= _VARSAYILAN_TAVAN:
            _varsayilan_onbellek.clear()
        _varsayilan_onbellek[k] = sonuc
    return sonuc


# ── Oturum ───────────────────────────────────────────────────────────────────

def create_session(user_id: int) -> str:
    """Oturum süresi yayın profiline bağlı: yerel 30 gün, ozel-ag/internet 12 saat."""
    token = secrets.token_hex(32)
    saat = config.current().oturum_saat
    conn = get_db()
    with _veri_disi(conn):
        conn.execute(
            "INSERT INTO sessions(token, user_id, expires_at) "
            "VALUES(?, ?, datetime('now', ?))",
            (token, user_id, f"+{saat} hours"),
        )
        conn.commit()
    conn.close()
    return token


def _veri_disi(conn):
    """T17G: oturum ve denetim kaydı yazımı iş verisi değildir — yazım aynen yapılır, ardından içgörü önbelleğinin
    sürüm damgası (kanıt varsa) taşınır; girişten sonra ilk sayfa önbelleği boşa düşmez. Geç içe aktarma: icgoru
    app.auth'u içe aktarır (döngü)."""
    from app.services.analytics.icgoru import veri_disi_yazim
    return veri_disi_yazim(conn)


def set_session_cookie(response: Response, token: str):
    """Çerez: HttpOnly; SameSite yerel'de lax, ağa açık profillerde strict; Secure SECURE_COOKIES ile."""
    ayar = config.current()
    response.set_cookie(
        "session_token", token,
        httponly=True, samesite=ayar.samesite,
        secure=ayar.guvenli_cerez,
        max_age=ayar.oturum_saat * 3600,
    )


def delete_session(token: str):
    onizleme_bitir(token)
    conn = get_db()
    with _veri_disi(conn):
        conn.execute("DELETE FROM sessions WHERE token=?", (token,))
        conn.commit()
    conn.close()


# ── Bağımlılıklar ─────────────────────────────────────────────────────────────

# ── Profil önizlemesi (Tur 32-A) ────────────────────────────────────────────────────────────────────────────────────
# Yönetici bir profili "o profildeki kullanıcı gibi" görür: oturum anahtarı → önizlenen profil. SALT OKUNUR: önizlemede
# GET dışı her istek 403 (çıkış ve önizlemeden çıkış hariç); require_admin uçları kapalı. BELLEK İÇİ (şema yok):
# süreç yeniden başlarsa önizleme biter ve oturum kendi (yönetici) yetkisine döner — kimseye yeni yetki açılmaz.
# Tur 60-B: kişi bazlı önizleme ("Gözüyle bak" kişiden) — aynı kayıt, ek olarak önizlenen KULLANICI: etkin yetki o
# kullanıcınınki (profil + firma kapsamı + sipariş kapsamı "kendi" ise onun ERP adları + ad gizleme). Salt okunurluk ve
# yönetim uçlarının kapalılığı profil önizlemesiyle AYNI (onizleme_profil_id dolu kalır).
_onizleme_lock = threading.Lock()
_ONIZLEME: dict = {}            # session_token -> (profile_id, kullanici_id | None)
ONIZLEME_SALT_OKUNUR = "Önizleme salt okunur — değişiklik yapmak için önizlemeden çıkın"


def onizleme_baslat(token: str, profil_id: int, kullanici_id: Optional[int] = None):
    with _onizleme_lock:
        _ONIZLEME[token] = (int(profil_id), None if kullanici_id is None else int(kullanici_id))


def onizleme_bitir(token: str):
    """Önizlemeyi bitirir; dönen (profil_id, kullanici_id) ya da None (önizleme yoktu)."""
    with _onizleme_lock:
        return _ONIZLEME.pop(token, None)


def onizleme_profili(token: str):
    with _onizleme_lock:
        k = _ONIZLEME.get(token)
        return k[0] if k is not None else None


def onizleme_kullanicisi(token: str):
    with _onizleme_lock:
        k = _ONIZLEME.get(token)
        return k[1] if k is not None else None


class OnizlemeSaltOkunur(HTTPException):
    def __init__(self):
        super().__init__(403, ONIZLEME_SALT_OKUNUR)


def get_session_user(session_token: str = Cookie(None)):
    """Geçerli oturumun kullanıcısı — şifre değiştirme zorunluluğuna BAKMAZ.
    Yalnız /me ve /change-password kullanır. Önizlemedeki oturumda `onizleme_profil_id` dolu (32-A)."""
    if not session_token:
        raise HTTPException(401, "Giriş yapılmamış")
    conn = get_db()
    row = conn.execute(
        "SELECT u.id, u.username, u.role, u.must_change_password FROM sessions s "
        "JOIN users u ON u.id = s.user_id "
        "WHERE s.token=? AND s.expires_at > datetime('now') AND u.is_active=1 "
        # Profil 30 günlükten 12 saatliğe geçtiyse eski uzun oturumlar da yeni tavana uyar
        "AND s.created_at > datetime('now', ?)",
        (session_token, f"-{config.current().oturum_saat} hours"),
    ).fetchone()
    conn.close()
    if not row:
        raise HTTPException(401, "Oturum süresi dolmuş — tekrar giriş yapın")
    user = dict(row)
    user["onizleme_profil_id"] = onizleme_profili(session_token) if row["role"] == "admin" else None
    user["onizleme_kullanici_id"] = onizleme_kullanicisi(session_token) if row["role"] == "admin" else None
    return user


def get_current_user(request: Request, user: dict = Depends(get_session_user)):
    """Veri uçlarının kapısı: şifresini değiştirmesi gereken kullanıcı geçemez. Önizlemede yalnız okuma (GET/HEAD)."""
    if user.get("must_change_password"):
        raise HTTPException(403, "Devam etmek için şifrenizi değiştirin")
    if user.get("onizleme_profil_id") is not None and request.method not in ("GET", "HEAD"):
        raise OnizlemeSaltOkunur()
    return user


def require_admin(user: dict = Depends(get_current_user)):
    """Yönetici rolü (Yönetici profiliyle EŞ tutulur — app.yetki_profili). Önizlemede yönetim uçları kapalı."""
    if user["role"] != "admin" or user.get("onizleme_profil_id") is not None:
        raise HTTPException(403, "Bu işlem için yönetici yetkisi gerekli")
    return user


# ── Tur 53-P6 (kullanıcı S1=B): verilebilir yönetim izinleri ───────────────────────────────────────────────────────────
# İçe aktarma ve Tanımlar uçları require_admin yerine bu kapıyı taşır: Yönetici (önizlemesiz) her zaman; diğerleri
# rolde anahtar açık VE tam veri kapsamı (yetki_profili.profil_etkin anahtarı tam kapsam yoksa düşürür). Önizlemede
# önizlenen profilin anahtarı (yalnız GET — get_current_user yazmayı zaten kapatır). Silme / komple silme / fabrika
# ayarı / yedek / kullanıcı / rol / hesap kuralı uçları require_admin'de KALIR.
YETKI_DEVRI_YOK = {
    "iceri_aktar": "Bu işlem için rolünüzde 'İçeri aktar' izni gerekli",
    "tanimlar": "Bu işlem için rolünüzde 'Tanımlar' izni gerekli",
}


def _yetki_devri_kapisi(anahtar: str):
    def kapi(user: dict = Depends(get_current_user)):
        if user["role"] == "admin" and user.get("onizleme_profil_id") is None:
            return user
        if anahtar in etkin_yetki(user).acik:
            return user
        from app.yetki_profili import TAM_KAPSAM_GEREKLI
        raise HTTPException(403, f"{YETKI_DEVRI_YOK[anahtar]} ({TAM_KAPSAM_GEREKLI})")
    kapi.__name__ = f"{anahtar}_yetkisi"
    return kapi


iceri_aktar_yetkisi = _yetki_devri_kapisi("iceri_aktar")
tanimlar_yetkisi = _yetki_devri_kapisi("tanimlar")


# ── Etkin yetki (Tur 32-A: TEK kaynak = profil) ──────────────────────────────────────────────────────────────────────

def etkin_yetki(user: dict):
    """Kullanıcının (önizlemede önizlenen profilin) etkin yetkisi — app.yetki_profili.Etkin. Her istekte DB'den:
    profil değişikliği oturum yenilemeden bir sonraki istekte geçerlidir.
    `_etkin` anahtarı yalnız sunucu içinde kurulan bağlam kullanıcısında bulunur (rapor_paylasim.kullanici_sozlugu:
    "onun gözüyle" kesişimi / zamanlanan raporun alıcısı) — kaynak uçların yetki okuması o Etkin'e sabitlenir. Oturumdan
    gelen kullanıcı sözlüğü DB'den kurulur ve bu anahtarı taşımaz."""
    ez = user.get("_etkin")
    if ez is not None:
        return ez
    from app import yetki_profili
    conn = get_db()
    try:
        return yetki_profili.kullanici_etkin(conn, user["id"], user.get("onizleme_profil_id"),
                                             onizleme_uid=user.get("onizleme_kullanici_id"))
    finally:
        conn.close()


def yonetici_mi(user: dict) -> bool:
    """Veri GÖRÜNÜRLÜĞÜ için rol kontrolü (kilit kişi adı, sözlük tam listesi, 'yazabilir' bayrağı…): önizlemede
    önizlenen profilin yöneticiliği, değilse rol (Tur 32-C — önizleme profilden fazlasını göstermez). Yetki VERMEZ:
    yönetim uçlarının kapısı require_admin'dir (önizlemede kapalı)."""
    if user.get("onizleme_profil_id") is not None:
        return etkin_yetki(user).yonetici
    return user.get("role") == "admin"


def okuyan_uid(user: dict) -> int:
    """Tur 60-B2 (KAPI): okuma uçlarındaki "kendi kayıtlarım" kimliği — kişi önizlemesinde ÖNİZLENEN kişi (önizleme =
    o kişinin kendi oturumunun çıktısı: Benim verilerim, kayıtlı görünüm/rapor/liste, Gelen, arama dizini), değilse
    oturumun kullanıcısı. Profil önizlemesinde kişi yok → oturumun kullanıcısı. Yazma uçları önizlemede zaten kapalı."""
    k = user.get("onizleme_kullanici_id")
    if k is not None and user.get("onizleme_profil_id") is not None:
        return int(k)
    return user["id"]


def _etkin_hesapla(user: dict = Depends(get_current_user)):
    return etkin_yetki(user)


class EkranKapali(HTTPException):
    def __init__(self, gereken, detail: Optional[str] = None):
        # Tur 50-C: eksik olan rapor yazma izniyse (yetki_profili.IZIN_NEDENI) gövde nedeni söyler; şekil aynı
        super().__init__(403, detail or "Bu ekran profilinize açık değil")
        self.gereken = list(gereken)


_UC_YOLU: dict = {}             # (id(app), endpoint, yöntem) -> rota yolu


def _uc_anahtari(request: Request) -> Optional[str]:
    """İsteğin eşleme anahtarı "YÖNTEM /yol/{param}" (app.yetki_profili.ESLEME). HEAD → GET."""
    yontem = "GET" if request.method == "HEAD" else request.method
    endpoint = request.scope.get("endpoint")
    k = (id(request.app), endpoint, yontem)
    if k not in _UC_YOLU:
        from fastapi.routing import APIRoute
        for r in request.app.routes:
            if isinstance(r, APIRoute):
                for m in r.methods:
                    _UC_YOLU.setdefault((id(request.app), r.endpoint, m), r.path)
    yol = _UC_YOLU.get(k)
    return f"{yontem} {yol}" if yol else None


def ekran_kapisi(request: Request, etkin=Depends(_etkin_hesapla)):
    """Veri uçlarının EKRAN kapısı (main._auth): uç → ekran eşlemesi (yetki_profili.ESLEME) profilde kapalıysa
    403 + ekran_kapali. Eşlemede olmayan uç KAPALI (fail-closed; detektör testte kırmızı). Kapsam-dışı kayıt 404
    ayrıdır (gölge görünümler) — bu kapı yalnız ekranı/özelliği sorar."""
    from app import yetki_profili as yp
    deger = yp.ESLEME.get(_uc_anahtari(request) or "")
    if deger is None:
        raise EkranKapali([])
    if not yp.kosul_saglanir(deger, etkin.acik):
        raise EkranKapali(yp.gereken_ekranlar(deger), yp.red_nedeni(deger, etkin.acik))
    return etkin


# ── Firma bazlı yetki ────────────────────────────────────────────────────────
# Tek kaynak: izinli_firmalar(user). Zorlama iki katmanlı ve merkezi:
#   1) firma_kapsami (tüm veri router'larının bağımlılığı, main._auth): istekteki company_id izinli
#      değilse 403 (boş sonuç değil — açık ret); izinli kümeyi isteğin bağlamına koyar.
#   2) database.get_db o bağlamla veri tablolarını gölgeleyen görünümler kurar + filters.po_filter
#      `company_id IN (...)` ekler. Bağlam yalnız async bağımlılıkta kurulabilir: eşzamanlı (sync)
#      bağımlılık iş parçacığında kopya bağlamda çalışır, kurduğu değer uca ulaşmaz.

FIRMA_YETKISIZ = "Bu firmanın verisini görme yetkiniz yok"


def izinli_firmalar(user: dict) -> Optional[FrozenSet[int]]:
    """None = tüm firmalar; frozenset = yalnız bu firmalar (boş küme → hiçbir veri). Kaynak: kullanıcının PROFİLİ
    (Tur 32-A; önizlemede önizlenen profil). Her istekte DB'den okunur: yetki değişikliği oturum yenilemeden geçerli.
    Kullanıcı yoksa boş küme."""
    return etkin_yetki(user).firmalar


def sutun_kurallari(user: dict):
    """Sütun bazlı veri yetkisi (Tur 5 F): ((alan, (değer…)), …); () = kısıt yok. Kaynak: PROFİL (Tur 32-A) —
    sipariş tipi kapsamı `evrak_tipi` kuralıdır. Yönetici profili her zaman ()."""
    return etkin_yetki(user).kurallar


# Kural altında HİÇ görünmeyebilen kayıt türleri. Tur 49-Y2 (karar 2026-10-13, karar C): tür, ancak kurallar o türün
# tablosunu BÜTÜNÜYLE kapatıyorsa kapsam dışıdır (filters.tablo_kapali) — alanı tabloda olmayan kural (ör. sipariş tipi →
# teklif/talep) tabloya girmez, kapatmaz. Cari hâlâ her kuralda kapalı. Sessiz boşluk yasak (KAPI, Tur 5 F takip): her
# veri yanıtı X-Veri-Yetkisi başlığı, /me `veri_yetkisi_kapsam_disi` taşır; ekran "veri yetkiniz bu kayıtları
# kapsamıyor" der, "kayıt yok" demez.
KAPSAM_DISI_TURLER = ("teklif", "talep", "cari")
VERI_YETKISI_BASLIGI = "X-Veri-Yetkisi"
SIPARIS_KAPSAMI_BASLIGI = "X-Siparis-Kapsami"      # Tur 53-P6: 409 yanıtında "ad-bagli-degil"
SCOPE_VERI_YETKISI = "denk.veri_yetkisi"
KAPSAM_DISI_NEDEN = {t: f"veri yetkiniz {t} kayıtlarını kapsamıyor (sütun kuralı)" for t in KAPSAM_DISI_TURLER}
# Tur 77 (S2=A): tesis kısıtında cari hiç görünmez; teklif/talep kapsamdaki firmalarda tesisli satır yoksa görünmez
KAPSAM_DISI_TESIS_NEDEN = {"teklif": "veri yetkiniz teklif kayıtlarını kapsamıyor (tesis bilgisi yok)",
                           "talep": "veri yetkiniz talep kayıtlarını kapsamıyor (tesis bilgisi yok)",
                           "cari": "veri yetkiniz cari kayıtlarını kapsamıyor (tesis yetkisi)"}
TESIS_YETKISIZ = "Bu tesisin verisini görme yetkiniz yok"
_BAGLAMDAN = object()


def kapsam_disi(sutun=None, tesis=_BAGLAMDAN) -> tuple:
    """TEK KAYNAK (Tur 5 F denetim B1/B2): sütun kuralı ya da tesis kısıtı altında HİÇ görünmeyen kayıt türleri; ikisi de
    yoksa (). `sutun` / `tesis` verilmezse isteğin bağlamındaki değer (database.aktif_sutun, aktif_tesis). Bu türlerin
    yokluğu "yok / 0 / %100 teklifsiz" diye İDDİA EDİLMEZ: içgörü satırı hesaplanamaz, toplu uç `kapsam_disi` durumu döner."""
    if sutun is None:
        sutun = aktif_sutun()
    if tesis is _BAGLAMDAN:
        tesis = aktif_tesis()
    kural = _kapsam_disi_hesapla(sutun_kurallari_normalle(sutun)) if sutun else ()
    if tesis is None:
        return kural
    tesisli = tesisli_kayit_turleri(tesis)
    return tuple(t for t in KAPSAM_DISI_TURLER if t in kural or t == "cari" or t not in tesisli)


@lru_cache(maxsize=256)
def _kapsam_disi_hesapla(sutun) -> tuple:
    from app.filters import TUR_TABLO, tablo_kapali     # döngüsel içe aktarmayı önler
    return tuple(t for t in KAPSAM_DISI_TURLER if tablo_kapali(sutun, TUR_TABLO[t]))


def kapsam_disi_durumu(tur: str) -> Optional[dict]:
    """Toplu uç yanıtı için {"tur", "neden"}; `tur` görünüyorsa None."""
    if tur not in kapsam_disi():
        return None
    sutun = aktif_sutun()
    kural = sutun and tur in _kapsam_disi_hesapla(sutun_kurallari_normalle(sutun))
    return {"tur": tur, "neden": KAPSAM_DISI_NEDEN[tur] if kural else KAPSAM_DISI_TESIS_NEDEN[tur]}


def veri_yetkisi_basligi(sutun) -> Optional[str]:
    """Kural ya da tesis kısıtı varsa başlık değeri (ASCII JSON): {"alanlar": [...], "kapsam_disi": [...]} (tesis kısıtında
    ayrıca "tesis": true); yoksa None."""
    tesis = aktif_tesis()
    if not sutun and tesis is None:
        return None
    deger = {"alanlar": [a for a, _ in sutun], "kapsam_disi": list(kapsam_disi(sutun))}
    if tesis is not None:
        deger["tesis"] = True
    return json.dumps(deger, ensure_ascii=True, separators=(",", ":"))


def tesis_suzgeci_denetle(conn, alanlar) -> None:
    """`?f=tesis:<id>`: kimlik kullanıcının görünür kümesinde (gölge `tesisler`) değilse 403; var olmayan kimlik de aynı 403
    (varlık sızmaz, firma kuralı). Firma emsali: kısıtsız kullanıcıda denetim yok. `conn` gölge görünümlü olmalı."""
    if aktif_izinli() is None and aktif_tesis() is None:
        return
    istenen = {d for s in alanlar if s.alan == "tesis" for d in s.degerler}
    if istenen and istenen - {str(r[0]) for r in conn.execute("SELECT id FROM tesisler")}:
        raise HTTPException(403, TESIS_YETKISIZ)


def _izinli_hesapla(etkin=Depends(_etkin_hesapla)):
    return etkin.firmalar


def _sutun_hesapla(etkin=Depends(_etkin_hesapla)):
    return etkin.kurallar


async def firma_kapsami(request: Request, izinli=Depends(_izinli_hesapla), sutun=Depends(_sutun_hesapla),
                        etkin=Depends(_etkin_hesapla)):
    """Veri uçlarının firma kapısı (main._auth). company_id sorgu parametresi izinli değilse 403.
    Sütun bazlı veri yetkisi de BURADA bağlama konur: firma yetkisinin uygulandığı her uç (gölge görünümler +
    po_filter) sütun kuralını da uygular — ayrı kapı yok, unutulamaz."""
    if izinli is not None:
        for v in request.query_params.getlist("company_id"):
            try:
                cid = int(v)
            except (TypeError, ValueError):
                # "12.0" gibi değerleri FastAPI 12'ye çevirir → açık ret atlanmasın (taze-göz bulgusu)
                try:
                    f = float(v)
                except (TypeError, ValueError):
                    continue      # gerçekten geçersiz: uç doğrulaması 422 verir
                if f != f or f in (float("inf"), float("-inf")):
                    continue
                cid = int(f)
            if cid and cid not in izinli:
                raise HTTPException(403, FIRMA_YETKISIZ)
    firma_kapsami_ayarla(izinli)
    sutun_kapsami_ayarla(sutun)
    # Tur 53-P5: satınalmacı adı anahtarı kapalıysa gölge görünüm adı NULL'lar (uçların alan çıkarmasına ikinci kilit)
    from app.yetki_profili import satinalmaci_gorur
    satinalmaci_kapsami_ayarla(not satinalmaci_gorur(etkin.acik))
    # Tur 53-P6 (S2=B): "Siparişler: yalnız kendi" — gölge görünüm yalnız bağlı ERP adlarının siparişlerini gösterir.
    # Bağlı ad YOKSA sessiz boş liste yerine 409 + neden (pano yalan söylemez: Özet/Analiz de siparişten türer)
    kendi = etkin.siparis_adlari()
    siparis_kapsami_ayarla(kendi)
    # Tur 77: tesis kapsamı görünümlerden (get_db) ve `?f=` doğrulamasından (filters.alan_suzgec_kapsami) ÖNCE bağlamda
    tesis_kapsami_ayarla(etkin.tesisler)
    if kendi is not None and not kendi:
        from app.yetki_profili import ERP_ADI_BAGLI_DEGIL
        raise HTTPException(409, ERP_ADI_BAGLI_DEGIL, headers={SIPARIS_KAPSAMI_BASLIGI: "ad-bagli-degil"})
    baslik = veri_yetkisi_basligi(sutun)
    if baslik:
        # Dosya yanıtları (Excel/CSV) Response'u kendisi kurar → başlığı ASGI katmanı (main.YayinKatmani) ekler
        request.scope[SCOPE_VERI_YETKISI] = baslik
    return izinli


# ── Giriş denemesi sınırı ────────────────────────────────────────────────────
# İKİ kilit, ikisi de 10 dk pencere / 10 dk kilit:
#   1) kullanıcı adı + IP: 5 hata → o adı o IP'den kilitler (bir kişinin hatası herkesi kilitlemesin)
#   2) yalnız kullanıcı adı (IP'den BAĞIMSIZ): 8 hata → o ad HER yerden kilitli. IP değiştirerek
#      (ya da elle `uvicorn` ile vekil başlığı kovasından) deneme tavanı 8'i geçemez (KAPI kararı).
# Kilitliyken doğru şifre de reddedilir. Hak şifre denetiminden ÖNCE iki sayaçtan birden, tek kilit
# altında atomik ayrılır. BELLEK İÇİ: süreç yeniden başlarsa sayaçlar ve kilitler SIFIRLANIR (bilinçli
# sadelik; tek süreçli uvicorn için yeterli, çok süreçli dağıtımda her süreç kendi sayacını tutar).

#   3) Tur 94-G H1: yalnız IP (kullanıcı adına BAKMAZ): 10 dk içinde IP_HAK hata/süren deneme → o IP'den şifre
#      denetimi yapılmaz (kayan pencere). Rastgele adlarla PBKDF2 yaktırma tavanı. Yerel istekte eşik YEREL_IP_HAK.

GIRIS_HAK = 5
KULLANICI_HAK = 8
IP_HAK = 20
YEREL_IP_HAK = 60
KILIT_SANIYE = 10 * 60
_giris_lock = threading.Lock()
_giris_hata: dict = {}      # (kullanıcı_adı, ip) -> [hata/ayrılmış hak zamanları]
_giris_kilit: dict = {}     # (kullanıcı_adı, ip) -> kilidin bittiği zaman
_ad_hata: dict = {}         # kullanıcı_adı -> [hata/ayrılmış hak zamanları]
_ad_kilit: dict = {}        # kullanıcı_adı -> kilidin bittiği zaman
_ip_hata: dict = {}         # ip -> [hata/ayrılmış hak zamanları] (H1)


def kilit_hatasi(kalan: int, sebep: str = "kilitli"):
    dk = max(1, (kalan + 59) // 60)
    if sebep == "kullanici_kilidi":
        return HTTPException(429, f"Çok fazla hatalı deneme — bu kullanıcı adı {dk} dakika kilitli")
    if sebep == "ip_kilidi":
        return HTTPException(429, f"Çok fazla hatalı deneme — bu cihazdan {dk} dakika giriş kapalı")
    return HTTPException(429, f"Çok fazla hatalı deneme — bu hesap bu cihazdan {dk} dakika kilitli")


def _ip_k(ip: str) -> str:
    return ip or "?"


def _ip_kalan(ip: str, yerel: bool, now) -> int:
    """IP kovası doluysa en eski kaydın düşmesine kalan saniye, değilse 0 (kilit altında çağrılır)."""
    hak = YEREL_IP_HAK if yerel else IP_HAK
    z = _pencere(_ip_hata, _ip_k(ip), now)
    return int(z[-hak] + KILIT_SANIYE - now) + 1 if len(z) >= hak else 0


def _ad(username: str) -> str:
    return (username or "").strip().casefold()


def _anahtar(username: str, ip: str):
    return (_ad(username), ip or "?")


def _kalan(kilit: dict, k, now) -> int:
    bitis = kilit.get(k)
    if bitis and bitis > now:
        return int(bitis - now) + 1
    kilit.pop(k, None)
    return 0


def _pencere(hata: dict, k, now) -> list:
    return [t for t in hata.get(k, []) if t > now - KILIT_SANIYE]


def _budama(hata: dict, now):
    if len(hata) > 10_000:           # bellek tavanı: eskimiş kayıtları at
        for key in [key for key, v in hata.items() if not v or v[-1] < now - KILIT_SANIYE]:
            hata.pop(key, None)


def giris_kilitli_mi(username: str, ip: str, yerel: bool = False) -> int:
    """Kullanıcı adı (her IP'den) ya da kullanıcı adı+IP kilitliyse kalan saniye, değilse 0.
    yerel=True (Tur 94-G A4: istek programın kurulu olduğu bilgisayardan) → kullanıcı adı kilidi sayılmaz."""
    now = time.monotonic()
    with _giris_lock:
        ad = 0 if yerel else _kalan(_ad_kilit, _ad(username), now)
        return max(ad, _kalan(_giris_kilit, _anahtar(username, ip), now), _ip_kalan(ip, yerel, now))


def giris_hakki_ayir(username: str, ip: str, yerel: bool = False):
    """Şifre DENETLENMEDEN ÖNCE deneme hakkı ayırır. Dönen (kalan_saniye, sebep, damga):
    hak ayrıldıysa (0, None, damga); reddedildiyse (kalan, 'kullanici_kilidi' | 'kilitli', None).
    Süren denemeler de hak sayılır → eşzamanlı yağmurda en çok 5 (aynı IP) / 8 (tüm IP'ler) doğrulama.
    Tur 94-G A4: yerel=True → kullanıcı adı kilidi (ağdan doldurulabilen) uygulanmaz ve beslenmez; ağdan biri
    yöneticiyi kendi bilgisayarından dışarıda bırakamaz. Kullanıcı adı + IP kilidi (5 hata) yerelde de geçerli."""
    now = time.monotonic()
    a, k = _ad(username), _anahtar(username, ip)
    with _giris_lock:
        _budama(_ip_hata, now)
        kalan = _ip_kalan(ip, yerel, now)              # H1: ada bakmadan, özetten önce
        if kalan:
            return kalan, "ip_kilidi", None
        kalan = 0 if yerel else _kalan(_ad_kilit, a, now)
        if kalan:
            return kalan, "kullanici_kilidi", None
        kalan = _kalan(_giris_kilit, k, now)
        if kalan:
            return kalan, "kilitli", None
        _budama(_giris_hata, now)
        _budama(_ad_hata, now)
        ad_z, ip_z = _pencere(_ad_hata, a, now), _pencere(_giris_hata, k, now)
        if not yerel and len(ad_z) >= KULLANICI_HAK:
            _ad_hata[a] = ad_z
            return KILIT_SANIYE, "kullanici_kilidi", None
        if len(ip_z) >= GIRIS_HAK:
            _giris_hata[k] = ip_z
            return KILIT_SANIYE, "kilitli", None
        if not yerel:
            _ad_hata[a] = ad_z + [now]
        _giris_hata[k] = ip_z + [now]
        _ip_hata[_ip_k(ip)] = _pencere(_ip_hata, _ip_k(ip), now) + [now]
        return 0, None, now


def giris_hatasi_kaydet(username: str, ip: str, yerel: bool = False):
    """Ayrılan hak hatalı çıktı (hak zaten sayıldı). Eşik dolduysa kilidi başlatır.
    Dönen: 'kullanici_kilidi' | 'kilitli' (kilit etkin) ya da None. yerel=True → kullanıcı adı kilidi bildirilmez."""
    now = time.monotonic()
    a, k = _ad(username), _anahtar(username, ip)
    with _giris_lock:
        if len(_pencere(_ad_hata, a, now)) >= KULLANICI_HAK:
            _ad_kilit[a] = now + KILIT_SANIYE
            _ad_hata.pop(a, None)
        if len(_pencere(_giris_hata, k, now)) >= GIRIS_HAK:
            _giris_kilit[k] = now + KILIT_SANIYE
            _giris_hata.pop(k, None)
        if not yerel and _kalan(_ad_kilit, a, now):
            return "kullanici_kilidi"
        if _kalan(_giris_kilit, k, now):
            return "kilitli"
        if _ip_kalan(ip, yerel, now):
            return "ip_kilidi"
        return None


def _damga_cikar(hata: dict, k, damga) -> None:
    z = hata.get(k)
    if z and damga in z:
        z.remove(damga)


def giris_basarili(username: str, ip: str, damga=None):
    """Doğru şifre: kullanıcı+IP sayacı sıfırlanır; kullanıcı adı ve IP sayacından yalnız BU denemenin
    ayrılan hakkı geri verilir (başka IP'lerden / başka adlarla süren tahmin serisi sıfırlanmasın)."""
    with _giris_lock:
        _giris_hata.pop(_anahtar(username, ip), None)
        _damga_cikar(_ad_hata, _ad(username), damga)
        _damga_cikar(_ip_hata, _ip_k(ip), damga)


def giris_hakki_iade(username: str, ip: str, damga) -> None:
    """H1: şifre denetlenemedi (OzetMesgul) — ayrılan hak üç sayaçtan geri verilir (hata sayılmaz)."""
    with _giris_lock:
        _damga_cikar(_giris_hata, _anahtar(username, ip), damga)
        _damga_cikar(_ad_hata, _ad(username), damga)
        _damga_cikar(_ip_hata, _ip_k(ip), damga)


def giris_sayaclarini_sifirla():
    """Testler için."""
    with _giris_lock:
        _giris_hata.clear()
        _giris_kilit.clear()
        _ad_hata.clear()
        _ad_kilit.clear()
        _ip_hata.clear()


# ── Denetim kaydı (audit_log) ────────────────────────────────────────────────
# Şifre, çerez, oturum anahtarı, ERP sırrı detail'e ASLA yazılmaz: çağıran koymasa bile anahtar adı
# bu listeye uyan alanlar kayıttan önce "[gizli]" ile değiştirilir.

_GIZLI_PARCALAR = ("password", "passwd", "parola", "sifre", "şifre", "token", "cookie", "secret",
                   "sırrı", "sirri", "credential", "api_key", "apikey", "authorization")
_GIZLI_TAM = {"sir", "sır", "key", "pw", "pass"}


def _gizli_anahtar(k) -> bool:
    k = str(k).lower()
    return k in _GIZLI_TAM or any(p in k for p in _GIZLI_PARCALAR)


def _temizle(v):
    if isinstance(v, dict):
        return {k: ("[gizli]" if _gizli_anahtar(k) else _temizle(x)) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_temizle(x) for x in v]
    return v


GUVENILMEYEN_IP = "vekil-basligi-guvenilmedi"


def istemci_ip(request: Request) -> str:
    """Kilit ve denetim için istemci adresi. X-Forwarded-For'a YALNIZ uygulamanın kendi kararıyla
    (internet profili + denk.ini güvenilen vekil, bkz. main.YayinKatmani) inanılır. Sunucu (çıplak
    `uvicorn app.main:app`, --no-proxy-headers olmadan) adresi XFF'den yeniden yazdıysa gerçek soket
    adresi kaybolmuştur; o zaman tüm bu istekler TEK ortak kovaya düşer — XFF döndürerek kilit aşılamaz."""
    if request is None:
        return None
    if request.scope.get("denk.dis_vekil_yazdi"):
        return GUVENILMEYEN_IP
    return request.client.host if request.client else None


_YEREL_IP = frozenset({"127.0.0.1", "::1", "::ffff:127.0.0.1"})


def _host_adi(deger: str) -> str:
    """'ad:9000' · '[::1]:9000' · '1.2.3.4' → küçük harf ad (port ve köşeli ayraç atılır)."""
    d = (deger or "").strip().lower()
    if d.startswith("["):
        return d[1:d.find("]")] if "]" in d else d
    return d.rsplit(":", 1)[0] if d.count(":") == 1 else d


def yerel_istek_mi(request: Request) -> bool:
    """Tur 94-C: istek BU bilgisayardan mı (ilk açılış kurulumu ve kurulum öncesi varsayılan hesap girişi için TEK kapı).
    internet profili → her zaman hayır. İstemci adresi 127.0.0.1 / ::1 / makinenin kendi IPv4'lerinden biri olmalı;
    Host başlığı localhost / 127.0.0.1 / ::1 / bilgisayar adı / kendi IPv4 (DNS rebinding: başka alan adı reddedilir);
    Origin varsa Host'la aynı olmalı (başka sitenin sayfası istek atamaz)."""
    import socket
    from urllib.parse import urlsplit
    if request is None or config.current().profil == "internet":
        return False
    ip = istemci_ip(request)
    kendi = set(config._ipv4_adresleri())
    if ip not in _YEREL_IP and ip not in kendi:
        return False
    host = (request.headers.get("host") or "").strip().lower()
    izinli = {"localhost", "127.0.0.1", "::1"} | kendi
    try:
        izinli.add(socket.gethostname().lower())
    except OSError:
        pass
    if _host_adi(host) not in izinli:
        return False
    origin = request.headers.get("origin")
    if origin is not None:
        try:
            if urlsplit(origin).netloc.lower() != host:
                return False
        except ValueError:
            return False
    return True


# Saklama: en çok 365 gün VE en çok 200.000 satır. Her yazımda ucuz kontrol (ts indeksi + birincil
# anahtar aralığı) — ayrı zamanlayıcı gerekmez. Satır tavanı id aralığıyla uygulanır (kayıtlar yalnız
# eklenir, ortadan silinmez; en yeni SAKLAMA_SATIR kayıt kalır).
SAKLAMA_GUN = 365
SAKLAMA_SATIR = 200_000


def _json(detail) -> str:
    return json.dumps(_temizle(detail or {}), ensure_ascii=False, default=str)


def _kayit_ekle(request, action, user, username, target, detail, ok) -> int:
    zb = (user or {}).get("_zamanlama")
    if isinstance(zb, dict):
        # Zamanlanmış koşu bağlamı (yalnız sunucu içinde kurulur — rapor_paylasim.kullanici_sozlugu; oturumdan gelen
        # kullanıcı sözlüğü DB'nin sabit sütunlarından kurulur, bu anahtarı taşımaz): kayıt ALICI adına yazılmaz (alıcı
        # bakmadı); eylem biriktirilir, koşu sonunda kurucu adına tek "zamanlanmis_kosu" kaydı düşer.
        zb.setdefault("eylemler", []).append(action)
        return 0
    if (user or {}).get("_gozuyle"):           # "onun gözüyle": kayıt BAKANA, hedef ayrıntıda (rapor_paylasim)
        detail = dict(detail or {}, onun_gozuyle=user["_gozuyle"])
    conn = get_db()
    try:
        with _veri_disi(conn):
            cur = conn.execute(
                "INSERT INTO audit_log(user_id, username, ip, action, target, detail, ok) "
                "VALUES(?,?,?,?,?,?,?)",
                ((user or {}).get("id"), (username or (user or {}).get("username") or "")[:200] or None,
                 istemci_ip(request), action, None if target is None else str(target),
                 _json(detail), 1 if ok else 0),
            )
            kid = cur.lastrowid
            conn.execute("DELETE FROM audit_log WHERE ts < datetime('now', ?)", (f"-{SAKLAMA_GUN} days",))
            conn.execute("DELETE FROM audit_log WHERE id <= ? - ?", (kid, SAKLAMA_SATIR))
            conn.commit()
        return kid
    finally:
        conn.close()


def denetim(request: Request, action: str, *, user: dict = None, username: str = None,
            target=None, detail: dict = None, ok: bool = True):
    """Kişisel eylem kaydı (giriş/çıkış/şifre değişimi/dışa aktarma). Kayıt yazılamazsa asıl işlem
    DÜŞMEZ; hata günlüğe (log) yazılır. Yönetim eylemleri için: yonetim_denetimi (fail-closed)."""
    try:
        _kayit_ekle(request, action, user, username, target, detail, ok)
    except Exception:
        _log.exception("Denetim kaydı yazılamadı: %s", action)


class _Kayit:
    def __init__(self, kid: int, target, detail):
        self.id = kid
        self.target = target
        self.detail = dict(detail or {})
        self.ok = True


DENETIM_YAZILAMADI = ("İşlem YAPILMADI — denetim kaydı yazılamıyor (veritabanı/disk sorunu). "
                      "Yönetim işlemleri kayıt tutulamadan yapılmaz; sistem yöneticisine haber verin.")


@contextmanager
def yonetim_denetimi(request: Request, action: str, *, user: dict, target=None, detail: dict = None):
    """Yönetim eylemi kaydı — FAIL-CLOSED: işlemden ÖNCE 'basliyor' kaydı yazılamazsa 503 ve işlem
    yapılmaz. Blok bitince aynı satır sonuçla güncellenir (ok, detail); blokta istisna → ok=0 + hata.
    Süreç yarıda ölürse satır ok=0 / asama=basliyor olarak kalır (yarım kalan işlem görünür)."""
    try:
        kid = _kayit_ekle(request, action, user, None, target,
                          dict(detail or {}, asama="basliyor"), ok=False)
    except Exception:
        _log.exception("Denetim kaydı yazılamadı, yönetim işlemi durduruldu: %s", action)
        raise HTTPException(503, DENETIM_YAZILAMADI)
    k = _Kayit(kid, target, detail)
    try:
        yield k
    except HTTPException as e:
        k.ok = False
        k.detail["hata"] = str(e.detail)[:500]
        raise
    except BaseException as e:
        k.ok = False
        k.detail["hata"] = type(e).__name__
        raise
    finally:
        try:
            conn = get_db()
            try:
                with _veri_disi(conn):
                    conn.execute(
                        "UPDATE audit_log SET ok=?, target=?, detail=? WHERE id=?",
                        (1 if k.ok else 0, None if k.target is None else str(k.target),
                         _json(dict(k.detail, asama="bitti")), k.id))
                    conn.commit()
            finally:
                conn.close()
        except Exception:
            _log.exception("Denetim kaydı sonucu yazılamadı: %s #%s", action, kid)


def disa_aktarma_denetimi(request: Request, user: dict, satir: int):
    """Dışa aktarma kaydı: hangi liste, hangi filtre ANAHTARLARI dolu, kaç satır. Filtre DEĞERLERİ
    (arama metni, tedarikçi adı…) yazılmaz. Kayıt yazılamazsa indirme sürer (kişisel eylem)."""
    dolu = sorted({k for k, v in request.query_params.multi_items() if str(v).strip() != ""})
    denetim(request, "disa_aktarma", user=user, target=request.url.path,
            detail={"filtreler": dolu, "satir": satir})
