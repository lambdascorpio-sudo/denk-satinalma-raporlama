"""
Veritabanı yedeği ve geri dönüş (KADEME: AĞIR — veri yüzeyi).

Tutarlılık: dosya KOPYALANMAZ. WAL modunda ana dosya + -wal ayrı durur; dosya kopyası yarım
işlem yakalayabilir. Yedek SQLite online backup API'si (`sqlite3.Connection.backup`) ile alınır:
kaynağın tek bir tutarlı anlık görüntüsünü sayfa sayfa kopyalar.

Konum: `<DB dizini>/yedekler/procurement-YYYYMMDD-HHMMSS-<sebep>.db`
Elle silme (Tur 18A): `delete_backups` — yalnız yönetici ucu çağırır; en yeni yedek silinmez; ad `resolve_backup`tan geçer.
Saklama (Tur 17F): `saklama_plani` — elle/adlandırılmış yedek hiç silinmez; otomatik yedeklerden en yeni
KEEP_COUNT + son GUNLUK_GUN günün her birinin en son yedeği kalır; toplam MAX_TOTAL_BYTES tavanı yalnız otomatik
yedekleri (eskiden yeniye) budar.

Eşzamanlılık: geri dönüş sürerken içe aktarma reddedilir, içe aktarma sürerken geri dönüş
reddedilir (`BusyError` → 409). Diğer okumalar/yazmalar SQLite kilidiyle (busy_timeout) bekler.
"""
import json
import os
import re
import shutil
import sqlite3
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import datetime

from app import database

BACKUP_DIR_NAME = "yedekler"
KEEP_COUNT = 10                      # en yeni N yedek (otomatik dahil) her zaman kalır
GUNLUK_GUN = 14                      # son 14 günün her birinin EN SON yedeği kalır
MAX_TOTAL_BYTES = 1024 ** 3          # 1 GB — yalnız otomatik yedekleri budar
# Uygulamanın KENDİ aldığı yedek sebepleri: saklama kuralı yalnız bunlara uygulanır. Başka her sebep (elle,
# "tur16-oncesi" gibi adlandırılmış bakım yedeği) bir insanın bilerek aldığı yedektir → hiç silinmez.
OTOMATIK_SEBEP = re.compile(r"^(ice-aktarma(-[a-z0-9_-]+)?|zenginlestirme|geri-donus-oncesi"
                            r"|oncesi-(geri-al|sil|sifirla|fabrika))$")
BUSY_TIMEOUT_MS = 10_000

# procurement-20260925-143012-ice-aktarma-orders_sa.db  (aynı saniyede ikincisi: ...-143012_2-...)
# 18G: `\Z` (`$` değil) — `$` sondaki tek satır sonunu kabul ederdi ("….db" + satır sonu geçerli ad sayılıyordu).
_NAME_RE = re.compile(r"^procurement-(\d{8})-(\d{6})(?:_(\d{1,4}))?-([a-z0-9_]+(?:-[a-z0-9_]+)*)\.db\Z")
_REASON_CLEAN = re.compile(r"[^a-z0-9_-]+")

# ── Hatalar ──────────────────────────────────────────────────────────────────


class BackupError(Exception):
    """Yedek alınamadı / geri dönüş yapılamadı (sunucu tarafı)."""


class BusyError(Exception):
    """Çakışan bakım işlemi (geri dönüş ↔ içe aktarma)."""


class InvalidNameError(Exception):
    """Yedek adı geçersiz (yol kaçışı / desen dışı)."""


class NotFoundError(Exception):
    """Yedek dosyası yok."""


# ── Eşzamanlılık kapısı ──────────────────────────────────────────────────────

_state_lock = threading.Lock()
_restoring = False
_active_imports = 0


@contextmanager
def import_guard():
    """İçe aktarma bu blok içinde koşar; geri dönüş sürüyorsa BusyError."""
    global _active_imports
    with _state_lock:
        if _restoring:
            raise BusyError("Geri dönüş sürüyor — içe aktarma şu an yapılamaz, biraz sonra deneyin")
        _active_imports += 1
    try:
        yield
    finally:
        with _state_lock:
            _active_imports -= 1


@contextmanager
def _restore_guard():
    global _restoring
    with _state_lock:
        if _restoring:
            raise BusyError("Başka bir geri dönüş zaten sürüyor")
        if _active_imports:
            raise BusyError("İçe aktarma sürüyor — geri dönüş şu an yapılamaz, biraz sonra deneyin")
        _restoring = True
    try:
        yield
    finally:
        with _state_lock:
            _restoring = False


