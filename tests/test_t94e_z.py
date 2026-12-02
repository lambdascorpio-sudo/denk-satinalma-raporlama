"""Tur 94-E Z-S: örnek veride talep notu her talepte dolu ve içe aktarma hattının talep alanı (`notes`) üzerinden gelir.
Durum / İhtiyaç tarihi / Masraf yeri talep türünde içe aktarma alanı değildir (importer DATA_TYPES['requisitions']);
örnek üretici onları üretmez — bu test o sınırı da sabitler. Tüm adlar UYDURMADIR (kırmızı çizgi 2)."""
import datetime

from app.services import importer
from app.services import ornek_veri as o


def test_ornek_talep_notu_her_talepte_dolu_ve_importer_alani():
    v = o.uret(datetime.date(2026, 12, 1))
    talepler = v["requisitions"]
    assert talepler
    assert all(isinstance(t["notes"], str) and t["notes"].strip() for t in talepler)
    assert len({t["notes"] for t in talepler}) >= 4                                # tek tip not değil
    assert "notes" in importer.DATA_TYPES["requisitions"]["fields"]
    assert "notes" in o.TALEP_ALANLARI                                            # içe aktarma dosyasına yazılır


def test_ornek_talep_uretici_importerda_olmayan_alan_uretmez():
    alanlar = set(importer.DATA_TYPES["requisitions"]["fields"])
    for yok in ("need_date", "ihtiyac_tarihi", "masraf_yeri", "masraf_merkezi", "durum", "status"):
        assert yok not in alanlar
    v = o.uret(datetime.date(2026, 12, 1))
    for yok in ("need_date", "ihtiyac_tarihi", "masraf_yeri", "durum"):
        assert all(yok not in t for t in v["requisitions"])
