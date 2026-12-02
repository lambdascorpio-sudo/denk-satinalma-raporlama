"""K8 — öğrenilen başlıklar (yerel, kural tabanlı; model YOK). Tur 14D.

Uygula'da (gerçek yükleme, kuru çalıştırma DEĞİL) kullanıcının onayladığı her başlık→alan eşlemesi OLUMLU, geri
çevirdiği öneri OLUMSUZ yazılır. Sonraki dosyada: olumlu → başlık TAM kanıtı ("öğrenildi"), olumsuz → o sütun o alana
ÖNERİLMEZ. Görünmez öğrenme yok: yükleme yanıtı kaç kayıt yazıldığını söyler, liste/silme uçları Ayarlar içindir.
Anlamsız başlık ("Kolon7", "Unnamed: 3", boş) öğrenilmez — başka dosyada başka anlama gelir."""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

from app.services.importer import DATA_TYPES, VERI_TURU_TAKMA, _norm_words, guncel_alan, veri_turu as _guncel_tur
from app.services.tanima.dosya import anlamsiz_baslik

from app.database import OGRENILEN_BASLIKLAR_SQL as TABLO_SQL     # şema tek yerde (database._migrate)

Ogrenilen = Dict[str, Dict[str, int]]      # başlık anahtarı → {alan: 1 | 0}


def anahtar(baslik: Any) -> Optional[str]:
    return None if anlamsiz_baslik(baslik) else _norm_words(baslik)


def yukle(conn, veri_turu: Optional[str] = None) -> Dict[str, Ogrenilen]:
    """{veri_türü: {başlık anahtarı: {alan: olumlu}}} — tanıma motoru girdisi."""
    sql = "SELECT baslik_anahtari, alan, veri_turu, olumlu FROM ogrenilen_basliklar"
    prm: Tuple = ()
    if veri_turu:                           # T16B: eski orders_sa / orders_sd kaydı da güncel adla okunur
        veri_turu = _guncel_tur(veri_turu)
        eski = [k for k, v in VERI_TURU_TAKMA.items() if v == veri_turu]
        sql, prm = sql + f" WHERE veri_turu IN ({','.join('?' * (1 + len(eski)))})", (veri_turu, *eski)
    out: Dict[str, Ogrenilen] = {}
    # eski adla kalmış kayıt (göçte aynı başlık zaten güncel adla varsa) önce, güncel ad sonra: güncel kazanır
    # T31C: eski alan adı (satinalmaci) güncel adla okunur; aynı başlıkta güncel adlı kayıt varsa o kazanır
    for r in sorted(conn.execute(sql, prm), key=lambda x: (x[2] == _guncel_tur(x[2]), guncel_alan(x[2], x[1]) == x[1])):
        out.setdefault(_guncel_tur(r[2]), {}).setdefault(r[0], {})[guncel_alan(r[2], r[1])] = int(r[3])
    return out


def _yaz(conn, baslik: Any, alan: str, veri_turu: str, olumlu: int, kim: Optional[str]) -> bool:
    k = anahtar(baslik)
    if k is None:
        return False
    conn.execute(
        "INSERT INTO ogrenilen_basliklar(baslik_anahtari, baslik, alan, veri_turu, olumlu, kim, ne_zaman) "
        "VALUES(?,?,?,?,?,?,datetime('now')) ON CONFLICT(baslik_anahtari, alan, veri_turu) DO UPDATE SET "
        "baslik=excluded.baslik, olumlu=excluded.olumlu, kim=excluded.kim, ne_zaman=excluded.ne_zaman",
        (k, str(baslik).strip()[:200], alan, veri_turu, olumlu, kim))
    return True


def kaydet(conn, *, basliklar: List[Any], veri_turu: str, mapping: Dict[str, Any],
           reddedilen: Optional[Dict[str, Any]] = None, kim: Optional[str] = None) -> Dict[str, int]:
    """Uygula sonrası: mapping (alan → sütun) olumlu; reddedilen (alan → sütun: önerilmişti, kullanıcı başka sütun ya da
    boş seçti) olumsuz. Bilinmeyen alan / geçersiz sütun / anlamsız başlık atlanır. Dönen: {olumlu, olumsuz}."""
    veri_turu = _guncel_tur(veri_turu)
    alanlar = DATA_TYPES.get(veri_turu, {}).get("fields", {})
    say = {"olumlu": 0, "olumsuz": 0}

    def sutun(v) -> Optional[int]:
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v < len(basliklar):
            return None
        return v

    for alan, v in (mapping or {}).items():
        c = sutun(v)
        if alan in alanlar and c is not None and _yaz(conn, basliklar[c], alan, veri_turu, 1, kim):
            say["olumlu"] += 1
    for alan, v in (reddedilen or {}).items():
        c = sutun(v)
        if alan not in alanlar or c is None or (mapping or {}).get(alan) == c:
            continue
        if _yaz(conn, basliklar[c], alan, veri_turu, 0, kim):
            say["olumsuz"] += 1
    return say


def listele(conn) -> List[Dict[str, Any]]:
    return [dict(r) for r in conn.execute(
        "SELECT id, baslik_anahtari, baslik, alan, veri_turu, olumlu, kim, ne_zaman FROM ogrenilen_basliklar "
        "ORDER BY veri_turu, baslik_anahtari, alan")]


def sil(conn, kimlik: int) -> bool:
    return conn.execute("DELETE FROM ogrenilen_basliklar WHERE id=?", (kimlik,)).rowcount > 0


def basliga_gore(ogrenilen: Optional[Ogrenilen], basliklar: Iterable[Any]) -> Dict[int, Dict[str, int]]:
    """Sütun → {alan: olumlu} (bu dosyanın başlıkları için)."""
    if not ogrenilen:
        return {}
    out = {}
    for c, h in enumerate(basliklar):
        k = anahtar(h)
        if k and k in ogrenilen:
            out[c] = ogrenilen[k]
    return out