def bakim_kilidi():
    """Veri yönetimi (Tur 14F: geri al / sil / sıfırla / fabrika) de bakım işlemidir: geri dönüşle aynı kapıdan
    geçer — içe aktarma sürerken başlamaz, sürerken içe aktarma ve geri dönüş reddedilir (BusyError → 409)."""
    return _restore_guard()


# ── Yardımcılar ──────────────────────────────────────────────────────────────


def backup_dir() -> str:
    # DB_PATH her çağrıda modülden okunur (testler onu geçici dizine çevirir)
    return os.path.join(os.path.dirname(os.path.abspath(database.DB_PATH)), BACKUP_DIR_NAME)


def _clean_reason(reason: str) -> str:
    r = _REASON_CLEAN.sub("-", (reason or "elle").lower()).strip("-")
    r = re.sub(r"-{2,}", "-", r)
    return r or "elle"


def _parse(name: str):
    m = _NAME_RE.match(name)
    if not m:
        return None
    try:
        ts = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
    except ValueError:
        return None
    return ts, m.group(4), int(m.group(3) or 1)


def _entries():
    """Desene uyan yedekler, en yeni önce: [(name, path, ts, reason, size, (mtime_ns, sayac))].
    Sıra (Tur 18E3): addaki saniye → dosyanın GERÇEK oluşturma zamanı (mtime) → aynı sebebin `_N` sayacı → ad.
    `_N` sayacı yalnız AYNI sebebin aynı saniyedeki ikinci yedeğini ayırır; sebepler arası sıra söylemez — eskiden
    mtime'dan önce geldiği için aynı saniyedeki `_2` otomatik yedek, ondan SONRA alınan elle yedekten "yeni" sayılıyordu
    ("en yeni" etiketi, en yeni silinemez, saklama koruması yanlış yedeğe gidiyordu)."""
    d = backup_dir()
    if not os.path.isdir(d):
        return []
    out = []
    for name in os.listdir(d):
        parsed = _parse(name)
        path = os.path.join(d, name)
        if not parsed or not os.path.isfile(path):
            continue
        st = os.stat(path)
        out.append((name, path, parsed[0], parsed[1], st.st_size, (st.st_mtime_ns, parsed[2])))
    out.sort(key=lambda e: (e[2], e[5], e[0]), reverse=True)
    return out


def list_backups():
    return [
        {"name": n, "created_at": ts.isoformat(), "reason": reason, "size": size}
        for n, _p, ts, reason, size, _m in _entries()
    ]


def korunur_mu(reason: str) -> bool:
    """Elle / adlandırılmış yedek (uygulamanın otomatik sebeplerinden biri değil) saklama kuralıyla silinmez."""
    return not OTOMATIK_SEBEP.match(reason or "")


def saklama_plani(entries, simdi=None, protect=()):
    """Saf hesap: silinecek yedekler (dosyaya dokunmaz). `entries` `_entries()` biçiminde, en yeni önce.
    Kalan: en yeni yedek · `protect` · elle/adlandırılmış (korunur_mu) · en yeni KEEP_COUNT · son GUNLUK_GUN
    takvim gününün her birinin en son yedeği. Sonra toplam MAX_TOTAL_BYTES aşılıyorsa kalan OTOMATİK yedekler
    eskiden yeniye düşer (en yeni, protect ve elle yedekler hiçbir koşulda silinmez)."""
    simdi = simdi or datetime.now()
    protect = set(protect)
    kalan, sert, gunler = [], set(), set()
    sil = []
    for i, e in enumerate(entries):
        name, _p, ts, reason, _size, _m = e
        gun = ts.date()
        gunun_sonu = gun not in gunler
        gunler.add(gun)
        if i == 0 or name in protect or korunur_mu(reason):
            sert.add(name)
            kalan.append(e)
        elif i < KEEP_COUNT or (gunun_sonu and 0 <= (simdi.date() - gun).days < GUNLUK_GUN):
            kalan.append(e)
        else:
            sil.append(e)
    toplam = sum(e[4] for e in kalan)
    for e in reversed(kalan):                 # disk tavanı: eskiden yeniye, yalnız otomatik
        if toplam <= MAX_TOTAL_BYTES:
            break
        if e[0] in sert:
            continue
        sil.append(e)
        toplam -= e[4]
    sil.sort(key=lambda e: (e[2], e[5], e[0]), reverse=True)
    return sil


