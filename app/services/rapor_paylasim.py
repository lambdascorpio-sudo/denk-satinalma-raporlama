"""
Raporlar 3/3 (Mesaj 28 karar 7–8; karar 2026-10-04 şema onaylı, S2=A uygulama içi kutu): paylaşım (kişi/profil),
zamanlama ve "Gelen raporlar".

İLKELER (yetki yüzeyi — değiştirmeden önce testlere bakın: tests/test_r3_paylasim_zamanlama.py):
- Rapor YETKİ TAŞIMAZ. Okuyan, alıcı, zamanlanmış raporun her alıcısı raporu HER ZAMAN KENDİ etkin yetkisiyle görür/alır
  (firma kapsamı + sütun kuralları + ekranlar). Paylaşım yalnız "kim açabilir" sorusunu cevaplar.
- "Onun gözüyle" (alıcı önizlemesi) = hedefin yetkisi ∩ bakanın yetkisi. Hedef bakandan GENİŞse fazlası gösterilmez —
  önizleme bakanın göremediği bir sayıyı asla üretmez (firma/tip dışı SAYI sızmaz). Satır yoktur, toplam küçülür, maske yok.
- Zamanlanmış raporda alıcının yetkisi raporu BOŞALTIYORSA (ekran/kişi izni kapalı, hiç firması yok, raporun firması
  kapsam dışı, süzgecin tamamı düşüyor) rapor ona GİTMEZ; kurana "N alıcıya boş olduğu için gitmedi" bilgisi düşer.
  Veri yoksa (yetki var, kayıt yok) varsayılan: yine gönder ve "veri yok" yaz.
- Zamanlayıcı sunucu içinde (uygulama açıkken). Kaçırılan çalışma açılışta BİR KEZ yakalanır: yalnız en son vade
  çalışır; vade önce kayda "alındı" diye yazılır (koşullu UPDATE) → aynı vade iki kez çalışmaz (idempotent).
- Denetim düzeltmeleri (DENETIM-R3, tests/test_r3b_denetim.py): alıcı başına izolasyon — her alıcı KENDİ kısa yazma
  işlemiyle teslim edilir (üretim kilit dışında), bir alıcının hatası diğerlerini geri almaz, başarısız alıcı kurana
  adıyla bildirilir, hata yolunda dosya kalmaz; aynı vade alıcı bazında bir kez (gelen kaydının kapsam.vade'si).
  Devre dışı kurucunun zamanlaması çalışmaz. "Onun gözüyle"de kaynak uçlar BAKANIN kimliğiyle (denetim kaydı bakana)
  ve KESİŞİM yetkisiyle (kişi izni dahil) çağrılır; kapsam metni hedefin kural değerini yazmaz.

Şema (tek göç `goc_r3`, yedekli + SAVEPOINT + idempotent):
  rapor_paylasim(rapor_id → saved_reports CASCADE, hedef_tur kullanici|profil, hedef_id)
      hedef_tur='profil' AND hedef_id=0 → "Tüm kullanıcılar" (eski saved_reports.shared=1 BİREBİR; bugün ve sonra
      açılan herkes). Kullanıcı/profil silinince tetikleyici satırı siler (kimlik yeniden kullanılırsa yetki kaymaz).
  rapor_zamanlama(rapor_id | hazir_id — tam biri, siklik, gun, saat, kayan_donem, kapsam, bicim, alicilar JSON,
      veri_yoksa, sahip → users CASCADE, aktif, olusma, son_calisma, son_sonuc)
  gelen_raporlar(kullanici_id → users CASCADE, rapor_id | hazir_id, zamanlama_id, olusma, kapsam, baslik, ozet_json,
      dosya_yolu, okundu)
"""
import json
import logging
import os
import threading
import uuid
from contextlib import contextmanager
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

_log = logging.getLogger("denk.raporlar")

TUM_KULLANICILAR = 0                      # hedef_tur='profil', hedef_id=0
TUM_KULLANICILAR_ADI = "Tüm kullanıcılar"
TUM_KULLANICILAR_YALNIZ_YONETICI = "\"Tüm kullanıcılar\" alıcısını yalnız Yönetici seçebilir"
HEDEF_TURLERI = ("kullanici", "profil")
SIKLIKLAR = ("gunluk", "haftalik", "aylik")
BICIMLER = ("xlsx", "pdf", "ikisi")
VERI_YOKSA = ("gonder", "gonderme")
# Kayan dönem: ekran uçları yalnız YIL alır (ay/gün kapsamı yok) → dönem yıl düzeyinde kayar. "sabit" = raporun kendi yılı.
KAYAN_DONEMLER = {"bu_yil": "Yılbaşından bugüne", "gecen_yil": "Geçen yıl", "tum": "Tüm dönem", "sabit": "Raporun dönemi",
                  "bu_ceyrek": "Bu çeyrek", "gecen_ceyrek": "Geçen çeyrek",
                  "dun": "Dün", "gecen_hafta": "Geçen hafta", "bu_hafta": "Bu hafta", "gecen_ay": "Geçen ay",
                  "bu_ay": "Bu ay", "son_7_gun": "Son 7 gün", "son_30_gun": "Son 30 gün"}
# Tur 42 K1: kayan ÇEYREK — her gönderimde o günün (vade) çeyreğine göre tarih ARALIĞI (yıl değil). Yalnız aralık alan
# hazır raporda ve rapor oluşturucu kaydında (dönemi ezer); saklı aralıkla birlikte verilemez (raporlar._zamanlama_yaz).
CEYREK_DONEMLERI = ("bu_ceyrek", "gecen_ceyrek")
# Tur 78: aynı kalıp gün/hafta/ay için. Hesap TEK yerde: kayan_aralik. Raporlarım kaydı yalnız CEYREK_DONEMLERI alır.
ARALIK_DONEMLERI = ("dun", "gecen_hafta", "bu_hafta", "gecen_ay", "bu_ay", "son_7_gun", "son_30_gun") + CEYREK_DONEMLERI
TR_SAATI = timezone(timedelta(hours=3))     # Türkiye 2016'dan beri sabit UTC+3
GUN_ADLARI = ("Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz")
ALICI_EN_COK = 200
DOSYA_TAVAN = 10 * 1024 * 1024            # tek dosya; aşan dosya saklanmaz, kutuda "Denk'te açın" yazar
KUTU_SAKLAMA = 200                        # kullanıcı başına son N gelen kayıt
KUTU_GUN = 180                            # bundan eski gelen kayıt (ve dosyası) budanır
KLASOR_ADI = "gelen_raporlar"
# Tur 83-E (karar: "10 kalemlik rapor gönderdim, 5 kalem gitti"): görüntü raporun kendi tablosunu taşır — eski sabit
# 5 satır raporun "İlk N" seçimini (dönem özeti n ≤ 50) sessizce kesiyordu. Tavan = İlk N'nin en çoğu ve "onun gözüyle"
# tam önizlemesiyle aynı; aşan satır sayısı görüntüde "İlk 50 / N satır" olarak yazılır (sessiz kesme yok).
GORUNTU_SATIR = 50
# Görüntüye taşınan rapor parametreleri (zamanlama kapsamı → Gelen kaydı kapsamı → "Denk'te aç" adresi)
GORUNTU_PARAMETRELERI = ("n", "hizmet", "sira", "birim", "para_birimi", "kirilim", "gun", "en_az")
VERI_YOK = "veri yok"
BOS_YETKI = "boş olduğu için gitmedi"

ZAMAN_BICIMI = "%Y-%m-%d %H:%M"
# Tur 60-B (DOGRULAMA-50 Ş3/Ş4)
ZAMANLAMA_YALNIZ_KENDINE = "Rolünüz paylaşmaya izin vermiyor — zamanlamanın alıcısı yalnız siz olabilirsiniz"
YENIDEN_ARALIK_DK = 10          # "Yeniden dene": bu sürede kutusuna paylaşım kaydı düşmüş alıcıya tekrar gönderilmez


def baskasina_gider(hedefler, uid: int) -> bool:
    """Alıcı listesinde kurandan başka biri (başka kişi, profil, "Tüm kullanıcılar") var mı."""
    return any((t, i) != ("kullanici", uid) for t, i in hedefler)


# Son YENIDEN_ARALIK_DK dakikada bu raporun PAYLAŞIM kaydı (zamanlama değil) — ön süzgeç ile yazma anındaki koşul AYNI metin
_YAKINDA_SQL = "rapor_id = ? AND zamanlama_id IS NULL AND json_extract(kapsam, '$.paylasim') = 1 AND olusma >= ?"


def _yakinda_siniri() -> str:
    return (datetime.now() - timedelta(minutes=YENIDEN_ARALIK_DK)).strftime(ZAMAN_BICIMI)


def yakinda_teslim_alanlar(conn, rapor_id: int, uids) -> set:
    """Son YENIDEN_ARALIK_DK dakikada bu raporun PAYLAŞIM kaydı (zamanlama değil) kutusuna düşmüş alıcılar."""
    uids = [int(u) for u in uids]
    if not uids:
        return set()
    yer = ",".join("?" * len(uids))
    return {r[0] for r in conn.execute(
        f"SELECT DISTINCT kullanici_id FROM gelen_raporlar WHERE {_YAKINDA_SQL} AND kullanici_id IN ({yer})",
        (rapor_id, _yakinda_siniri(), *uids))}

SEMA_SQL = (
    "CREATE TABLE IF NOT EXISTS rapor_paylasim ("
    " id        INTEGER PRIMARY KEY,"
    " rapor_id  INTEGER NOT NULL REFERENCES saved_reports(id) ON DELETE CASCADE,"
    " hedef_tur TEXT    NOT NULL CHECK (hedef_tur IN ('kullanici', 'profil')),"
    " hedef_id  INTEGER NOT NULL CHECK (hedef_id >= 0),"
    " olusma    TEXT    NOT NULL DEFAULT (datetime('now')),"
    " UNIQUE(rapor_id, hedef_tur, hedef_id))",
    "CREATE INDEX IF NOT EXISTS idx_rapor_paylasim_hedef ON rapor_paylasim(hedef_tur, hedef_id)",
    "CREATE TABLE IF NOT EXISTS rapor_zamanlama ("
    " id          INTEGER PRIMARY KEY,"
    " rapor_id    INTEGER REFERENCES saved_reports(id) ON DELETE CASCADE,"
    " hazir_id    TEXT,"
    " siklik      TEXT    NOT NULL CHECK (siklik IN ('gunluk', 'haftalik', 'aylik')),"
    " gun         INTEGER,"
    " saat        TEXT    NOT NULL,"
    " kayan_donem TEXT    NOT NULL DEFAULT 'bu_yil',"
    " kapsam      TEXT    NOT NULL DEFAULT '{}',"
    " bicim       TEXT    NOT NULL DEFAULT 'xlsx' CHECK (bicim IN ('xlsx', 'pdf', 'ikisi')),"
    " alicilar    TEXT    NOT NULL DEFAULT '[]',"
    " veri_yoksa  TEXT    NOT NULL DEFAULT 'gonder' CHECK (veri_yoksa IN ('gonder', 'gonderme')),"
    " sahip       INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,"
    " aktif       INTEGER NOT NULL DEFAULT 1 CHECK (aktif IN (0, 1)),"
    " olusma      TEXT    NOT NULL,"
    " son_calisma TEXT,"
    " son_sonuc   TEXT,"
    " CHECK ((rapor_id IS NULL) <> (hazir_id IS NULL)))",
    "CREATE INDEX IF NOT EXISTS idx_rapor_zamanlama_sahip ON rapor_zamanlama(sahip)",
    "CREATE TABLE IF NOT EXISTS gelen_raporlar ("
    " id           INTEGER PRIMARY KEY,"
    " kullanici_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,"
    " rapor_id     INTEGER REFERENCES saved_reports(id) ON DELETE SET NULL,"
    " hazir_id     TEXT,"
    " zamanlama_id INTEGER REFERENCES rapor_zamanlama(id) ON DELETE SET NULL,"
    " olusma       TEXT    NOT NULL,"
    " kapsam       TEXT,"
    " baslik       TEXT    NOT NULL,"
    " ozet_json    TEXT    NOT NULL,"
    " dosya_yolu   TEXT,"
    " okundu       INTEGER NOT NULL DEFAULT 0 CHECK (okundu IN (0, 1)))",
    "CREATE INDEX IF NOT EXISTS idx_gelen_raporlar_kullanici ON gelen_raporlar(kullanici_id, id)",
)


