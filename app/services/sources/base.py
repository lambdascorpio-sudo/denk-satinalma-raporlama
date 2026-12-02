"""Ortak kaynak arayüzü."""
import re
from abc import ABC, abstractmethod
from functools import lru_cache
from typing import Any, Dict, Iterator, List, Optional


class KaynakHatasi(ValueError):
    """Kaynak okunamadı / parametre geçersiz. `durum`: HTTP karşılığı (varsayılan 400; biçim hatası 422)."""

    def __init__(self, mesaj: str, durum: int = 400):
        super().__init__(mesaj)
        self.durum = durum


# ─── Sayı metni kırpma — TEK KURAL (pano tür çıkarımı + importer._float) ──────
# Muhasebe dolgusu (boşluk, NBSP \xa0, dar NBSP  ) ve para birimi öneki/soneki (₺, TL, TRY) atılır;
# tür kararı KIRPILMIŞ değer üzerinde verilir. Aksi halde " 1.234 " belirsizlik kontrolünü atlıyordu.
_PARA_ON = re.compile(r"^(?:₺|TL|TRY)", re.IGNORECASE)
_PARA_SON = re.compile(r"(?:₺|TL|TRY)$", re.IGNORECASE)

# Yalnız binlik noktalı, virgülsüz sayı ("1.234", "12.500.000"): binlik mi (1234), ondalık mı (1,234),
# kod mu? ÇİFT ANLAMLIDIR — hiçbir yolda sessizce sayıya çevrilmez.
BELIRSIZ_BINLIK = re.compile(r"^-?\d{1,3}(?:\.\d{3})+$")


def sayi_kirp(s: Any) -> str:
    t = str(s).strip()
    t = _PARA_ON.sub("", t).strip()
    t = _PARA_SON.sub("", t).strip()
    return t


def belirsiz_binlik_mi(v: Any) -> bool:
    return isinstance(v, str) and _belirsiz_binlik_metin(v)


@lru_cache(maxsize=65536)          # T17D hız: saf fonksiyon (önizlemede hücre başına çağrılır)
def _belirsiz_binlik_metin(s: str) -> bool:
    return bool(BELIRSIZ_BINLIK.match(sayi_kirp(s)))


def belirsiz_sayi_uyarilari(rows: List[List[Any]]) -> List[Dict[str, Any]]:
    """Metin hücrelerinde çift anlamlı binlik desen — sütun başına sayı + ilk 3 örnek (önizleme uyarısı)."""
    out: Dict[int, Dict[str, Any]] = {}
    for r in rows:
        for ci, c in enumerate(r):
            if belirsiz_binlik_mi(c):
                u = out.setdefault(ci, {"tur": "binlik", "sutun": ci, "sayi": 0, "ornekler": []})
                u["sayi"] += 1
                if len(u["ornekler"]) < 3:
                    u["ornekler"].append(c)
    for u in out.values():
        u["neden"] = ("'1.234' biçimi binlik mi ondalık mı belirsiz; sayısal alana eşlenirse değer YAZILMAZ ve "
                      "kalite raporunda ambiguous_number olarak sayılır")
    return sorted(out.values(), key=lambda u: u["sutun"])


class Okuma(tuple):
    """`oku()` sonucu: `(basliklar, satirlar)` ikilisi gibi açılır.
    Ek bilgi: `bos` — kaynakta HİÇ satır yok (başlık bile); `uyarilar` — kaynağa özgü okuma uyarıları;
    `ilk_veri_satiri` — ilk veri satırının kaynaktaki (1 tabanlı) satır numarası (hata/kalite raporu için)."""

    def __new__(cls, basliklar: List[str], satirlar: Iterator[List[Any]], bos: bool = False,
                uyarilar: Optional[List[Dict[str, Any]]] = None, ilk_veri_satiri: int = 2,
                ayiklanan: Optional[List[Any]] = None):
        t = super().__new__(cls, (basliklar, satirlar))
        t.bos = bos
        t.uyarilar = list(uyarilar or [])
        t.ilk_veri_satiri = ilk_veri_satiri
        t.ayiklanan = list(ayiklanan or [])      # [(ham satır no, satır)] — K1: tabloya girmeyen toplam/alt bilgi
        return t