def apply_retention(protect=()) -> int:
    """`saklama_plani`nın seçtiği yedekleri siler. Dönen: silinen dosya sayısı."""
    deleted = 0
    for _name, path, _ts, _r, _size, _m in saklama_plani(_entries(), protect=protect):
        try:
            os.remove(path)
            deleted += 1
        except OSError:
            pass  # silinemeyen eski yedek bir sonraki turda tekrar denenir
    return deleted


def resolve_backup(name: str) -> str:
    """Kullanıcıdan gelen adı güvenli yola çevirir. Yol kaçışı → InvalidNameError."""
    if (not name or "/" in name or "\\" in name or ".." in name or ":" in name
            or os.path.isabs(name) or os.path.basename(name) != name or not _parse(name)):
        raise InvalidNameError("Geçersiz yedek adı")
    d = os.path.realpath(backup_dir())
    path = os.path.realpath(os.path.join(d, name))
    if os.path.dirname(path) != d:
        raise InvalidNameError("Geçersiz yedek adı")
    if not os.path.isfile(path):
        raise NotFoundError("Yedek bulunamadı")
    return path


class ProtectedError(Exception):
    """Silinemeyen yedek (Tur 18A: en yeni yedek — geri dönüş noktası kalır)."""


def silme_plani(names) -> list:
    """Elle silme (Tur 18A) — DOSYAYA DOKUNMAZ. Sıra: boş seçim / her ad `resolve_backup` ile (yol kaçışı →
    InvalidNameError, yok → NotFoundError) → en yeni yedek listede mi (ProtectedError). Hep ya da hiç: bir ad
    bile geçmezse hiçbir dosya silinmez. Dönen: [(ad, yol, boyut)] — tekrarlar bir kez, istek sırasıyla."""
    if not names:
        raise InvalidNameError("Silinecek yedek seçilmedi")
    adlar = list(dict.fromkeys(names))
    yollar = [(ad, resolve_backup(ad)) for ad in adlar]
    entries = _entries()
    if entries and entries[0][0] in adlar:
        raise ProtectedError("En yeni yedek silinemez — geri dönüş noktası olarak kalır")
    return [(ad, p, os.path.getsize(p)) for ad, p in yollar]


def delete_backups(names) -> dict:
    """Seçilen yedekleri siler (elle). Bakım kapısından geçer: geri dönüş / geri al / içe aktarma o anda bir yedeği
    okuyor olabilir (BusyError → 409). Ad seçimi `_CREATE_LOCK` altında: "en yeni" kontrolü ile paralel yeni yedek
    yarışmaz. Silinemeyen dosya (işletim sistemi kilidi) ayrı listelenir, sessizce yutulmaz."""
    with _restore_guard(), _CREATE_LOCK:
        plan = silme_plani(names)
        silinen, silinemeyen, bayt = [], [], 0
        for ad, path, size in plan:
            try:
                os.remove(path)
            except OSError as e:
                silinemeyen.append({"ad": ad, "hata": str(e)[:200]})
                continue
            silinen.append(ad)
            bayt += size
    return {"silinen": silinen, "adet": len(silinen), "bosalan_bayt": bayt, "silinemeyen": silinemeyen}


def _ro_uri(path: str) -> str:
    p = path.replace("\\", "/").replace("%", "%25").replace("?", "%3f").replace("#", "%23")
    return "file:" + p + "?mode=ro"


def _connect(path: str, readonly: bool = False) -> sqlite3.Connection:
    if readonly:
        conn = sqlite3.connect(_ro_uri(path), uri=True, timeout=BUSY_TIMEOUT_MS / 1000)
    else:
        conn = sqlite3.connect(path, timeout=BUSY_TIMEOUT_MS / 1000)
    conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
    return conn


# ── Yedek ────────────────────────────────────────────────────────────────────


_CREATE_LOCK = threading.RLock()


def create_backup(reason: str = "elle", protect=()) -> dict:
    """Canlı veritabanının tutarlı yedeğini alır. Başarısızlıkta BackupError (yarım dosya kalmaz).
    Ad seçimi + yazma kilit altında: aynı saniyede paralel çağrılar aynı adı seçip birbirini
    ezmesin (taze-göz bulgusu; 4 paralel çağrıda 3 yedek sessizce kayboluyordu)."""
    with _CREATE_LOCK:
        return _create_backup_locked(reason, protect)