def _alici_temizle_sql(tur: str) -> str:
    return ("UPDATE rapor_zamanlama SET alicilar = (SELECT json_group_array(json(value)) FROM json_each("
            "rapor_zamanlama.alicilar) WHERE NOT (json_extract(value, '$.tur') = '" + tur + "' AND "
            "json_extract(value, '$.id') = OLD.id)) WHERE alicilar LIKE '%" + tur + "%';")


TETIKLEYICI_SQL = (
    "CREATE TRIGGER IF NOT EXISTS trg_r3_kullanici_sil AFTER DELETE ON users BEGIN "
    "DELETE FROM rapor_paylasim WHERE hedef_tur = 'kullanici' AND hedef_id = OLD.id; "
    + _alici_temizle_sql("kullanici") + " END",
    "CREATE TRIGGER IF NOT EXISTS trg_r3_profil_sil AFTER DELETE ON access_profiles BEGIN "
    "DELETE FROM rapor_paylasim WHERE hedef_tur = 'profil' AND hedef_id = OLD.id; "
    + _alici_temizle_sql("profil") + " END",
)
GOC_YEDEK_ETIKETI = "goc-r3"


def _tetikleyiciler(conn) -> tuple:
    """Profil tetikleyicisi yalnız access_profiles varken (32-A göçü başarısız/eksikse sonraki açılışta tamamlanır)."""
    var = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='access_profiles'").fetchone()
    return TETIKLEYICI_SQL if var else TETIKLEYICI_SQL[:1]
TABLOLAR = ("rapor_paylasim", "rapor_zamanlama", "gelen_raporlar")


def goc_r3(conn) -> bool:
    """Yeni tablolar + eski `saved_reports.shared=1` → "Tüm kullanıcılar" paylaşımı (BİREBİR). Dönen: bu koşuda göç
    yapıldı mı. Tablo varsa göç yapılmıştır (aktarım tabloyu kuran SAVEPOINT'in içinde) — ikinci koşu yalnız eksik
    dizin/tetikleyiciyi tamamlar, paylaşımı YENİDEN aktarmaz (sonradan kaldırılan paylaşım geri gelmez)."""
    var = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rapor_paylasim'").fetchone()
    if var:
        for sql in SEMA_SQL + _tetikleyiciler(conn):
            conn.execute(sql)
        return False
    conn.commit()
    eski = conn.execute("SELECT COUNT(*) FROM saved_reports WHERE shared = 1").fetchone()[0]
    from app import database as _db
    if eski and os.path.isfile(_db.DB_PATH):
        from app.services import backup as _yedek          # döngüsel içe aktarma: yalnız göç anında
        _yedek.create_backup(GOC_YEDEK_ETIKETI)
    conn.execute("SAVEPOINT goc_r3")
    try:
        for sql in SEMA_SQL + _tetikleyiciler(conn):
            conn.execute(sql)
        conn.execute("INSERT OR IGNORE INTO rapor_paylasim(rapor_id, hedef_tur, hedef_id) "
                     "SELECT id, 'profil', ? FROM saved_reports WHERE shared = 1", (TUM_KULLANICILAR,))
        conn.execute("RELEASE goc_r3")
    except Exception:
        conn.execute("ROLLBACK TO goc_r3")
        conn.execute("RELEASE goc_r3")
        raise
    return True


# ─── Görünürlük (paylaşım) ──────────────────────────────────────────────────────────────────────────────────────────

def gorunur_kosulu(alias: str = "r") -> str:
    """saved_reports satırının okuyana (uid, uid) görünürlüğü: sahibi ya da paylaşım hedefi (kişi, profili, herkes)."""
    return (f"({alias}.user_id = ? OR EXISTS (SELECT 1 FROM rapor_paylasim p WHERE p.rapor_id = {alias}.id AND "
            f"((p.hedef_tur = 'kullanici' AND p.hedef_id = ?) OR (p.hedef_tur = 'profil' AND (p.hedef_id = "
            f"{TUM_KULLANICILAR} OR p.hedef_id = (SELECT u2.profile_id FROM users u2 WHERE u2.id = ?))))))")


def herkese_acik(conn, rapor_id: int) -> bool:
    return conn.execute("SELECT 1 FROM rapor_paylasim WHERE rapor_id = ? AND hedef_tur = 'profil' AND hedef_id = ?",
                        (rapor_id, TUM_KULLANICILAR)).fetchone() is not None


def herkese_ayarla(conn, rapor_id: int, acik: bool) -> None:
    """Eski `shared` alanı (PUT /api/raporlar/{id}) = "Tüm kullanıcılar" hedefi; sütun da eşlenir (yedekten dönüş tutarlı)."""
    if acik:
        conn.execute("INSERT OR IGNORE INTO rapor_paylasim(rapor_id, hedef_tur, hedef_id) VALUES (?, 'profil', ?)",
                     (rapor_id, TUM_KULLANICILAR))
    else:
        conn.execute("DELETE FROM rapor_paylasim WHERE rapor_id = ? AND hedef_tur = 'profil' AND hedef_id = ?",
                     (rapor_id, TUM_KULLANICILAR))
    conn.execute("UPDATE saved_reports SET shared = ? WHERE id = ?", (1 if acik else 0, rapor_id))


def hedefleri_dogrula(conn, hedefler, tum_izinli: bool = True) -> List[Tuple[str, int]]:
    """[{tur, id}] → benzersiz [(tur, id)]; yalnız var olan Denk kullanıcısı/profili (Denk dışı adres yok).
    tum_izinli=False → "Tüm kullanıcılar" (profil 0) 403 (yalnız Yönetici seçer; çağıran mevcut olanı korumaya izin verir)."""
    if not isinstance(hedefler, list):
        raise HTTPException(400, "Alıcı listesi geçersiz")
    out: List[Tuple[str, int]] = []
    for h in hedefler:
        if not isinstance(h, dict) or h.get("tur") not in HEDEF_TURLERI:
            raise HTTPException(400, "Alıcı türü kullanıcı ya da profil olmalı")
        hid = h.get("id")
        if isinstance(hid, bool) or not isinstance(hid, int) or hid < 0 or hid > 2 ** 62:
            raise HTTPException(400, "Alıcı kimliği geçersiz")
        if h["tur"] == "kullanici":
            ok = conn.execute("SELECT 1 FROM users WHERE id = ? AND is_active = 1", (hid,)).fetchone()
        else:
            ok = hid == TUM_KULLANICILAR or conn.execute(
                "SELECT 1 FROM access_profiles WHERE id = ?", (hid,)).fetchone()
        if not ok:
            raise HTTPException(400, "Alıcı bulunamadı (yalnız Denk kullanıcıları ve profilleri)")
        if h["tur"] == "profil" and hid == TUM_KULLANICILAR and not tum_izinli:
            raise HTTPException(403, TUM_KULLANICILAR_YALNIZ_YONETICI)
        if (h["tur"], hid) not in out:
            out.append((h["tur"], hid))
    if len(out) > ALICI_EN_COK:
        raise HTTPException(400, f"En çok {ALICI_EN_COK} alıcı")
    return out


def hedef_kullanicilari(conn, hedefler) -> List[int]:
    """Hedefler → etkin kullanıcı kimlikleri (benzersiz, sıralı). Profil = o profildeki etkin kullanıcılar."""
    uids: List[int] = []
    for tur, hid in hedefler:
        if tur == "kullanici":
            rows = conn.execute("SELECT id FROM users WHERE id = ? AND is_active = 1", (hid,)).fetchall()
        elif hid == TUM_KULLANICILAR:
            rows = conn.execute("SELECT id FROM users WHERE is_active = 1").fetchall()
        else:
            rows = conn.execute("SELECT id FROM users WHERE profile_id = ? AND is_active = 1", (hid,)).fetchall()
        uids += [r[0] for r in rows if r[0] not in uids]
    return sorted(uids)


def teslim_yolu(conn, rapor_id: int, uid: int) -> List[List[Any]]:
    """Tur 61-D (BORC B7): alıcının bu rapora TESLİM ANINDA hangi paylaşım hedef(ler)inden ulaştığı — [[tur, id], …]
    (kişinin kendisi, profili, "Tüm kullanıcılar"). Gelen kaydının mevcut `kapsam` JSON'una `yol` olarak yazılır (yeni
    sütun yok); "hedef dışı" kaydında neden buradan ayrılır: yol hedefi kalktı → sahip hedefi değiştirdi, yol hedefi
    duruyor ama okuyan artık görmüyor → okuyanın profili değişti."""
    r = conn.execute("SELECT profile_id FROM users WHERE id = ?", (uid,)).fetchone()
    pid = r[0] if r is not None else None
    hedefler = [(t, i) for t, i in conn.execute(
        "SELECT hedef_tur, hedef_id FROM rapor_paylasim WHERE rapor_id = ? ORDER BY id", (rapor_id,))]
    return [[t, i] for t, i in hedefler
            if (t == "kullanici" and i == uid) or (t == "profil" and (i == TUM_KULLANICILAR or (pid is not None and i == pid)))]


def gorunen_ad_sql(takma: str = "u") -> str:
    """SQL ifadesi: `takma` users satırının görünen adı (boş/NULL → kullanıcı adı). gorunen_ad ile AYNI kural."""
    return f"COALESCE(NULLIF(TRIM({takma}.display_name), ''), {takma}.username)"


def gorunen_ad(conn, uid: Optional[int]) -> str:
    """Kullanıcının görünen adı (EK4 revize, KAPI 2026-10-04): users.display_name doluysa o, boşsa kullanıcı adı. Tek
    kaynak: alıcı listesi, hedef adı, "X paylaştı", "X zamanladı", Gelen raporlar, rapor "Hazırlayan"ı."""
    if uid is None:
        return ""
    r = conn.execute(f"SELECT {gorunen_ad_sql('u')} FROM main.users u WHERE u.id = ?", (uid,)).fetchone()
    return (r[0] or "") if r else ""


def hedef_adi(conn, tur: str, hid: int) -> Dict:
    if tur == "kullanici":
        r = conn.execute("SELECT u.id, p.name FROM users u LEFT JOIN access_profiles p ON p.id = u.profile_id "
                         "WHERE u.id = ?", (hid,)).fetchone()
        return {"tur": tur, "id": hid, "ad": gorunen_ad(conn, hid) if r else "(silinmiş kullanıcı)",
                "profil": r[1] if r else None, "kisi": 1 if r else 0}
    if hid == TUM_KULLANICILAR:
        n = conn.execute("SELECT COUNT(*) FROM users WHERE is_active = 1").fetchone()[0]
        return {"tur": tur, "id": hid, "ad": TUM_KULLANICILAR_ADI, "profil": None, "kisi": n}
    r = conn.execute("SELECT name FROM access_profiles WHERE id = ?", (hid,)).fetchone()
    n = conn.execute("SELECT COUNT(*) FROM users WHERE profile_id = ? AND is_active = 1", (hid,)).fetchone()[0]
    return {"tur": tur, "id": hid, "ad": r[0] if r else "(silinmiş profil)", "profil": None, "kisi": n}


# ─── Etkin yetki: hedef ve kesişim ──────────────────────────────────────────────────────────────────────────────────

def hedef_etkin(conn, tur: str, hid: int):
    """Hedefin etkin yetkisi (Etkin). Kullanıcı → kendi profili; profil → profilin kendisi; "Tüm kullanıcılar" → None
    (tek bir yetki yok: herkes kendi yetkisiyle)."""
    from app import yetki_profili as YP
    if tur == "kullanici":
        if not conn.execute("SELECT 1 FROM users WHERE id = ? AND is_active = 1", (hid,)).fetchone():
            return YP.HICBIR
        return YP.kullanici_etkin(conn, hid)
    if hid == TUM_KULLANICILAR:
        return None
    return YP.profil_etkin(conn, hid) or YP.HICBIR


