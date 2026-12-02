"""Tur 77 P9: katalogun "seçilemeyen" listesinde tesis kapısı. Yalnız uydurma veri.

`yetki_daraldi` tesis için `tests/test_tesis_yetki_yollar.py:209-226`, kayıtlı görünüm `tests/test_tesis_kayitli_gorunum.py` içinde sabit; burada yinelenmez.
"""
import sqlite3

from app.services import rapor_motoru as M
from tests.test_tesis_hazir_rapor import _kapat
from tests.test_tesis_yetki_detektor import kur  # noqa: F401  (fikstür)


def _gorunmeyen(db_path):
    c = sqlite3.connect(db_path)
    try:
        return M._gorunmeyen(c, frozenset(), {"boyutlar": []})
    finally:
        c.close()


def test_kapi_kapaliyken_gorunmeyen_listesinde_tesis_yok(kur, db_path):  # noqa: F811
    kur("s1")
    _kapat(db_path)
    satirlar = _gorunmeyen(db_path)
    assert satirlar, "liste boşsa sınama anlamsız"
    assert not [x for x in satirlar if x["key"] == "tesis" or x["title"] == "Tesis"]


def test_kapi_acikken_tesis_listelenir(kur, db_path):  # noqa: F811
    kur("s1")
    assert [x for x in _gorunmeyen(db_path) if x["key"] == "tesis"]


def test_kisitli_kullanici_katalogunda_kapsam_disi_tesis_etiketi_yok(kur):  # noqa: F811
    _, izleyici = kur("s1")
    r = izleyici.get("/api/raporlar/katalog")
    assert r.status_code == 200, r.text
    assert "GIZLI-T-A02-TESIS" not in r.text and "GIZLI-T-B01-TESIS" not in r.text