def baslik_metni(v: Any) -> str:
    return str(v) if v is not None else ""


class Kaynak(ABC):
    """Salt-okur veri kaynağı. Alt sınıf yalnız `_ham()` yazar (tüm satırlar, başlık dahil);
    başlık satırı / atlanacak satır kesimi burada, tek yerde yapılır.

    Ortak parametreler:
      baslik_satiri (int, 0) — başlığın bulunduğu satır (0 tabanlı)
      atla (int, 0)          — başlıktan sonra atlanacak satır sayısı
      baslik_satir_sayisi (int, 1) — Tur 14D K1: 2 = iki satırlı/birleşik başlık (üst + alt birleştirilir)
      baslik_yok (bool, False) — Tur 16D: dosyada başlık satırı yok (ya da baslik_satiri = -1): 1. satır KAYITTIR,
                               sütun adları 'Sütun 1…N'
      ayikla (list[int], []) — Tur 14D K1: tabloya GİRMEYECEK ham satırlar (0 tabanlı; toplam / alt bilgi). Satır
                               BOŞALTILIR (silinmez): kalite raporundaki satır numaraları kaymaz, boş satır olarak atlanır;
                               asılları `Okuma.ayiklanan`da (kontrol toplamı karşılaştırması için)
    """
    tur: str = ""
    ad: str = ""

    @abstractmethod
    def _ham(self, parametreler: Dict[str, Any]) -> List[List[Any]]:
        """Kaynaktaki tüm satırlar (başlık dahil), hücre değerleri ham."""

    def oku(self, parametreler: Optional[Dict[str, Any]] = None) -> Okuma:
        p = dict(parametreler or {})
        rows = self._ham(p)
        if not rows:
            return Okuma([], iter(()), bos=True)
        header_row = p.get("baslik_satiri", 0) or 0
        skip_rows = p.get("atla", 0) or 0
        n = 2 if p.get("baslik_satir_sayisi") == 2 and header_row + 1 < len(rows) else 1
        if p.get("baslik_yok") or header_row == -1:
            # Tur 16D: başlık satırı YOK — hiçbir satır başlık diye atlanmaz; sütun adları 'Sütun 1…N' (sabit)
            header_row, n = -1, 0
        # importer'ın tarihsel kesimiyle BİREBİR: rows[header_row] başlık, rows[header_row+1+skip:] veri
        if n == 0:
            basliklar = [f"Sütun {i + 1}" for i in range(max(len(r) for r in rows))]
        elif n == 2:
            from app.services.tanima.dosya import basliklari_birlestir      # döngüsel içe aktarmayı önler
            basliklar = basliklari_birlestir(rows[header_row], rows[header_row + 1])
        else:
            basliklar = [baslik_metni(h) for h in rows[header_row]] if header_row < len(rows) else []
        bas = header_row + n + skip_rows if n else skip_rows      # başlıksız: veri 1. satırdan (+ atla)
        veri = rows[bas:]
        ayiklanan = []
        for i in sorted({int(x) for x in (p.get("ayikla") or ()) if isinstance(x, int) and not isinstance(x, bool)}):
            if bas <= i < len(rows):
                ayiklanan.append((i, rows[i]))
                veri[i - bas] = [None] * len(rows[i])
        return Okuma(basliklar, iter(veri), uyarilar=belirsiz_sayi_uyarilari(veri),
                     ilk_veri_satiri=bas + 1, ayiklanan=ayiklanan)

    def bilgi(self) -> Dict[str, Any]:
        return {"tur": self.tur, "ad": self.ad}