def kesisim(bakan, hedef):
    """bakan ∩ hedef: firma kümesi kesişimi, sütun kuralları VE (aynı alanda değer kesişimi), ekranlar ve tesis kesişimi.
    Sonuç bakanın yetkisinden ASLA geniş değildir."""
    from app import yetki_profili as YP
    from app.database import sutun_kurallari_normalle
    if bakan.firmalar is None:
        firmalar = hedef.firmalar
    elif hedef.firmalar is None:
        firmalar = bakan.firmalar
    else:
        firmalar = frozenset(bakan.firmalar & hedef.firmalar)
    kural: Dict[str, set] = {}
    for a, d in tuple(bakan.kurallar) + tuple(hedef.kurallar):
        kural[a] = (kural[a] & set(d)) if a in kural else set(d)
    # Tur 53-P6: "yalnız kendi" kesişimi — ikisi de kendiyse ad kümeleri kesişir, biri kendiyse onun adları (daralır)
    kendi = _kendi_kesisim(bakan.siparis_adlari(), hedef.siparis_adlari())
    return YP.Etkin(hedef.profil_id, hedef.profil_adi, hedef.tur, bakan.yonetici and hedef.yonetici, firmalar,
                    sutun_kurallari_normalle(kural.items()), frozenset(bakan.acik & hedef.acik),
                    siparis_kendi=kendi is not None, kendi_adlari=kendi,
                    tesisler=_tesis_kesisim(bakan.tesisler, hedef.tesisler))     # Tur 77: varsayılan None = kısıtsız olurdu


def _kendi_kesisim(a, b):
    """Tur 53-P6: iki sipariş kapsamının kesişimi (None = tümü). Sonuç hiçbirinden geniş değildir."""
    if a is None:
        return b
    if b is None:
        return a
    return frozenset(a & b)


def _tesis_kesisim(a, b):
    """Tur 77: iki tesis kapsamının kesişimi (None = kısıtsız). Kalem iki kapsamda da görünürse görünür: kümeler ayrı ayrı
    kesişir. Sonuç hiçbirinden geniş değildir."""
    if a is None:
        return b
    if b is None:
        return a
    from app.database import TesisKapsami
    return TesisKapsami(frozenset(a.ids & b.ids), frozenset(a.atanmamis_firmalar & b.atanmamis_firmalar))


def _tesis_kapsami(e):
    """Tur 77: alıcı / kesişim kapsamında tesis = Etkin'in kapsamı ∩ isteğin kapsamı (paylaşan isteğiyse paylaşanınki, arka
    plan koşusunda bağlam boş: alıcınınki). Asla genişlemez; `_kendi_kapsami` ile aynı kural."""
    from app.database import aktif_tesis
    return _tesis_kesisim(e.tesisler, aktif_tesis())


def _kendi_kapsami(e):
    """Tur 53-P6: alıcı / kesişim kapsamında sipariş kapsamı = Etkin'in kapsamı ∩ isteğin kapsamı (asla genişlemez)."""
    from app.database import aktif_siparis_kendi
    return _kendi_kesisim(e.siparis_adlari(), aktif_siparis_kendi())


def ayni_kapsam(a, b) -> bool:
    from app.database import sutun_kurallari_normalle
    return (a.firmalar == b.firmalar and sutun_kurallari_normalle(a.kurallar) == sutun_kurallari_normalle(b.kurallar)
            and a.acik == b.acik and a.siparis_adlari() == b.siparis_adlari()      # Tur 53-P6
            and a.tesisler == b.tesisler)                                          # Tur 77


def kapsam_metni(conn, e, bakan=None) -> Optional[str]:
    """Kısıtlı kapsamın okunur özeti ("yalnız 120, 130 · Sipariş tipi: PO001"); tüm firmalar ve kuralsız → None.
    Firma kodları yalnız e.firmalar'dan (kesişim → bakanın gördüğü firmalar). bakan verilirse (onun gözüyle — B1) sütun
    kuralı DEĞERİ yalnız bakanın KENDİ kuralı olan alanda yazılır (kesişim değeri ⊆ bakanın kendi değerleri); yalnız
    hedefte olan kural değer yazmadan SAYILIR ("N kural uygulandı") — hedefin kural değeri bakana sızmaz."""
    from app.filters import STANDART_ALANLAR
    parca = []
    if e.firmalar is not None:
        if not e.firmalar:
            parca.append("hiçbir firma")
        else:
            soru = ",".join("?" * len(e.firmalar))
            kodlar = [r[0] for r in conn.execute(f"SELECT code FROM main.companies WHERE id IN ({soru}) ORDER BY code",
                                                 tuple(sorted(e.firmalar)))]
            parca.append("yalnız " + ", ".join(kodlar))
    bakan_alan = None if bakan is None else {a for a, _d in bakan.kurallar}
    gizli = 0
    for a, d in e.kurallar:
        if bakan_alan is not None and a not in bakan_alan:
            gizli += 1
            continue
        etiket = STANDART_ALANLAR.get(a, {}).get("label") if isinstance(STANDART_ALANLAR.get(a), dict) else None
        parca.append(f"{etiket or a}: {', '.join(d) if d else 'hiçbiri'}")
    if gizli:
        parca.append(f"{gizli} kural uygulandı")
    t = e.tesisler      # Tur 77: yalnız sayı, tesis adı yazılmaz; kısıt varken "kısıtsız" (None) denmez
    if t is not None:
        if not t.ids and not t.atanmamis_firmalar:
            parca.append("hiçbir tesis")
        else:
            parca.append(f"{len(t.ids)} tesis" + (" + tesisi boş kayıtlar" if t.atanmamis_firmalar else ""))
    return " · ".join(parca) or None


def kullanici_sozlugu(conn, uid: int, e, gozuyle: Optional[Dict] = None, zamanlama: Optional[Dict] = None) -> dict:
    """Kaynak uçlara verilen kullanıcı (bağlam): KİMLİK uid'nin (onun gözüyle → BAKAN: denetim kaydı bakana yazılır, B2),
    rolü ve YETKİSİ `e`den — `_etkin` anahtarı app.auth.etkin_yetki'yi bu Etkin'e sabitler (kaynak uçların kişi izni
    `ekip.kisi` dahil her yetki okuması kesişimden; uid'nin kendi profilinden DEĞİL). gozuyle = {hedef_tur, hedef_id}
    denetim kaydının ayrıntısına girer ("onun gözüyle: hedef X")."""
    r = conn.execute("SELECT id, username FROM users WHERE id = ?", (uid,)).fetchone()
    u = {"id": uid, "username": r[1] if r else "", "role": "admin" if e.yonetici else "viewer",
         "must_change_password": 0, "onizleme_profil_id": None, "_etkin": e}
    if gozuyle:
        u["_gozuyle"] = dict(gozuyle)
    if zamanlama is not None:
        # Zamanlanmış koşu bağlamı: kaynak uçların denetim kaydı ALICI adına düşmez (alıcı bakmadı) — app.auth._kayit_ekle
        # eylemi buraya biriktirir; koşu sonunda kurucu adına TEK "zamanlanmis_kosu" kaydı yazılır (_kosu_kaydi).
        u["_zamanlama"] = zamanlama
    return u


# ─── Hesap: bir raporu verilen etkin yetkiyle üret ─────────────────────────────────────────────────────────────────

class BosYetki(Exception):
    """Alıcının yetkisi raporu boşaltıyor — rapor ona gitmez (neden metni yalnız kurana sayı olarak döner)."""


def sahte_istek(f: Optional[List[str]] = None, ek: Optional[List[Tuple[str, str]]] = None):
    """Zamanlayıcı bağlamı için istek nesnesi (kaynak uçlar Request bekler; denetim kaydında yol görünür)."""
    from urllib.parse import urlencode

    from starlette.requests import Request
    return Request({"type": "http", "method": "GET", "path": "/zamanlayici", "headers": [],
                    "query_string": urlencode([("f", x) for x in (f or [])] + list(ek or [])).encode(),
                    "client": ("zamanlayici", 0), "server": ("zamanlayici", 0), "scheme": "http", "root_path": ""})


@contextmanager
def _alan_baglami(f: Optional[List[str]]):
    """Alan süzgeci bağlamı (istekteki alan_suzgec_kapsami'nın karşılığı) — alıcının kapsamında çözülür."""
    from app import filters as F
    from app.database import get_db
    alanlar = ()
    if f:
        F.f_ayristir(f)
        conn = get_db()
        try:
            alanlar = tuple(F.alan_suzgecleri_coz(conn, f))
            from app.auth import tesis_suzgeci_denetle
            try:
                tesis_suzgeci_denetle(conn, alanlar)    # Tur 77: `?f=` kapısının karşılığı; alıcının görmediği tesis
            except HTTPException:
                raise BosYetki("suzgec")                # kişi süzgeci gibi: rapor bu alıcıya gitmez
        finally:
            conn.close()
    tok = F._ALANLAR.set(tuple(alanlar))
    try:
        yield
    finally:
        F._ALANLAR.reset(tok)


def _firma_coz(conn, kod: Optional[str]) -> Optional[int]:
    if not kod:
        return None
    r = conn.execute("SELECT id FROM main.companies WHERE code = ?", (kod,)).fetchone()
    if r is None:
        raise BosYetki("firma")
    return r[0]


def hesapla(kaynak: Dict, e, user: dict, yil: Optional[int], firma_kodu: Optional[str], f: Optional[List[str]],
            request=None, yil_ez: bool = True, sahip_uid: Optional[int] = None,
            aralik: Optional[Tuple[str, str]] = None, ek: Optional[List[Tuple[str, str]]] = None) -> Dict:
    """Raporu `e` (Etkin) yetkisiyle üretir. kaynak: {"hazir_id": str} | {"rapor_id": int}. Dönen:
    {"tur": "hazir"|"kayitli", "out": <yanıt>, "baslik": str, "kayitli_tanim": dict|None}.
    Yetki raporu boşaltıyorsa BosYetki. Kapsam GEÇİCİ kurulur (database.gecici_kapsam) — blok bitince isteğin kendi
    kapsamı döner. sahip_uid: kayıtlı raporun "sahibi mi" sorusu kimin adına (onun gözüyle → hedef kişi; varsayılan
    user["id"])."""
    if e is None or (e.firmalar is not None and not e.firmalar):
        raise BosYetki("firma")
    kendi = _kendi_kapsami(e)
    if kendi is not None and not kendi:
        raise BosYetki("firma")     # Tur 53-P6: "yalnız kendi" + bağlı ERP adı yok (kesişimde ortak ad yok) → gitmez
    tesis = _tesis_kapsami(e)
    if tesis is not None and not tesis.ids and not tesis.atanmamis_firmalar:
        raise BosYetki("firma")     # Tur 77: kesişimde görünür tesis yok, firma boşluğuyla aynı
    if "raporlar" not in e.acik:
        raise BosYetki("ekran")
    from app import filters as F
    kisi = F.KISI_IZNI in e.acik
    if not kisi and F.kisi_suzgeci_var(f or []):
        raise BosYetki("suzgec")        # Tur 45-C: kişi alanı süzgeci alıcının kişi izni olmadan açılmaz (rapor gitmez)
    kisi_tok = F.kisi_izni_ayarla(kisi)  # kayıtlı raporun kendi süzgeci de alıcının izniyle çözülür (rapor_motoru)
    # Tur 47-L: "kendi adıyla süzme izin istemez" istisnası alıcı bağlamında KAPALI (isteği tetikleyenin adları alıcıya
    # geçmesin — fail-closed; alıcının kişi izni eski kuralla)
    ist_tok = F.isteyen_ayarla(None)
    try:
        hk = _hazir_kaydi_kaynagi(kaynak, e, user, sahip_uid) if "rapor_id" in kaynak else None
        if hk is not None:
            # Tur 89-G: hazır rapor KAYDI (Paylaş = Raporlarım'a kopya) motor tanımı taşımaz → kaydın parametreleriyle
            # hazır rapor olarak üretilir (önceden her alıcıya "boş olduğu için gitmedi" düşüyordu). Başlık kaydın adı.
            if not kisi and F.kisi_suzgeci_var(hk["f"]):
                raise BosYetki("suzgec")
            out = _hesapla_kapsamda({"hazir_id": hk["hazir_id"]}, e, user, hk["yil"], hk["firma_kodu"], hk["f"],
                                    sahte_istek(hk["f"], hk["ek"]), False, sahip_uid, hk["aralik"])
            # Tur 89-G denetim: kısmi düşüş sessiz kalmaz (kayıtlı raporla aynı kural) — görüntü `uyarilar` taşır
            return dict(out, out=dict(out["out"], uyarilar=hk["uyarilar"]), baslik=hk["ad"], dusen=hk["dusen"])
        request = request or sahte_istek(f, ek)
        return _hesapla_kapsamda(kaynak, e, user, yil, firma_kodu, f, request, yil_ez, sahip_uid, aralik)
    finally:
        F._ISTEYEN.reset(ist_tok)
        F._KISI_IZNI.reset(kisi_tok)