def _create_backup_locked(reason: str, protect) -> dict:
    started = time.perf_counter()
    src_path = database.DB_PATH
    if not os.path.isfile(src_path):
        raise BackupError("Veritabanı dosyası bulunamadı")
    reason = _clean_reason(reason)
    d = backup_dir()
    tmp = None
    try:
        os.makedirs(d, exist_ok=True)
        if not os.path.isdir(d):
            raise BackupError("Yedek dizini oluşturulamadı")
        # Kaba disk kontrolü: yedek en fazla canlı DB (+wal) kadar yer tutar
        need = os.path.getsize(src_path)
        if os.path.isfile(src_path + "-wal"):
            need += os.path.getsize(src_path + "-wal")
        if shutil.disk_usage(d).free < need * 1.1 + 1024 * 1024:
            raise BackupError("Diskte yedek için yeterli boş alan yok")

        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        name = f"procurement-{stamp}-{reason}.db"
        n = 2
        while os.path.exists(os.path.join(d, name)):   # aynı saniyede ikinci yedek
            name = f"procurement-{stamp}_{n}-{reason}.db"
            n += 1
        final = os.path.join(d, name)
        # desene uymaz → listede görünmez; rastgele ek: aynı saniyede paralel iki yedek
        # (çift tıklama) aynı .part dosyasına yazmasın (taze-göz bulgusu, WinError 32)
        tmp = os.path.join(d, f".{name}.{uuid.uuid4().hex[:8]}.part")

        src = _connect(src_path)
        try:
            dst = sqlite3.connect(tmp)
            try:
                src.backup(dst)
                # Yedek tek dosya olsun (WAL başlığı kopyalanır; DELETE moduna çevir)
                dst.execute("PRAGMA journal_mode=DELETE")
                ok = dst.execute("PRAGMA quick_check").fetchone()[0]
                if ok != "ok":
                    raise BackupError(f"Yedek doğrulanamadı: {ok}")
            finally:
                dst.close()
        finally:
            src.close()
        os.replace(tmp, final)
        tmp = None
    except BackupError:
        raise
    except (OSError, sqlite3.Error) as e:
        raise BackupError(f"Yedek alınamadı: {e}") from e
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass

    size = os.path.getsize(final)
    deleted = apply_retention(protect=protect)
    return {
        "name": name,
        "size": size,
        "reason": reason,
        "seconds": round(time.perf_counter() - started, 3),
        "retention_deleted": deleted,
    }


# ── Geri dönüş ───────────────────────────────────────────────────────────────
#
# Kimlik tabloları (users, sessions) yedekteki hâline DÖNMEZ — canlı hâli korunur: silinmiş hesap
# ya da eski şifre geri dönüşle dirilmez, açık oturumlar düşmez.
# Yöntem: backup API ile tüm dosyayı ezmek YERİNE yedek salt-okur ATTACH edilir ve veri tabloları
# TEK işlemde (BEGIN IMMEDIATE … COMMIT) silinip yedekten doldurulur. Gerekçe: "ez + kimlik
# tablolarını geri yaz" iki adımdır; arada eski şifre canlıdır, ikinci adım düşerse de öyle kalır.
# Tek işlem ya tamamen uygulanır ya hiç; kimlik tablolarına hiç dokunulmaz. Canlı şema korunur,
# eski şemalı yedekten yalnız ortak sütunlar alınır (eksik sütun varsayılan değerini alır).

