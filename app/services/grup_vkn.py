"""Tur 80 (pano yanıtı madde 2): grup şirketi VKN listesi ve `suppliers.is_group_co` yazımı.

Yönetici listeyi Ayarlar'dan girer. Bayrak listeden TÜRETİLİR: tedarikçinin geçerli VKN'si listedeyse 1, değilse 0; liste ya da
tedarikçi VKN'si değişen her yol `isaretle` çağırır. Karşılaştırma `kimlik` anahtarıyla: yer tutucu VKN hiçbir zaman eşleşmez.
Harcama ölçüleri bu bayrakla AYRILMAZ (kullanıcı istemedi); ölçü `analytics/grup_ici.py`.
"""
import re
from collections import Counter
from typing import Any, Dict, Optional, Set

from app.services.kimlik import kimlik_vkn, numara_anahtari, vkn_gecerli_mi

_VKN_BICIMI = re.compile("[0-9]{10,11}")
HATA_BICIM = "VKN 10 ya da 11 haneli rakam olmalı"
HATA_GECERSIZ = "VKN geçersiz: yer tutucu ya da sağlaması tutmayan numara kabul edilmez"
HATA_TEKRAR = "Bu VKN listede zaten var"


def vkn_temizle(v: Any) -> str:
    """Girişi doğrular, kırpılmış VKN döner; geçersizse ValueError (Türkçe mesaj). Sayı kabul edilmez: baştaki sıfır kaybolur."""
    if not isinstance(v, str) or not _VKN_BICIMI.fullmatch(v.strip()):
        raise ValueError(HATA_BICIM)
    s = v.strip()
    if not vkn_gecerli_mi(s):
        raise ValueError(HATA_GECERSIZ)
    return s


def anahtar(v: Any) -> Optional[str]:
    """Karşılaştırma anahtarı; boş ya da yer tutucu VKN için None."""
    return numara_anahtari(kimlik_vkn(v))


def _tablo_var(conn) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'grup_vkn'").fetchone() is not None


def liste_anahtarlari(conn) -> Set[str]:
    if not _tablo_var(conn):
        return set()
    return {k for k in (anahtar(r[0]) for r in conn.execute("SELECT vkn FROM main.grup_vkn")) if k}


def isaretle(conn) -> int:
    """`is_group_co`yu listeyle eşitler (işlem içinde; commit çağıran yapar). Dönen: değişen tedarikçi sayısı. Yetki gölgesi
    `main.` ile atlanır: bayrak kısıtlı kullanıcının yüklemesinde de tüm tedarikçilerde doğru kalmalı."""
    liste = liste_anahtarlari(conn)
    degisen = []
    for sid, vkn, bayrak in conn.execute("SELECT id, vkn, is_group_co FROM main.suppliers").fetchall():
        olmali = anahtar(vkn) in liste
        if bool(bayrak) != olmali:
            degisen.append((1 if olmali else 0, sid))
    if degisen:
        conn.executemany("UPDATE main.suppliers SET is_group_co = ? WHERE id = ?", degisen)
    return len(degisen)


def kayitli_mi(conn, vkn: str) -> bool:
    return anahtar(vkn) in liste_anahtarlari(conn)


def ekle(conn, vkn: str, kullanici: Optional[str]) -> int:
    conn.execute("INSERT INTO main.grup_vkn(vkn, created_by) VALUES(?, ?)", (vkn, kullanici))
    return isaretle(conn)


def sil(conn, vkn: str) -> int:
    conn.execute("DELETE FROM main.grup_vkn WHERE vkn = ?", (vkn,))
    return isaretle(conn)


def liste(conn, sayfa: int, boyut: int) -> Dict[str, Any]:
    """Sayfalı liste + eşleşme sayıları. Tedarikçi sayıları isteğin yetki görünümünden, 0 = gerçekten eşleşen yok."""
    kayitlar = conn.execute("SELECT vkn, created_at, created_by FROM main.grup_vkn ORDER BY vkn").fetchall()
    tedarikciler = conn.execute("SELECT vkn, is_group_co FROM suppliers").fetchall()
    sayac = Counter(a for a in (anahtar(t[0]) for t in tedarikciler) if a)
    bas = (sayfa - 1) * boyut
    return {
        "toplam": len(kayitlar), "sayfa": sayfa, "boyut": boyut,
        "vknler": [{"vkn": r[0], "eslesen_tedarikci": sayac.get(anahtar(r[0]), 0), "created_at": r[1], "created_by": r[2]}
                   for r in kayitlar[bas:bas + boyut]],
        "ozet": {"tedarikci": len(tedarikciler), "vkn_li_tedarikci": sum(sayac.values()),
                 "isaretli_tedarikci": sum(1 for t in tedarikciler if t[1])},
    }