_HAZIR_KAYIT_EKLERI = ("kirilim", "gun", "en_az", "sira", "birim", "para_birimi")


def _hazir_kaydi_kaynagi(kaynak: Dict, e, user: dict, sahip_uid: Optional[int]) -> Optional[Dict]:
    """Kayıtlı rapor bir hazır rapor KAYDIYSA (base='hazir') parametreleri ALICININ kapsamında çözülür; değilse None.
    Süzgeci vardı ama alıcıda hiçbiri kalmadıysa rapor GENİŞLEMEZ → BosYetki (kayıtlı raporla aynı kural)."""
    from app.database import gecici_kapsam, get_db
    from app.routers import raporlar as RR
    conn = get_db()
    try:
        row = conn.execute("SELECT user_id, name, base, definition FROM main.saved_reports WHERE id = ?",
                           (kaynak["rapor_id"],)).fetchone()
        if row is None or row["base"] != RR.HAZIR_TABAN:
            return None
        mine = row["user_id"] == (user["id"] if sahip_uid is None else sahip_uid)
        with gecici_kapsam(e.firmalar, e.kurallar, satinalmaci_gizli=_ad_gizli(e), siparis_kendi=_kendi_kapsami(e),
                           tesis=_tesis_kapsami(e)):
            hp, dusen, uyari = RR._hazir_kaydi_oku(conn, row["definition"], mine)
        if not hp.get("id"):
            raise BosYetki("rapor")
        if not mine and _suzgec_tamamen_dustu(row["definition"], {"suzgec": {"firma": hp["firma"], "f": hp["f"]}}):
            raise BosYetki("suzgec")
        # Tur 89-G denetim: kısmi düşüş (ör. kişi izni olmayan alıcıda satınalmacı süzgeci) rapor GENİŞLER → yalnız sayı
        # yazılır (düşen değerin adı sızmaz); `_coz` başkasına süzgeç sayısını verir (boyut yok), kayıtlı raporla aynı metin.
        # Başkasında `_coz`un tek uyarısı aynı sayının genel cümlesidir → yerine bu (aynı kartta iki kez sayı yazılmaz)
        if not mine:
            uyari = [kismi_dusus_uyarisi(dusen)] if dusen else []
        else:
            dusen = 0
        kod = None
        if hp["firma"]:
            r = conn.execute("SELECT code FROM main.companies WHERE id = ?", (hp["firma"],)).fetchone()
            kod = r[0] if r else None
        ek = ([("n", str(hp["n"]))] if hp.get("n") else []) + [("hizmet", str(i)) for i in hp.get("hizmet") or []]
        ek += [(a, str(hp[a])) for a in _HAZIR_KAYIT_EKLERI if hp.get(a) is not None]
        return {"hazir_id": hp["id"], "ad": row["name"], "yil": hp["yil"], "firma_kodu": kod, "f": list(hp["f"] or []),
                "aralik": (hp["bas"], hp["bit"]) if hp.get("bas") and hp.get("bit") else None, "ek": ek,
                "uyarilar": list(uyari), "dusen": dusen}
    finally:
        conn.close()


def _ad_gizli(e) -> bool:
    """Tur 53-P5: "onun gözüyle" / alıcı kapsamında satınalmacı adı gizli mi — alıcının (kesişimin) ad anahtarı yoksa
    YA DA isteğin kendisi zaten gizliyse (kapsam hiçbir yolda genişlemez)."""
    from app import yetki_profili as YP
    from app.database import satinalmaci_gizli
    return satinalmaci_gizli() or not YP.satinalmaci_gorur(e.acik)


def _hesapla_kapsamda(kaynak, e, user, yil, firma_kodu, f, request, yil_ez, sahip_uid, aralik) -> Dict:
    from app.database import gecici_kapsam, get_db
    from app.services import hazir_raporlar as H
    from app.services import rapor_motoru as R
    with gecici_kapsam(e.firmalar, e.kurallar, satinalmaci_gizli=_ad_gizli(e),     # Tur 53-P5: alıcının ad anahtarı
                       siparis_kendi=_kendi_kapsami(e),                              # Tur 53-P6: alıcının "kendi"si
                       tesis=_tesis_kapsami(e)):                                     # Tur 77: alıcının tesisi ∩ istek
        with _alan_baglami(f):
            conn = get_db()
            try:
                firma = _firma_coz(conn, firma_kodu)
                if firma is not None and e.firmalar is not None and firma not in e.firmalar:
                    raise BosYetki("firma")
                if "hazir_id" in kaynak:
                    r = H.RAPOR.get(kaynak["hazir_id"])
                    if r is None:
                        raise BosYetki("rapor")
                    try:
                        H.kapi(r, e.acik)
                    except HTTPException:
                        raise BosYetki("ekran")
                    kilit = H.kilit(conn, r, H._sutun_durumlari(conn))
                    out = H.calistir(conn, r, H.Baglam(yil, firma, list(f or []), request, user, e.acik, aralik), kilit)
                    return {"tur": "hazir", "out": out, "baslik": r.soru, "kayitli_tanim": None}
                from app.routers import raporlar as RR
                row = conn.execute("SELECT id, user_id, name, definition FROM main.saved_reports WHERE id = ?",
                                   (kaynak["rapor_id"],)).fetchone()
                if row is None:
                    raise BosYetki("rapor")
                mine = row["user_id"] == (user["id"] if sahip_uid is None else sahip_uid)
                t, dusen, uyari, kapali = RR._cozumle(conn, row["definition"], mine, e.acik)
                if kapali or t is None:
                    raise BosYetki("ekran")
                if not mine and _suzgec_tamamen_dustu(row["definition"], t):
                    raise BosYetki("suzgec")
                n = 0
                if not mine:        # Tur 78: kısmi düşüş sessiz kalmaz; yalnız sayı, düşen değerin adı sızmaz
                    n = _dusen_suzgec_sayisi(conn, row["definition"])
                    if n:
                        uyari = uyari + [kismi_dusus_uyarisi(n)]
                if yil_ez:
                    t = dict(t, suzgec=dict(t["suzgec"], yil=yil))
                if aralik is not None:          # Tur 42 K1: kayan çeyrek kayıtlı raporun dönemini ezer (yıl süzgeci yok)
                    t = dict(t, donem={"bas": aralik[0], "bit": aralik[1]}, suzgec=dict(t["suzgec"], yil=None))
                if firma is not None:
                    t = dict(t, suzgec=dict(t["suzgec"], firma=firma))
                try:
                    out = R.calistir(conn, t, e.acik)
                except HTTPException:
                    raise BosYetki("ekran")
                out["uyarilar"] = uyari + out.pop("yetki_uyarilari", [])
                if aralik is not None:      # M42: kayan çeyrek veri tarihinin ilerisindeyse not (sessiz boş tablo yok)
                    vt = H.veri_tarihi_notu(conn, firma, aralik)
                    if vt:
                        out["uyarilar"].append(vt)
                return {"tur": "kayitli", "out": out, "baslik": row["name"], "kayitli_tanim": t, "dusen": n}
            finally:
                conn.close()


def kismi_dusus_uyarisi(n: int) -> str:
    """Kayıtlı ve hazır rapor kaydının ORTAK kısmi düşüş uyarısı. Sayıya alıcının yetkisiyle açılmayan süzgeç de, alıcının
    kapsamında hiç bulunmayan süzgeç değeri de girer → metin ikisini birden söyler (yalnız "yetki" eksik söylerdi)."""
    return (f"Raporun {n} süzgeci yetkiniz ya da kapsamınız dışında kaldığı için uygulanamadı; sonuç kalan "
            "süzgeçlerle, daha geniş kapsamla hesaplandı")


def paylasim_kapsam_donemi(dusen: int) -> str:
    """Paylaşım kaydının kapsam metni: süzgeç düştüyse "kendi süzgeci" demez (rapor daha geniş hesaplandı)."""
    if dusen:
        return (f"Raporun kendi dönemi; {dusen} süzgeci yetki ya da kapsam dışında kaldığı için uygulanamadı, kalan "
                "süzgeçleriyle (daha geniş kapsam)")
    return "Raporun kendi dönemi ve süzgeci"


def _dusen_suzgec_sayisi(conn, ham: str) -> int:
    """Kayıtlı raporun okuyana uygulanamayan süzgeç sayısı. `_cozumle`in düşen sayısı boyutları da katar, burada kullanılmaz."""
    from app.routers import raporlar as RR
    try:
        d = json.loads(ham).get("suzgec") or {}
    except (TypeError, ValueError, AttributeError, RecursionError):
        return 0
    return RR._coz(conn, json.dumps(d), False)[1]


def _suzgec_tamamen_dustu(ham: str, t: dict) -> bool:
    """Kayıtlı raporun firma/kimlik süzgeci vardı ama alıcının kapsamında HİÇBİRİ kalmadı → rapor alıcıya göre boş
    (süzgeç düşünce rapor GENİŞLEMEZ: başka firmanın raporu alıcının tüm firmalarıyla gönderilmez)."""
    try:
        d = json.loads(ham).get("suzgec") or {}
    except (TypeError, ValueError, AttributeError):
        return False
    s = t.get("suzgec") or {}
    if isinstance(d.get("firma"), dict) and d["firma"].get("kod") and s.get("firma") is None:
        return True
    if (d.get("f") or d.get("fk")) and not s.get("f"):
        return True
    return False


# ─── Özet (gelen kutusu ve alıcı satırı) ────────────────────────────────────────────────────────────────────────────

def _bos_mu(sonuc: Dict) -> bool:
    out = sonuc["out"]
    if sonuc["tur"] == "hazir":
        if out.get("kilit"):
            return True
        # Ayardan gelen sayı (`bos_saymaz`, birleştirme penceresi) veri değildir: yalnız onunla kalan rapor boştur.
        sayilar = [s for s in out.get("sayilar") or [] if s.get("deger") is not None and not s.get("bos_saymaz")]
        # Tur 78: kayıt yoksa 0'lar veri değildir (boş aralıkta sayımlar 0 döner, "veri yoksa gönderme" boş rapor yollardı).
        # Yalnız 0'lar düşer: bazı raporlarda `kayit` tek bir ölçünün tabanıdır (talep-siparis-gun), 0 olsa da
        # başka ölçü ya da tablo dolu olabilir; o rapor alıcıya sessizce gitmeden kalmasın. kayit None/yoksa eski kural.
        if (out.get("dayanak") or {}).get("kayit") == 0:
            sayilar = [s for s in sayilar if s["deger"] not in (0, "")]
        tablo = out.get("tablo")
        return not sayilar and not (tablo and tablo.get("satirlar"))
    return not out.get("satirlar") or (out.get("dayanak") or {}).get("satir", 0) == 0


# Tur 89-G (karar: "gelen PDF'in nasıl göründüğünü bilmiyorum"): hazır raporun gelen görüntüsü, hazır rapor sayfasının
# baskısıyla AYNI bileşenlerle çizilir (web: HazirGovde + YoneticiOzeti) → görüntü raporun yanıt biçimini taşır: tüm
# sayılar (sıra aynı), sütun grupları, dayanak, açıklama, grafik. Tablo ilk `satir` satır; kesilince `kesildi` + toplam
# satır sayısı (ekran ve baskı "İlk 50 / N satır" yazar, sessiz kesme yok). Satır kimliği (çekmece bağlantısı) taşınmaz.
# Eski kayıtlarda bu alan yok → web eski gövdeyle çizer. `uyarilar`: alıcının yetkisiyle uygulanamayan süzgeç (kısmi
# düşüş) uyarısı — web "Uygulanmayan süzgeç" kartında ve baskıda gösterir (yoksa []).
GORUNUM_ALANLARI = ("id", "konu", "soru", "aciklama", "cevap", "sayilar", "grafik", "dayanak", "kilit", "aralik",
                    "parametreler", "uyarilar")
_SATIR_ICI = ("kayit", "haric_hedef")
# Yönetici özeti sayfası olan raporlar (web YoneticiOzeti.YONETICI_OZETI_RAPORLARI ile aynı) ve listelerinin uzunluğu
YONETICI_OZETI_RAPORLARI = frozenset({"donem-ozeti"})
OZET_SATIR_EN_COK = 6


