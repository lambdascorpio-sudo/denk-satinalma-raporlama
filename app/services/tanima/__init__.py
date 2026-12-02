"""Kurallı sütun tanıma motoru (Tur 14 — K4 profil, K5 kısıt, K7 atama). Yapay zekâ / model YOK.

Genel API: `tani(headers, rows, data_type) -> {alan: {sutun, kademe, puan, kanit}}`
Tasarım: iç kayıt. Detektör: tests/test_tanima_derlem.py."""
from app.services.tanima.atama import ADAY_YOK, KESIN, ONERI, YOK, hazirla, sutun_ozeti, tani, tani_hepsi

__all__ = ["tani", "tani_hepsi", "hazirla", "sutun_ozeti", "KESIN", "ONERI", "ADAY_YOK", "YOK"]