# audit_log da korunur: geri dönüş denetim izini silemez / eskiye çeviremez.
# import_runs: yükleme geçmişi geri dönüşte eskiye çevrilmez (denetim izi gibi korunur).
# user_companies (firma yetkisi) da korunur: geri alınmış bir yetki geri dönüşle dirilmez. Ancak
# firma kimliği yedekte BAŞKA firmaya ait olabilir (Tüm Veriler silinip yeniden içe aktarıldıysa):
# geri dönüşten sonra kimliği aynı KODU taşımayan firmaya verilmiş yetki SİLİNİR (izin kaymaz).
# saved_views (Tur 5 D): kullanıcı verisidir, veri yedeğine dönüşte kaybolmaz/eskimez (users ile aynı kader)
# code_dictionary + user_field_rules (Tur 5 F): kod sözlüğü ve sütun bazlı veri yetkisi — geri alınmış bir
# yetki geri dönüşle dirilmez; değerler kod metni olduğundan başka kayda kaymaz (firma kimliği gibi değil).
# finding_state + finding_history (Tur 5 Dalga 3): bulgu durumu/atama/kapanış ve geçmişi kullanıcı kararıdır — veri
# yedeğine dönüşte eskimez (kapatılmış bulgu yeniden açılmaz, geçmiş silinmez). Veri değişince bulgu önbelleği
# içgörü önbelleğiyle birlikte boşalır (restore_backup → onbellek_temizle).
# access_profiles + access_profile_* (Tur 32-A): yetki profilleri kullanıcı verisidir (users ile aynı kader); firma satırı
# user_companies ile AYNI kuralla düşer (kimliği aynı KODU göstermeyen firma) — profil `tum_firmalar=0` olduğundan satırı
# düşen profil daralır, hiçbir koşulda tüm firmalara genişlemez.
# access_profile_tesisler + access_profile_tesis_firmalari (Tur 77): profil gibi kullanıcı verisi; yedekte o tesis ya da
# firma yoksa (göç öncesi yedek dahil) ya da kimlik aynı tesisi (firma kodu + anahtar) göstermiyorsa satır düşer, profil
# kalır. Profil `tum_tesisler=0` ise izni düşen profil daralır, genişlemez.
# hesap_haric_kurallari (Tur 63-F2, KAPI kararı 2): BİLEREK korunanlarda DEĞİL — kural ürün/kalem KİMLİĞİNE bağlıdır,
# anlamı products/order_items ile aynı sınıftır: geri dönüşte ürünler yedekten geliyorsa kurallar da yedekten gelir
# (yedek anındaki kurallar; sonradan eklenen kural geri-donus-oncesi yedeğinde durur). Korunsaydı eski veriye dönüşte
# kimliği başka ürüne geçmiş kural o ürünü sessizce hesaptan çıkarırdı. Yedekte tablo yoksa boşaltılır ve raporlanır.
PRESERVED_TABLES = ("users", "sessions", "audit_log", "import_runs", "user_companies", "saved_views",
                    "code_dictionary", "user_field_rules", "saved_reports", "finding_state", "finding_history",
                    "access_profiles", "access_profile_companies", "access_profile_rules", "access_profile_screens",
                    "rapor_paylasim", "rapor_zamanlama", "gelen_raporlar",    # Raporlar 3/3: kullanıcı verisi
                    "access_profile_tesisler", "access_profile_tesis_firmalari")    # Tur 77


def _tesis_kimlikleri(conn) -> dict:
    """Tesis kimliği → (firma kodu, tesis anahtarı); yedekten dönüşte kayan tesisin izni düşsün diye."""
    if not conn.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name='tesisler'").fetchone():
        return {}
    return {r[0]: (r[1], r[2]) for r in conn.execute(
        "SELECT t.id, c.code, t.tesis_anahtari FROM main.tesisler t JOIN main.companies c ON c.id = t.company_id")}

# Denetim B6 — göç öncesi yedekten dönüşte extra'dan geri kazanılan sütunlar, GÖÇ BAŞINA: (sayım anahtarı, {tablo:
# sütunlar}). Her göç kendi sayım anahtarına yazar (göçteki gibi; biri ötekini ezmez). Yeni geri kazanımlı göç buraya eklenir.
GERI_KAZANIM_GOCLERI = (("goc_veri_girisi", database.VERI_GIRISI_SUTUNLARI),
                        ("goc_siparis_yukleme", {"order_items": (database.SIPARIS_YUKLEME_SUTUNU,)}))


def _validate_backup_file(path: str):
    try:
        conn = _connect(path, readonly=True)
        try:
            ok = conn.execute("PRAGMA quick_check").fetchone()[0]
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            conn.close()
    except sqlite3.Error as e:
        raise BackupError(f"Yedek dosyası okunamadı: {e}") from e
    if ok != "ok":
        raise BackupError(f"Yedek dosyası bozuk: {ok}")
    if "purchase_orders" not in tables:
        raise BackupError("Yedek dosyası bu uygulamaya ait değil (purchase_orders tablosu yok)")


def _q(ident: str) -> str:
    return '"' + ident.replace('"', '""') + '"'