def _sayi(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v not in (float("inf"), float("-inf"))


def yonetici_adaylari(satirlar: List[Dict]) -> List[Dict]:
    """Yönetici özeti listelerinin ADAY satırları (web `ozetSatirlari` bunlardan seçer, kuralı tek yerde kalır): tasarrufu
    en yüksek 6 · en olumsuz 6 · kıyassız (teklifli 0) en büyük harcamalı 6. Tüm listeden seçilir — 50 satırlık görüntü
    kesilse de Öne çıkanlar / Dikkat isteyenler tüm listeyle aynı çıkar."""
    n = OZET_SATIR_EN_COK
    arti = sorted((s for s in satirlar if _sayi(s.get("tasarruf")) and s["tasarruf"] > 0),
                  key=lambda s: -s["tasarruf"])[:n]
    eksi = sorted((s for s in satirlar if _sayi(s.get("tasarruf")) and s["tasarruf"] < 0),
                  key=lambda s: s["tasarruf"])[:n]
    kiyassiz = sorted((s for s in satirlar if _sayi(s.get("teklifli")) and s["teklifli"] == 0 and _sayi(s.get("harcama"))),
                      key=lambda s: -s["harcama"])[:n]
    out: List[Dict] = []
    for s in arti + eksi + kiyassiz:
        if not any(s is x for x in out):
            out.append(s)
    return [{k: v for k, v in s.items() if k not in _SATIR_ICI} for s in out]


def hazir_gorunumu(out: Dict, satir: int = GORUNTU_SATIR) -> Dict:
    g: Dict[str, Any] = {k: out.get(k) for k in GORUNUM_ALANLARI}
    g["uyarilar"] = [u for u in out.get("uyarilar") or [] if isinstance(u, str)]
    t = out.get("tablo")
    if not isinstance(t, dict):
        g["tablo"] = None
        return g
    tum = t.get("satirlar") or []
    ilk = [{k: v for k, v in s.items() if k not in _SATIR_ICI} for s in tum[:satir]]
    toplam_satir = t.get("satir_sayisi") if _sayi(t.get("satir_sayisi")) else len(tum)
    g["tablo"] = {"sutunlar": t.get("sutunlar") or [], "satirlar": ilk, "toplam": t.get("toplam"), "kayit_sutun": None,
                  "sirali_sutun": t.get("sirali_sutun"), "satir_sayisi": max(toplam_satir, len(tum)),
                  "kesildi": bool(t.get("kesildi")) or len(tum) > len(ilk)}
    if out.get("id") in YONETICI_OZETI_RAPORLARI:
        g["yonetici"] = {"satirlar": yonetici_adaylari(tum), "listelenen": len(tum)}
    return g


def ozet(sonuc: Dict, satir: int = GORUNTU_SATIR) -> Dict:
    """Postanın içeriği: cevap cümlesi + ≤4 sayı + ilk GORUNTU_SATIR satır + dayanak. Sayılar ham (biçim arayüzde)."""
    out = sonuc["out"]
    if sonuc["tur"] == "hazir":
        tablo = out.get("tablo") or {}
        d = out.get("dayanak") or {}
        return {"tur": "hazir", "soru": out.get("soru"), "cevap": out.get("cevap"),
                "sayilar": [{"ad": s["ad"], "deger": s["deger"], "birim": s.get("birim"), "n": s.get("n"),
                             "neden": s.get("neden")} for s in (out.get("sayilar") or [])[:4]],
                "sutunlar": tablo.get("sutunlar") or [], "satirlar": [
                    {k: v for k, v in s.items() if k != "kayit"} for s in (tablo.get("satirlar") or [])[:satir]],
                "satir_sayisi": tablo.get("satir_sayisi") or 0,
                "dayanak": {"kayit": d.get("kayit"), "kur_yok": d.get("kur_yok"),
                            "veri_yok": [x.get("ad") + ": " + str(x.get("neden")) for x in d.get("veri_yok") or []],
                            "kapsam_notu": d.get("kapsam_notu"), "notlar": d.get("notlar") or []},
                "veri_yok": _bos_mu(sonuc),
                "hazir_gorunum": hazir_gorunumu(out, satir)}
    olc = out.get("olculer") or []
    toplam = out.get("toplam") or {}
    sutunlar = [{"anahtar": "_etiket", "baslik": (out.get("taban") or {}).get("title") or "Satır", "tur": "text"}]
    sutunlar += [{"anahtar": m["key"], "baslik": m["title"], "tur": "money" if m.get("bicim") == "para" else "fiyat" if m.get("bicim") == "birim_fiyat" else "num"}
                 for m in olc]
    satirlar = []
    for s in out.get("satirlar") or []:
        if len(satirlar) >= satir:
            break
        etiket = s.get("etiket") if s.get("tur") == "grup" else " · ".join(
            str(v) for v in (s.get("hucreler") or {}).values() if v is not None)
        satirlar.append({"_etiket": etiket, **{m["key"]: (s.get("degerler") or {}).get(m["key"]) for m in olc}})
    d = out.get("dayanak") or {}
    bos = _bos_mu(sonuc)
    # Tur 63-F (Mesaj 41 J): gelen kutusu iletilen bir çıktıdır — gizli notta yalnız rozet + kayıt sayısı (okuyandan
    # bağımsız), açık notta çıkarılanlar tablosu. Dayanak notlarının BAŞINA çıkarma satırı.
    from app.services import haric_tutma as HT
    haric = HT.okuyana_gore(out.get("haric"), False)
    return {"tur": "kayitli", "soru": sonuc["baslik"], "haric": haric,
            "cevap": (f"{sonuc['baslik']}: {d.get('satir', 0)} satır" if not bos else f"{sonuc['baslik']}: {VERI_YOK}"),
            "sayilar": [{"ad": m["title"], "deger": (toplam.get("degerler") or {}).get(m["key"]),
                         "birim": "TRY" if m.get("bicim") == "para" else None,
                         "n": (toplam.get("n") or {}).get(m["key"]), "neden": None} for m in olc[:4]],
            "sutunlar": sutunlar, "satirlar": satirlar, "satir_sayisi": d.get("satir", 0),
            "dayanak": {"kayit": d.get("kalem"), "kur_yok": d.get("kur_yok"), "veri_yok": [],
                        "kapsam_notu": None,
                        "notlar": HT.disa_aktarim_notlari(out.get("haric")) + list(out.get("uyarilar") or [])},
            "veri_yok": bos}


# ─── Zamanlama: vade hesabı ─────────────────────────────────────────────────────────────────────────────────────────

def saat_dogrula(saat) -> str:
    try:
        s, d = str(saat).split(":")
        s, d = int(s), int(d)
    except (ValueError, AttributeError):
        raise HTTPException(400, "Saat SS:DD biçiminde olmalı")
    if not (0 <= s <= 23 and 0 <= d <= 59):
        raise HTTPException(400, "Saat SS:DD biçiminde olmalı")
    return f"{s:02d}:{d:02d}"


def gun_dogrula(siklik: str, gun) -> Optional[int]:
    if siklik == "gunluk":
        return None
    if isinstance(gun, bool) or not isinstance(gun, int):
        raise HTTPException(400, "Gün seçin")
    if siklik == "haftalik" and not 0 <= gun <= 6:
        raise HTTPException(400, "Haftanın günü 0 (Pzt) – 6 (Paz)")
    if siklik == "aylik" and not 1 <= gun <= 28:
        raise HTTPException(400, "Ayın günü 1–28 (her ay var olan gün)")
    return gun


def son_vade(siklik: str, gun: Optional[int], saat: str, simdi: datetime) -> datetime:
    """simdi'ye eşit ya da önceki en son vade."""
    s, d = (int(x) for x in saat.split(":"))
    if siklik == "gunluk":
        c = simdi.replace(hour=s, minute=d, second=0, microsecond=0)
        return c if c <= simdi else c - timedelta(days=1)
    if siklik == "haftalik":
        c = simdi.replace(hour=s, minute=d, second=0, microsecond=0) - timedelta(days=(simdi.weekday() - gun) % 7)
        return c if c <= simdi else c - timedelta(days=7)
    c = simdi.replace(day=gun, hour=s, minute=d, second=0, microsecond=0)
    if c <= simdi:
        return c
    y, m = (simdi.year, simdi.month - 1) if simdi.month > 1 else (simdi.year - 1, 12)
    return c.replace(year=y, month=m)


def sonraki_vade(siklik: str, gun: Optional[int], saat: str, simdi: datetime) -> datetime:
    c = son_vade(siklik, gun, saat, simdi)
    if siklik == "gunluk":
        return c + timedelta(days=1)
    if siklik == "haftalik":
        return c + timedelta(days=7)
    y, m = (c.year, c.month + 1) if c.month < 12 else (c.year + 1, 1)
    return c.replace(year=y, month=m)


def siklik_metni(siklik: str, gun: Optional[int], saat: str) -> str:
    if siklik == "gunluk":
        return f"her gün {saat}"
    if siklik == "haftalik":
        return f"her {GUN_ADLARI[gun]} {saat}"
    return f"her ayın {gun}’i {saat}"


def simdi_tr() -> datetime:
    """Türkiye saatiyle şimdi (saat dilimsiz; vade ve ZAMAN_BICIMI ile aynı biçim). Sunucunun saat diliminden bağımsız."""
    return datetime.now(TR_SAATI).replace(tzinfo=None)


def kayan_aralik(kayan: str, gun: datetime) -> Optional[Tuple[str, str]]:
    """Kayan dönem → (bas, bit) ISO, iki uç dahil; aralık olmayan dönemde None. Gönderimin ve önizlemenin TEK hesabı.
    Saat dilimli an Türkiye saatine çevrilir; dilimsiz an (vade) zaten duvar saatidir. Hafta Pazartesi–Pazar. "Bu" dönemler
    takvim dönemini tam verir (bu çeyrek gibi); "Son N gün" bugün dahil N gündür."""
    if kayan not in ARALIK_DONEMLERI:
        return None
    if isinstance(gun, datetime) and gun.tzinfo is not None:
        gun = gun.astimezone(TR_SAATI)
    g = date(gun.year, gun.month, gun.day)
    if kayan == "dun":
        a = b = g - timedelta(days=1)
    elif kayan in ("bu_hafta", "gecen_hafta"):
        a = g - timedelta(days=g.weekday() + (7 if kayan == "gecen_hafta" else 0))
        b = a + timedelta(days=6)
    elif kayan in ("son_7_gun", "son_30_gun"):
        a, b = g - timedelta(days=(7 if kayan == "son_7_gun" else 30) - 1), g
    elif kayan in ("bu_ay", "gecen_ay"):
        y, m = (g.year, g.month) if kayan == "bu_ay" else ((g.year - 1, 12) if g.month == 1 else (g.year, g.month - 1))
        a, b = date(y, m, 1), date(y, m, monthrange(y, m)[1])
    else:
        y, q = g.year, (g.month - 1) // 3 + 1
        if kayan == "gecen_ceyrek":
            y, q = (y - 1, 4) if q == 1 else (y, q - 1)
        a, b = date(y, (q - 1) * 3 + 1, 1), date(y, q * 3, monthrange(y, q * 3)[1])
    return a.isoformat(), b.isoformat()


def ceyrek_araligi(kayan: str, gun: datetime) -> Optional[Tuple[str, str]]:
    """Kayan çeyrek → (bas, bit); çeyrek olmayan dönemde None (Raporlarım kaydı yalnız çeyrek alır)."""
    return kayan_aralik(kayan, gun) if kayan in CEYREK_DONEMLERI else None


def donem_yili(kayan: str, vade: datetime, sabit_yil: Optional[int]) -> Optional[int]:
    if kayan == "bu_yil":
        return vade.year
    if kayan == "gecen_yil":
        return vade.year - 1
    if kayan == "tum" or kayan in ARALIK_DONEMLERI:
        return None
    return sabit_yil


# ─── Zamanlama: çalıştır ───────────────────────────────────────────────────────────────────────────────────────────

def klasor() -> str:
    from app import database as _db
    return os.path.join(os.path.dirname(os.path.abspath(_db.DB_PATH)), KLASOR_ADI)


def _xlsx_uret(sonuc: Dict, user: dict) -> Optional[bytes]:
    from app.routers import raporlar as RR
    from app.routers.export import _build
    out = sonuc["out"]
    if sonuc["tur"] == "hazir":
        return RR._hazir_xlsx(out, user)
    cols, rows = RR._excel_satirlari(out)
    notlar = RR._excel_notlari(out) + list(out.get("uyarilar") or [])
    taban = sum(1 for s in out["satirlar"] if s["tur"] == "satir")
    return _build(sonuc["baslik"], "Rapor", cols, rows, out["dayanak"]["suzgec"], notlar, satir_sayisi=taban,
                  extra_sheets=[RR.excel_aciklamalari(out)] + RR.haric_sayfalari(out),  # 63-E Açıklamalar + 63-F Çıkarılanlar
                  ust_satirlar=RR.HT.excel_ust_satirlari(out.get("haric")))   # F2: işaret tablonun hemen üstünde


def _veri_disi(conn):
    """Tur 63-C: gelen kutusu (gelen_raporlar) ve zamanlama durumu (rapor_zamanlama son_calisma/son_sonuc) hiçbir
    analiz hesabının girdisi değildir — bu yazımlar içgörü önbelleğini düşürmez (T17G `veri_disi_yazim`; kanıt yoksa
    normal geçersizleşme). Geç içe aktarma: döngü yok."""
    from app.services.analytics.icgoru import veri_disi_yazim
    return veri_disi_yazim(conn)


def _dosya_adi(gid: int, kaynak: Dict, vade: datetime) -> str:
    ad = kaynak.get("hazir_id") or f"rapor-{kaynak.get('rapor_id')}"
    guvenli = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in str(ad))[:60]
    return f"{gid}-{guvenli}_{vade:%Y-%m-%d}.xlsx"


