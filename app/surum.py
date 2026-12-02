"""Tur 94-A: ürün adı ve sürümün TEK kaynağı (sunucu). Web tarafındaki eşi: web/src/urun.ts.

- SURUM: FastAPI `version`, GET /api/surum ve web/package.json `version` aynı değeri taşır (test_t94a_surum denetler).
- kaynak_sha: dağıtım paketinin kökündeki SURUM.txt (paketleyici yazar); yoksa None — depodan çalışan kopyada bilinmez.
"""
import os
from typing import Optional

URUN_KISA = "Denk"
URUN_ADI = "Denk Satınalma Raporlama"
GELISTIREN = "Sercan Başar"   # geliştirici imzası; web eşi web/src/urun.ts GELISTIRICI.ad
SURUM = "1.0.0"

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SURUM_DOSYASI = os.path.join(KOK, "SURUM.txt")


def kaynak_sha(yol: str = SURUM_DOSYASI) -> Optional[str]:
    """SURUM.txt'nin ilk boş olmayan satırı (commit SHA). Dosya yok/boş/okunamıyor → None (uydurma değer yok)."""
    try:
        with open(yol, encoding="utf-8") as f:
            for satir in f:
                s = satir.strip()
                if s:
                    return s[:64]
    except OSError:
        return None
    return None


def surum_bilgisi() -> dict:
    return {"ad": URUN_ADI, "surum": SURUM, "kaynak_sha": kaynak_sha()}