def _copy_data_tables(backup_path: str) -> dict:
    """Veri tablolarını yedekten canlı DB'ye tek işlemde yazar; kimlik tablolarına dokunmaz.
    Dönen: {tablo: yazılan satır}. Hata → ROLLBACK, canlı veri değişmez."""
    conn = sqlite3.connect(database.DB_PATH, uri=True, isolation_level=None,
                           timeout=BUSY_TIMEOUT_MS / 1000)
    try:
        conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS}")
        conn.execute("PRAGMA foreign_keys = OFF")   # silme/ekleme sırası ve CASCADE devre dışı
        conn.execute("ATTACH DATABASE ? AS bk", (_ro_uri(backup_path),))
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                main_tables = [r[0] for r in conn.execute(
                    "SELECT name FROM main.sqlite_master WHERE type='table' "
                    "AND name NOT LIKE 'sqlite%' ORDER BY name")]
                bk_tables = {r[0] for r in conn.execute(
                    "SELECT name FROM bk.sqlite_master WHERE type='table'")}
                once_firma = {r[0]: r[1] for r in conn.execute("SELECT id, code FROM main.companies")}
                once_tesis = _tesis_kimlikleri(conn)
                written = {}
                bosalan = []
                vg_eksik = {}     # denetim B6: yedekte olmayan geri kazanımlı sütunlar → sayım anahtarı: {tablo: sütunlar}
                for t in main_tables:
                    if t in PRESERVED_TABLES:
                        continue
                    conn.execute(f"DELETE FROM main.{_q(t)}")
                    if t not in bk_tables:
                        # Yedek anında tablo yoktu (yedekten sonra eklenen: takma ad, değişiklik kaydı, listeler…) →
                        # BOŞALTILIR ve raporlanır (DENETIM-15H #3: veri tablosuna bağlı hafıza eski veriye dönünce
                        # başka kayda bağlanıyordu). Liste şemadan türer (main − yedek − korunan); boşalan satırlar
                        # `geri-donus-oncesi` yedeğinde durur.
                        bosalan.append(t)
                        continue
                    bcols = {r[1] for r in conn.execute(f"PRAGMA bk.table_info({_q(t)})")}
                    cols = [r[1] for r in conn.execute(f"PRAGMA main.table_info({_q(t)})")
                            if r[1] in bcols]
                    cl = ", ".join(_q(c) for c in cols)
                    cur = conn.execute(f"INSERT INTO main.{_q(t)} ({cl}) SELECT {cl} FROM bk.{_q(t)}")
                    written[t] = cur.rowcount
                    for anahtar, sutunlar in GERI_KAZANIM_GOCLERI:
                        eksik = [x for x in sutunlar.get(t, ()) if x[0] not in bcols]
                        if eksik:
                            vg_eksik.setdefault(anahtar, {})[t] = eksik
                # Denetim B6: göç öncesi yedekten dönüşte yeni sütunlar boş gelir, init_db göçü "sütun var" diye atlar →
                # extra'dan geri kazanım AYNI işlemde burada koşar (göçle aynı ayrıştırıcı; field_registry yedekten geldi)
                for anahtar, tablolar in vg_eksik.items():
                    sayim = {}
                    for t, eksik in tablolar.items():
                        kazanim = database._vg_geri_kazan(conn, t, eksik)
                        if kazanim:
                            sayim[t] = kazanim
                    if sayim and "settings" in main_tables:
                        conn.execute("INSERT OR REPLACE INTO main.settings(key, value) VALUES(?, ?)",
                                     (anahtar, json.dumps(sayim, ensure_ascii=False, sort_keys=True)))
                # Firma yetkisi: kimliği artık aynı firmayı (kodu) göstermeyen izin düşer (fail-closed)
                if "user_companies" in main_tables:
                    sonra = {r[0]: r[1] for r in conn.execute("SELECT id, code FROM main.companies")}
                    kayan = [i for i, kod in once_firma.items() if sonra.get(i) != kod]
                    kayan += [i for i in sonra if i not in once_firma]
                    conn.executemany("DELETE FROM main.user_companies WHERE company_id=?",
                                     [(i,) for i in kayan])
                    conn.execute("DELETE FROM main.user_companies WHERE company_id NOT IN "
                                 "(SELECT id FROM main.companies)")
                for profil_tablo in ("access_profile_companies", "access_profile_tesis_firmalari"):
                    if profil_tablo not in main_tables:
                        continue
                    sonra = {r[0]: r[1] for r in conn.execute("SELECT id, code FROM main.companies")}
                    kayan = [i for i, kod in once_firma.items() if sonra.get(i) != kod]
                    kayan += [i for i in sonra if i not in once_firma]
                    conn.executemany(f"DELETE FROM main.{profil_tablo} WHERE company_id=?",
                                     [(i,) for i in kayan])
                    conn.execute(f"DELETE FROM main.{profil_tablo} WHERE company_id NOT IN "
                                 "(SELECT id FROM main.companies)")
                # Tur 77: tesis izni firma yetkisiyle aynı kuralla düşer (kopuk ya da başka tesisi gösteren satır)
                if "access_profile_tesisler" in main_tables:
                    sonra_tesis = _tesis_kimlikleri(conn)
                    conn.executemany("DELETE FROM main.access_profile_tesisler WHERE tesis_id=?",
                                     [(i,) for i, k in once_tesis.items() if sonra_tesis.get(i) != k])
                    conn.execute("DELETE FROM main.access_profile_tesisler WHERE tesis_id NOT IN "
                                 "(SELECT id FROM main.tesisler)")
                # Tur 77 (denetim S2): tesis öncesi yedekte bütün kayıtlar tesissiz döner; firmaya özgü "atanmamış" izni o
                # firmanın tüm kayıtlarını açardı. Tesis kısıtlı profilde bu satır düşer (fail-closed), sayısı raporlanır.
                # "Tüm tesisler" satırı (firma zaten tamamen açık) ve kısıtsız profil değişmez.
                tesis_izni_dusen = 0
                if "access_profile_tesis_firmalari" in main_tables and not any(
                        r[1] == "tesis_id" for r in conn.execute("PRAGMA bk.table_info(order_items)")):
                    tesis_izni_dusen = conn.execute(
                        "DELETE FROM main.access_profile_tesis_firmalari WHERE atanmamis = 1 AND tum = 0 AND profile_id IN "
                        "(SELECT id FROM main.access_profiles WHERE tum_tesisler = 0)").rowcount
                # Tur 15H #1: yedekteki ham numara ile saklı anahtar AYNI işlemde uzlaşır (eski yedekte anahtar yok)
                database.anahtar_tamamla(conn)
                # Yetim kayıt (kopuk yabancı anahtar) varsa işlem geri sarılır
                broken = conn.execute("PRAGMA main.foreign_key_check").fetchall()
                if broken:
                    raise sqlite3.IntegrityError(
                        f"Yedekte {len(broken)} kopuk bağlantılı kayıt var (ilk tablo: {broken[0][0]})")
                conn.execute("COMMIT")
                if bosalan:
                    written["_bosaltildi"] = bosalan
                if tesis_izni_dusen:
                    written["_tesis_atanmamis_dustu"] = tesis_izni_dusen
            except BaseException:
                conn.execute("ROLLBACK")
                raise
        finally:
            conn.execute("DETACH DATABASE bk")
    finally:
        conn.close()
    return written