def _gecici_dosya(xlsx: bytes) -> str:
    """Excel'i kilit DIŞINDA geçici ada yazar (yazma işlemi kısa kalsın); yarım dosya bırakmaz."""
    os.makedirs(klasor(), exist_ok=True)
    yol = os.path.join(klasor(), f".yaziliyor-{uuid.uuid4().hex}.tmp")
    try:
        with open(yol, "wb") as fh:
            fh.write(xlsx)
    except BaseException:
        _dosya_kaldir(yol)
        raise
    return yol


def _dosya_kaldir(yol: Optional[str]) -> None:
    if yol and os.path.isfile(yol):
        try:
            os.remove(yol)
        except OSError:
            _log.warning("Gelen rapor dosyası silinemedi: %s", os.path.basename(yol))


def _kutuya_yaz(conn, uid: int, z, kaynak: Dict, vade: datetime, kapsam: Dict, baslik: str, icerik: Dict,
                xlsx: Optional[bytes], yoksa: Optional[Tuple[str, tuple]] = None) -> Optional[int]:
    """Bir gelen kaydı = TEK kısa yazma işlemi (INSERT → dosya adı → commit). Dosya önce kilit dışında geçici ada
    yazılır; hata olursa işlem geri alınır ve geçici/son dosya silinir (sahipsiz dosya kalmaz). Çağıranın açık işlemi
    olmamalıdır (commit burada).
    Tur 62-A (BORC B8): `yoksa` = (gelen_raporlar koşulu, parametreler) — kayıt YALNIZ bu koşulu sağlayan kayıt yoksa
    yazılır; denetim ile yazım tek INSERT … WHERE NOT EXISTS deyimidir. SQLite yazan deyimde okumadan ÖNCE yazma kilidini
    alır (WAL'de bayat anlık görüntüyle yazamaz) → iki iş parçacığı ya da iki SÜREÇ aynı alıcıya ikinci kaydı yazamaz.
    Koşul tutmazsa hiçbir şey yazılmaz, geçici dosya silinir, None döner."""
    gecici = son = None
    if xlsx is not None:
        if len(xlsx) > DOSYA_TAVAN:
            icerik["dosya_notu"] = "Excel dosyası boyut tavanını aştı, saklanmadı — raporu Denk'te açın"
        else:
            gecici = _gecici_dosya(xlsx)
    with _veri_disi(conn):          # Tur 63-C: gelen kutusu analiz girdisi değil — önbellek düşmez
        try:
            degerler = (uid, kaynak.get("rapor_id"), kaynak.get("hazir_id"), z["id"] if z is not None else None,
                        datetime.now().strftime(ZAMAN_BICIMI), json.dumps(kapsam, ensure_ascii=False), baslik,
                        json.dumps(icerik, ensure_ascii=False, default=str))
            sutunlar = "kullanici_id, rapor_id, hazir_id, zamanlama_id, olusma, kapsam, baslik, ozet_json"
            if yoksa is None:
                cur = conn.execute(f"INSERT INTO gelen_raporlar({sutunlar}) VALUES (?,?,?,?,?,?,?,?)", degerler)
            else:
                cur = conn.execute(f"INSERT INTO gelen_raporlar({sutunlar}) SELECT ?,?,?,?,?,?,?,? WHERE NOT EXISTS "
                                   f"(SELECT 1 FROM gelen_raporlar WHERE {yoksa[0]})", (*degerler, *yoksa[1]))
                if cur.rowcount == 0:                       # başka istek/süreç bu arada yazdı: ikinci kayıt yok
                    conn.rollback()
                    _dosya_kaldir(gecici)
                    return None
            gid = cur.lastrowid
            if gecici is not None:
                ad = _dosya_adi(gid, kaynak, vade)
                son = os.path.join(klasor(), ad)
                os.replace(gecici, son)
                gecici = None
                conn.execute("UPDATE gelen_raporlar SET dosya_yolu = ? WHERE id = ?", (ad, gid))
            conn.commit()
            return gid
        except BaseException:
            conn.rollback()
            _dosya_kaldir(gecici)
            _dosya_kaldir(son)
            raise


def budama(conn, simdi: Optional[datetime] = None) -> int:
    """Kullanıcı başına son KUTU_SAKLAMA kayıt + KUTU_GUN günden yeni olanlar kalır; düşen kaydın dosyası da silinir."""
    simdi = simdi or datetime.now()
    sinir = (simdi - timedelta(days=KUTU_GUN)).strftime(ZAMAN_BICIMI)
    rows = conn.execute(
        "SELECT id, dosya_yolu FROM gelen_raporlar g WHERE olusma < ? OR id NOT IN (SELECT g2.id FROM gelen_raporlar g2 "
        "WHERE g2.kullanici_id = g.kullanici_id ORDER BY g2.id DESC LIMIT ?)", (sinir, KUTU_SAKLAMA)).fetchall()
    for r in rows:
        conn.execute("DELETE FROM gelen_raporlar WHERE id = ?", (r[0],))
        dosya_sil(r[1])
    return len(rows)


def dosya_sil(ad: Optional[str]) -> None:
    yol = dosya_yolu(ad)
    if yol and os.path.isfile(yol):
        try:
            os.remove(yol)
        except OSError:
            _log.warning("Gelen rapor dosyası silinemedi: %s", ad)


def dosya_yolu(ad: Optional[str]) -> Optional[str]:
    """Saklanan GÖRELİ ad → mutlak yol; klasör dışına çıkan ad None (yol geçişi yok)."""
    if not ad:
        return None
    k = os.path.realpath(klasor())
    yol = os.path.realpath(os.path.join(k, ad))
    return yol if os.path.dirname(yol) == k else None


def zamanlama_kaynagi(z) -> Dict:
    return {"hazir_id": z["hazir_id"]} if z["hazir_id"] else {"rapor_id": z["rapor_id"]}


def yetki_izi(e) -> Dict:
    """Gelen kaydının üretildiği andaki alıcı kapsamı (firma + sütun kuralı + varsa tesis). Açılışta GÜNCEL yetki bundan
    darsa içerik gösterilmez ("yetkiniz değişti"). Alıcının KENDİ yetkisidir; yanıtta dönmez. Tur 77: tesis kısıtı yokken
    kayıt birebir eskisi (`tesis` anahtarı yok = üretildiği anda kısıtsız)."""
    iz = {"firmalar": None if e.firmalar is None else sorted(e.firmalar),
          "kurallar": {a: sorted(d) for a, d in e.kurallar}}
    if e.tesisler is not None:
        iz["tesis"] = {"ids": sorted(e.tesisler.ids), "atanmamis": sorted(e.tesisler.atanmamis_firmalar)}
    if e.siparis_kendi:
        iz["kendi"] = True
    return iz


def yetki_daraldi(iz: Optional[Dict], e) -> bool:
    """Güncel yetki `e`, kaydın üretildiği kapsamı (iz) KAPSAMIYORSA True. İz yoksa (eski kayıt) üretim kapsamı bilinmez:
    firma, sütun kuralı ya da tesis kısıtlı kullanıcıda daralmış sayılır (fail-closed); kısıtsız kullanıcı ve yönetici etkilenmez."""
    if e.firmalar is not None and not e.firmalar:
        return True
    t = e.tesisler      # Tur 77
    if t is not None and not t.ids and not t.atanmamis_firmalar:
        return True
    if not isinstance(iz, dict):
        return e.firmalar is not None or t is not None or bool(e.kurallar) or e.siparis_kendi
    if e.siparis_kendi and not iz.get("kendi"):      # kayıt "tümü" kapsamında üretildi, kullanıcı artık yalnız kendini görüyor
        return True
    eski_f = iz.get("firmalar")
    if e.firmalar is not None and (eski_f is None or not set(eski_f) <= set(e.firmalar)):
        return True
    eski_k = iz.get("kurallar") or {}
    for a, d in e.kurallar:
        if a not in eski_k or not set(eski_k[a]) <= set(d):
            return True
    if t is not None:   # Tur 77: `tesis` izi yok = üretildiğinde kısıtsız, güncel kısıt onu kapsamaz
        eski_t = iz.get("tesis")
        if (not isinstance(eski_t, dict) or not set(eski_t.get("ids") or ()) <= t.ids
                or not set(eski_t.get("atanmamis") or ()) <= t.atanmamis_firmalar):
            return True
    return False


_ALINDI_SQL = "kullanici_id = ? AND zamanlama_id = ? AND json_extract(kapsam, '$.vade') = ?"


# Tur 62-A5: kurana bilgi kaydı (Gelen'de "N alıcıya gitmedi …") aynı vade için TEK — kayıt `tur: bilgi`, vadesi
# `bilgi.vade`de (sonuç sayacı; kapsam.vade bilerek boş: kurucunun kendi teslimini "alındı" saydırmaz). Aynı vade ikinci
# kez koşarsa ("hata" devralması, eşzamanlı koşu, 600 sn tavanı sonrası) alıcı teslimiyle aynı koşullu yazım: yazılmaz.
_BILGI_SQL = ("kullanici_id = ? AND zamanlama_id = ? AND json_extract(ozet_json, '$.tur') = 'bilgi' "
              "AND json_extract(ozet_json, '$.bilgi.vade') = ?")


BILGI_GIDERILDI = "önceki koşuda gitmeyen alıcılar sonradan teslim aldı — bu gönderimde eksik kalan yok"


def _bilgi_var(conn, sahip: int, zid: int, vade: str) -> bool:
    return conn.execute(f"SELECT 1 FROM gelen_raporlar WHERE {_BILGI_SQL}", (sahip, zid, vade)).fetchone() is not None


def _bilgi_guncelle(conn, sahip: int, zid: int, vade: str, icerik: Dict) -> None:
    """Tur 62-A9 (Ş-c): aynı vadenin kurana bilgi kaydı (TEK kayıt) bu koşunun güncel durumuyla yeniden yazılır —
    yeni kayıt açılmaz (tek kayıt kuralı); okunma durumu değişmez. Kısa işlem; çağıranın açık işlemi olmamalıdır."""
    with _veri_disi(conn):
        conn.execute(f"UPDATE gelen_raporlar SET ozet_json = ? WHERE id = (SELECT id FROM gelen_raporlar WHERE {_BILGI_SQL} "
                     "ORDER BY id LIMIT 1)", (json.dumps(icerik, ensure_ascii=False, default=str), sahip, zid, vade))
        conn.commit()


def _zaten_alindi(conn, uid: int, zid: int, vade: str) -> bool:
    """Aynı zamanlamanın aynı vadesi bu alıcıya zaten teslim edildi mi (alıcı bazında "alındı"). Ön süzgeç (üretimi
    boşa koşturmaz); yarışa karşı asıl koruma yazma anında aynı koşul (_kutuya_yaz `yoksa`, Tur 62-A B8)."""
    return conn.execute(f"SELECT 1 FROM gelen_raporlar WHERE {_ALINDI_SQL}", (uid, zid, vade)).fetchone() is not None


ALICI_ADI_EN_COK = 10
PAYLASIM_IZNI_YOK = "rolünüz paylaşmaya izin vermiyor, rapor yalnız size gönderildi"
GELEN_YAZILAMADI = "INBOX_WRITE_FAILED"   # Mesaj 39 karar 8: alıcının kutusuna kayıt yazılamadı (kişi başı sonuç kodu)
GECMIS_EN_COK = 10                       # Zamanlananlar › Gönderim geçmişi: son N koşu


def sonraki_vadeler(siklik: str, gun: Optional[int], saat: str, simdi: datetime, adet: int = 3) -> List[str]:
    """Mesaj 39 karar 9: kayıttan sonra görünen sonraki N gönderim zamanı (ZAMAN_BICIMI)."""
    out, v = [], simdi
    for _ in range(adet):
        v = sonraki_vade(siklik, gun, saat, v)
        out.append(v.strftime(ZAMAN_BICIMI))
    return out


def gonderim_gecmisi(conn, zid: int, adet: int = GECMIS_EN_COK) -> List[Dict]:
    """Mesaj 39 karar 9 — bir zamanlamanın son koşuları, hata ve "veri yok" dahil. Kaynak: koşu-alıcı başına yazılan
    "zamanlanmis_kosu" denetim kaydı (_kosu_kaydi) + açılma (gelen_raporlar.okundu). Kayıt yazılamamışsa o alıcı burada
    eksik görünür (denetim kaydı koşuyu düşürmez); denetim saklama süresinden eski koşu listede yoktur."""
    rows = conn.execute(
        "SELECT json_extract(detail, '$.vade') AS vade, json_extract(detail, '$.alici_id') AS alici, "
        "json_extract(detail, '$.sonuc') AS sonuc FROM audit_log WHERE action = 'zamanlanmis_kosu' "
        "AND json_extract(detail, '$.zamanlama_id') = ? ORDER BY id DESC LIMIT 2000", (zid,)).fetchall()
    kosular: Dict[str, Dict] = {}
    for vade, alici, durum in rows:
        if vade is None:
            continue
        if vade not in kosular:
            if len(kosular) >= adet:
                continue
            kosular[vade] = {"vade": vade, "gonderilen": 0, "bos_yetki": 0, "veri_yok": 0, "hata": 0, "acilan": 0,
                             "hatali": []}
        k = kosular[vade]
        if durum == "gonderildi":
            k["gonderilen"] += 1
        elif durum == "bos_yetki":
            k["bos_yetki"] += 1
        elif durum == "veri_yok_gonderilmedi":
            k["veri_yok"] += 1
        else:
            k["hata"] += 1
            if len(k["hatali"]) < ALICI_ADI_EN_COK and isinstance(alici, int):
                k["hatali"].append(gorunen_ad(conn, alici) or f"#{alici}")
    for k in kosular.values():
        k["acilan"] = conn.execute(
            "SELECT COUNT(*) FROM gelen_raporlar WHERE zamanlama_id = ? AND json_extract(kapsam, '$.vade') = ? "
            "AND okundu = 1", (zid, k["vade"])).fetchone()[0]
    return sorted(kosular.values(), key=lambda k: k["vade"], reverse=True)


def _atla(conn, z, v: str, neden: str) -> Dict:
    sonuc = {"vade": v, "alici": 0, "gonderilen": 0, "bos_yetki": 0, "veri_yok": 0, "gonderilmeyen_veri_yok": 0,
             "hata": 0, "atlandi": neden}
    _log.warning("Zamanlama %s atlandı: %s", z["id"], neden)
    with _veri_disi(conn):
        conn.execute("UPDATE rapor_zamanlama SET son_sonuc = ? WHERE id = ?", (json.dumps(sonuc, ensure_ascii=False),
                                                                              z["id"]))
        conn.commit()
    return sonuc


def _kosu_kaydi(conn, z, v: str, uid: int, durum: str, baglam: Dict) -> None:
    """Koşu-alıcı başına TEK denetim kaydı: KURUCU adına "zamanlanmis_kosu", hedef = alıcının kullanıcı adı. Kaynak uçların
    bu koşuda bastırılan kayıt eylemleri (alıcı bakmadı) ayrıntıda `kaynak_eylemleri`. Kayıt yazılamazsa koşu düşmez."""
    from app.auth import denetim
    try:
        sahip = conn.execute("SELECT id, username FROM main.users WHERE id = ?", (z["sahip"],)).fetchone()
        alici = conn.execute("SELECT username FROM main.users WHERE id = ?", (uid,)).fetchone()
    except Exception:
        _log.exception("Zamanlanmış koşu denetim kaydı hazırlanamadı: zamanlama %s alıcı %s", z["id"], uid)
        return
    denetim(sahte_istek(), "zamanlanmis_kosu", user={"id": sahip[0], "username": sahip[1]} if sahip else None,
            target=alici[0] if alici else f"#{uid}",
            detail={"zamanlama_id": z["id"], "alici_id": uid, "vade": v, "sonuc": durum,
                    "kaynak_eylemleri": sorted(set(baglam.get("eylemler") or []))})


def zamanlama_alicilari(conn, z, kurucu_acik) -> Tuple[List[int], List[int]]:
    """Koşuya girecek alıcılar ve kurucunun "Paylaşabilir" izni yoksa düşenler (Tur 60-B: koşu yalnız kurana gider)."""
    hedefler = [(a.get("tur"), a.get("id")) for a in json.loads(z["alicilar"] or "[]") if isinstance(a, dict)]
    uids = hedef_kullanicilari(conn, [(t, i) for t, i in hedefler if t in HEDEF_TURLERI and isinstance(i, int)])
    izinsiz = [] if "rapor.paylas" in kurucu_acik else [u for u in uids if u != z["sahip"]]
    return ([u for u in uids if u == z["sahip"]] if izinsiz else uids), izinsiz


def calistir_zamanlama(conn, z, vade: datetime) -> Dict:
    """Bir zamanlamanın bir vadesi: her alıcı için KENDİ yetkisiyle üretim → kutusu. Sonuç sayaçları.
    Alıcı başına izolasyon (B3/B4): üretim (hesap + Excel) yazma kilidi DIŞINDA; her teslim kendi kısa işlemi; bir alıcının
    hatası yalnız onu düşürür (sayılır, adı kurana bildirilir). Aynı vade bir alıcıya bir kez. Devre dışı kurucu → atlanır."""
    from app import yetki_profili as YP
    v = vade.strftime(ZAMAN_BICIMI)
    sahip = conn.execute("SELECT is_active FROM users WHERE id = ?", (z["sahip"],)).fetchone()
    if not sahip or not sahip[0]:
        return _atla(conn, z, v, "kurucu devre dışı — zamanlama çalışmadı")
    # Tur 50 DOGRULAMA Ş1: kurucunun "Zamanlayabilir" izni kaldırıldıysa zamanlaması da durur (açılınca kaldığı yerden).
    kurucu_acik = YP.kullanici_etkin(conn, z["sahip"]).acik
    if "rapor.zamanla" not in kurucu_acik:
        return _atla(conn, z, v, "kurucunun zamanlama izni kapalı — zamanlama çalışmadı")
    kaynak = zamanlama_kaynagi(z)
    kapsam_d = json.loads(z["kapsam"] or "{}")
    # Tur 60-B (DOGRULAMA-50 Ş3): kurucunun "Paylaşabilir" izni yoksa (kurulduktan sonra kalktıysa da) koşu yalnız kurana
    # gider — başkasının kutusuna düşürmek paylaşmaktır. Düşen alıcı sayısı sonuçta (sessiz kesme yok).
    uids, izinsiz = zamanlama_alicilari(conn, z, kurucu_acik)
    yil = donem_yili(z["kayan_donem"], vade, kapsam_d.get("yil"))
    sonuc_sayac = {"vade": v, "alici": len(uids), "gonderilen": 0, "bos_yetki": 0,
                   "veri_yok": 0, "gonderilmeyen_veri_yok": 0, "hata": 0, "zaten_alindi": 0}
    if izinsiz:
        sonuc_sayac["paylasim_izni_yok"] = len(izinsiz)
    # Tur 41 P: hazır raporun saklı dönem aralığı ve dönem özeti parametreleri (n, hizmet) koşuda aynen uygulanır
    aralik = (kapsam_d["bas"], kapsam_d["bit"]) if kapsam_d.get("bas") and kapsam_d.get("bit") else None
    kayan_ar = kayan_aralik(z["kayan_donem"], vade)       # Tur 42 K1 · Tur 78: kayan dönem her vadede o günün aralığı
    if kayan_ar is not None:
        aralik = kayan_ar
    ek = ([("n", str(kapsam_d["n"]))] if kapsam_d.get("n") else []) + [("hizmet", str(i)) for i in kapsam_d.get("hizmet") or []]
    ek += [(ad, str(kapsam_d[ad])) for ad in ("kirilim", "gun", "en_az", "sira", "birim", "para_birimi")
           if kapsam_d.get(ad) is not None]   # Tur 42 K1 · Tur 46-C sıralama ölçütü
    from app.services.hazir_raporlar import _tr_tarih
    donem_metni = (f"{KAYAN_DONEMLER[z['kayan_donem']]} ({_tr_tarih(aralik[0])}–{_tr_tarih(aralik[1])})" if kayan_ar
                   else f"{_tr_tarih(aralik[0])}–{_tr_tarih(aralik[1])}" if aralik
                   else KAYAN_DONEMLER.get(z["kayan_donem"], z["kayan_donem"]))
    kapsam = {"yil": yil, "firma": kapsam_d.get("firma"), "f": kapsam_d.get("f") or [],
              "donem": donem_metni,
              "siklik": siklik_metni(z["siklik"], z["gun"], z["saat"]), "vade": v}
    parametre = {a: kapsam_d[a] for a in GORUNTU_PARAMETRELERI if kapsam_d.get(a) not in (None, "", [])}
    if parametre:           # Tur 83-E: İlk N, sıralama, hizmet, kırılım, pencere görüntüde yazılır ve "Denk'te aç"a taşınır
        kapsam["parametre"] = parametre
    kurulan = gorunen_ad(conn, z["sahip"])
    xlsx_kosulu = YP.ESLEME.get("GET /api/raporlar/hazir/{hazir_id}.xlsx")
    basarisiz: List[str] = []
    basarisiz_uid: List[int] = []
    for uid in uids:
        if _zaten_alindi(conn, uid, z["id"], v):
            sonuc_sayac["zaten_alindi"] += 1
            continue
        baglam: Dict[str, Any] = {"eylemler": []}
        durum: Optional[str] = "hata"
        try:
            e = YP.kullanici_etkin(conn, uid)
            user = kullanici_sozlugu(conn, uid, e, zamanlama=baglam)
            try:
                s = hesapla(kaynak, e, user, yil, kapsam_d.get("firma"), kapsam_d.get("f") or [],
                            yil_ez=z["kayan_donem"] != "sabit", aralik=aralik, ek=ek)
            except BosYetki:
                sonuc_sayac["bos_yetki"] += 1
                durum = "bos_yetki"
                continue
            icerik = ozet(s)
            if icerik["veri_yok"]:
                sonuc_sayac["veri_yok"] += 1
                if z["veri_yoksa"] == "gonderme":
                    sonuc_sayac["gonderilmeyen_veri_yok"] += 1
                    durum = "veri_yok_gonderilmedi"
                    continue
            icerik["kurulan"] = kurulan
            icerik["bicim"] = z["bicim"]
            from app.services import haric_tutma as _HT     # Tur 63-F (KAPI 7): son gönderimden beri kural değişimi
            from app.database import gecici_kapsam
            with gecici_kapsam(e.firmalar, e.kurallar, tesis=_tesis_kapsami(e)):     # Tur 77 (denetim B1): alıcının kapsamı
                icerik["yeni_kural"] = _HT.yeni_kural_ozeti(conn, uid, z["id"])
            icerik["yetki_izi"] = yetki_izi(e)
            xlsx = None
            if z["bicim"] in ("xlsx", "ikisi") and YP.kosul_saglanir(xlsx_kosulu, e.acik):
                from app.database import gecici_kapsam
                with gecici_kapsam(e.firmalar, e.kurallar, satinalmaci_gizli=_ad_gizli(e),    # Tur 53-P5
                                   siparis_kendi=_kendi_kapsami(e),                         # Tur 53-P6
                                   tesis=_tesis_kapsami(e)):                                # Tur 77
                    xlsx = _xlsx_uret(s, user)
            elif z["bicim"] in ("xlsx", "ikisi"):
                icerik["dosya_notu"] = "Excel indirme yetkiniz yok — dosya eklenmedi"
            if _kutuya_yaz(conn, uid, z, kaynak, vade, kapsam, s["baslik"], icerik, xlsx,
                           yoksa=(_ALINDI_SQL, (uid, z["id"], v))) is None:
                sonuc_sayac["zaten_alindi"] += 1          # Tur 62-A B8: eşzamanlı koşu bu vadeyi bu arada teslim etti
                durum = None                              # koşu kaydı yok (ön süzgeçteki "zaten alındı" ile aynı)
                continue
            sonuc_sayac["gonderilen"] += 1
            durum = "gonderildi"
        except Exception:
            conn.rollback()
            _log.exception("Zamanlanmış rapor üretilemedi: zamanlama %s alıcı %s", z["id"], uid)
            sonuc_sayac["hata"] += 1
            basarisiz.append(gorunen_ad(conn, uid) or f"#{uid}")
            basarisiz_uid.append(uid)
        finally:
            if durum is not None:
                _kosu_kaydi(conn, z, v, uid, durum, baglam)
    if basarisiz:
        sonuc_sayac["basarisiz"] = basarisiz[:ALICI_ADI_EN_COK]
    # Tur 62-A9 (DOGRULAMA-62A2 Ş-c): bu koşuda üretilemeyen ama bu arada (eşzamanlı koşu) teslim alınmış alıcı bilgide
    # "üretilemedi" diye geçmez — kurana bilgi o vadenin GÜNCEL durumunu söyler.
    kalan = [(u, ad) for u, ad in zip(basarisiz_uid, basarisiz) if not _zaten_alindi(conn, u, z["id"], v)]
    bilgi_sayac = dict(sonuc_sayac, hata=len(kalan))
    bilgi_sayac.pop("basarisiz", None)
    if kalan:
        bilgi_sayac["basarisiz"] = [ad for _u, ad in kalan][:ALICI_ADI_EN_COK]
    bilgi = []
    if sonuc_sayac.get("paylasim_izni_yok"):        # Tur 60-B2: kurana görünür (sessiz kesme yok) — Gelen'de bilgi kaydı
        bilgi.append(f"{sonuc_sayac['paylasim_izni_yok']} alıcıya gitmedi: {PAYLASIM_IZNI_YOK}")
    if sonuc_sayac["bos_yetki"]:
        bilgi.append(f"{sonuc_sayac['bos_yetki']} alıcıya {BOS_YETKI}")
    if sonuc_sayac["gonderilmeyen_veri_yok"]:
        bilgi.append(f"{sonuc_sayac['gonderilmeyen_veri_yok']} alıcıya gönderilmedi: {VERI_YOK}")
    if kalan:
        adlar = ", ".join(ad for _u, ad in kalan[:ALICI_ADI_EN_COK]) + (" …" if len(kalan) > ALICI_ADI_EN_COK else "")
        bilgi.append(f"{len(kalan)} alıcı için üretilemedi: {adlar} (sunucu günlüğünde)")
    # Ş-c: aynı vadenin bilgisi zaten varsa (ilk koşu "üretilemedi" dedi, bu koşu teslim etti) AYNI kayıt güncellenir
    if bilgi or _bilgi_var(conn, z["sahip"], z["id"], v):
        baslik = conn.execute("SELECT name FROM saved_reports WHERE id = ?", (z["rapor_id"],)).fetchone() \
            if z["rapor_id"] else None
        from app.services import hazir_raporlar as H
        ad = baslik[0] if baslik else (H.RAPOR[z["hazir_id"]].soru if z["hazir_id"] in H.RAPOR else "Rapor")
        icerik_b = {"tur": "bilgi", "soru": ad, "cevap": " · ".join(bilgi) or BILGI_GIDERILDI, "sayilar": [],
                    "sutunlar": [], "satirlar": [], "satir_sayisi": 0, "dayanak": None, "veri_yok": False,
                    "kurulan": kurulan, "bilgi": bilgi_sayac}
        try:
            if _kutuya_yaz(conn, z["sahip"], z, kaynak, vade, dict(kapsam, vade=None), ad, icerik_b, None,
                           yoksa=(_BILGI_SQL, (z["sahip"], z["id"], v))) is None:
                _bilgi_guncelle(conn, z["sahip"], z["id"], v, icerik_b)
        except Exception:
            _log.exception("Zamanlama %s: kurana bilgi yazılamadı", z["id"])
    with _veri_disi(conn):
        conn.execute("UPDATE rapor_zamanlama SET son_sonuc = ? WHERE id = ?",
                     (json.dumps(sonuc_sayac, ensure_ascii=False), z["id"]))
        budama(conn)
        conn.commit()
    return sonuc_sayac