def restore_backup(name: str) -> dict:
    """Seçilen yedeğin VERİ tablolarını canlı veritabanına yazar (users/sessions korunur).
    Sıra: ad doğrula → çakışma kapısı → yedeği doğrula → MEVCUT durumun yedeği
    (`geri-donus-oncesi`) → tek işlemde veri tabloları → init_db (yer tutucu tarih temizliği)."""
    path = resolve_backup(name)
    started = time.perf_counter()
    with _restore_guard():
        _validate_backup_file(path)
        pre = create_backup("geri-donus-oncesi", protect={name})
        try:
            written = _copy_data_tables(path)
        except Exception as e:   # her istisnada ROLLBACK yapılmış olur; mesaj bunu söylemeli
            raise BackupError(f"Geri dönüş yazılamadı, canlı veri DEĞİŞMEDİ: {e}") from e
        database.init_db()
        # İçgörü önbelleği: veri sürümü (PRAGMA data_version) zaten değişir; yine de açıkça boşaltılır (Tur 5 F)
        from app.services.analytics import icgoru as _icgoru
        _icgoru.onbellek_temizle()
    return {
        "ok": True,
        "restored": name,
        "pre_restore_backup": pre,
        "tables": written,
        "seconds": round(time.perf_counter() - started, 3),
        "note": ("Kullanıcılar ve oturumlar korunur — yalnız veri tabloları yedekteki hâline döndü. Kayıtlı listeler de "
                 "yedekteki hâline döner (sonradan açılan liste ve eklenen kalem geri alınır)."),
    }