def paylasim_teslim(conn, rapor_id: int, uids: List[int], paylasan_uid: int, istek_no: Optional[str] = None) -> Dict:
    """Tur 49-P (karar: "paylaş dedim gitmedi kimseye"): paylaşıma YENİ eklenen her alıcının "Gelen raporlar" kutusuna
    o anki özet düşer — rapor yine canlıdır (kütüphanede), bu kayıt "X sizinle paylaştı" bildirimidir. Kurallar
    zamanlamayla AYNI: her alıcı KENDİ yetkisiyle (BosYetki → gitmez, sayılır), alıcı başına kendi kısa işlemi, bir
    alıcının hatası diğerlerini düşürmez ve adıyla döner. Dosya eklenmez (raporu Denk'te açar). Çağıranın açık işlemi
    olmamalıdır.
    Mesaj 39 karar 8: sonuç KİŞİ BAŞINA da döner (`kisiler`: id, ad, durum gitti|bos_yetki|hata, gelen_id, zaman, kod) —
    arayüz "gönderildi"yi yalnız her alıcının gelen kutusu kaydı (gelen_id) dönünce yazar; hata satırı sunucu kodunu ve
    istek no'sunu (günlükteki satırla aynı) taşır, "Yeniden dene" yalnız gitmeyenlere gider."""
    from app import yetki_profili as YP
    sonuc: Dict[str, Any] = {"alici": len(uids), "gonderilen": 0, "bos_yetki": 0, "veri_yok": 0, "hata": 0,
                             "kisiler": [], "istek_no": istek_no}
    if not uids:
        return sonuc
    paylasan = gorunen_ad(conn, paylasan_uid)
    kaynak = {"rapor_id": rapor_id}
    simdi = datetime.now()
    kapsam = {"paylasim": True, "donem": paylasim_kapsam_donemi(0), "vade": None}
    basarisiz: List[str] = []
    for uid in uids:
        kisi: Dict[str, Any] = {"id": uid, "ad": gorunen_ad(conn, uid) or f"#{uid}", "durum": "hata", "gelen_id": None,
                                "zaman": None, "kod": None}
        sonuc["kisiler"].append(kisi)
        try:
            e = YP.kullanici_etkin(conn, uid)
            user = kullanici_sozlugu(conn, uid, e, zamanlama={"eylemler": []})   # alıcı bakmadı: kayıt alıcıya düşmez
            try:
                s = hesapla(kaynak, e, user, None, None, [], yil_ez=False)
            except BosYetki:
                sonuc["bos_yetki"] += 1
                kisi["durum"] = "bos_yetki"
                continue
            icerik = ozet(s)
            if icerik["veri_yok"]:
                sonuc["veri_yok"] += 1
            icerik["paylasan"] = paylasan
            icerik["yetki_izi"] = yetki_izi(e)
            gid = _kutuya_yaz(conn, uid, None, kaynak, simdi, {**kapsam, "donem": paylasim_kapsam_donemi(s.get("dusen") or 0),
                                                               "yol": teslim_yolu(conn, rapor_id, uid)},
                              s["baslik"], icerik, None,
                              yoksa=(f"{_YAKINDA_SQL} AND kullanici_id = ?", (rapor_id, _yakinda_siniri(), uid)))
            if gid is None:                 # Tur 62-A B8: eşzamanlı istek/süreç bu arada teslim etti → Ş4 sınırı (atlanır)
                sonuc["kisiler"].remove(kisi)
                sonuc["alici"] -= 1
                sonuc["yakinda_atlanan"] = sonuc.get("yakinda_atlanan", 0) + 1
                continue
            sonuc["gonderilen"] += 1
            kisi.update(durum="gitti", gelen_id=gid, zaman=datetime.now().strftime(ZAMAN_BICIMI))
        except Exception:
            conn.rollback()
            _log.exception("Paylaşılan rapor kutuya yazılamadı: rapor %s alıcı %s istek %s", rapor_id, uid, istek_no)
            sonuc["hata"] += 1
            kisi["kod"] = GELEN_YAZILAMADI
            basarisiz.append(kisi["ad"])
    if basarisiz:
        sonuc["basarisiz"] = basarisiz[:ALICI_ADI_EN_COK]
    try:
        with _veri_disi(conn):
            budama(conn)
            conn.commit()
    except Exception:
        conn.rollback()
        _log.exception("Paylaşım sonrası kutu budaması yapılamadı")
    return sonuc


def vadesi_gelenler(simdi: Optional[datetime] = None) -> List[Dict]:
    """Zamanlayıcı tıkı: vadesi gelmiş her etkin zamanlamanın EN SON vadesi bir kez çalışır (kaçırılanlar tek koşu).
    Vade önce koşullu UPDATE ile alınır — iki tık/iki süreç aynı vadeyi iki kez çalıştıramaz."""
    from app.database import get_db
    simdi = simdi or datetime.now()
    sonuclar = []
    conn = get_db()
    try:
        for z in conn.execute("SELECT * FROM rapor_zamanlama WHERE aktif = 1 ORDER BY id").fetchall():
            vade = son_vade(z["siklik"], z["gun"], z["saat"], simdi)
            v = vade.strftime(ZAMAN_BICIMI)
            if v < z["olusma"]:
                continue                                  # kurulmadan önceki vade çalışmaz (kurulduğu DAKİKA çalışır —
                                                          # Tur 49-P: "saati şimdiye kurdum, gelmedi" bir gün beklemesin)
            with _veri_disi(conn):
                alindi = conn.execute("UPDATE rapor_zamanlama SET son_calisma = ? WHERE id = ? AND aktif = 1 AND "
                                      "(son_calisma IS NULL OR son_calisma < ?)", (v, z["id"], v)).rowcount
                conn.commit()
            if not alindi:
                continue
            try:
                sonuclar.append({"zamanlama_id": z["id"], **calistir_zamanlama(conn, z, vade)})
            except Exception:
                conn.rollback()
                _log.exception("Zamanlama %s çalıştırılamadı", z["id"])
    finally:
        conn.close()
    return sonuclar


# ─── Sunucu içi zamanlayıcı ────────────────────────────────────────────────────────────────────────────────────────

TIK_SANIYE = 60
_dur = threading.Event()
_is_parcacigi: Optional[threading.Thread] = None


def _tik() -> None:
    try:
        vadesi_gelenler()
    except Exception:
        _log.exception("Zamanlayıcı tıkı başarısız")
    try:                                          # Tur 80: pano_ozet.json günde en az bir kez yenilenir
        from app.services import pano_ozet
        pano_ozet.gunluk_tetikle()
    except Exception:
        _log.exception("pano_ozet günlük tetiği başarısız")


def _dongu():
    while not _dur.is_set():                      # ilk tık hemen: kaçırılan vade açılışta yakalanır
        _tik()
        _dur.wait(TIK_SANIYE)


def baslat() -> None:
    """Uygulama açılışında (main.lifespan). DENK_ZAMANLAYICI=0 → başlamaz (testler)."""
    global _is_parcacigi
    if os.environ.get("DENK_ZAMANLAYICI", "1") == "0":
        return
    if _is_parcacigi is not None and _is_parcacigi.is_alive():
        return
    _dur.clear()
    _is_parcacigi = threading.Thread(target=_dongu, name="denk-rapor-zamanlayici", daemon=True)
    _is_parcacigi.start()


def durdur() -> None:
    _dur.set()

