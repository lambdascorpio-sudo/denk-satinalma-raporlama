"""Tek seferlik birim temizliği: yalnız sayısal (düz/bilimsel) VE birim fiyata eşit `unit` NULL olur; gerçek birim
ve farklı değer korunur; kuru çalışma yazmaz; yazmadan önce HER ZAMAN yedek alınır. Uydurma fixture."""
import sqlite3

import pytest

from app import database
from scripts import tek_seferlik_birim_temizle as T


def _kur(db_path):
    database.init_db()
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'A','A')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, source) VALUES(1,'P1',1,'SA')")
    rows = [(1, "12.5", 12.5), (2, "12,5", 12.5), (3, "AD", 12.5), (4, "7", 8.0), (5, None, 3.0), (6, "3", None),
            (7, "1e3", 1000.0), (8, "1e-09", 1e-09), (9, "1.500", 1500.0), (10, "KG1", 1.0)]
    c.executemany("INSERT INTO order_items(id, order_id, unit, unit_price) VALUES(?,1,?,?)", rows)
    c.commit()
    return c


def _birimler(c):
    return dict(c.execute("SELECT id, unit FROM order_items ORDER BY id").fetchall())


def test_kuru_calisma_yazmaz(db_path):
    c = _kur(db_path)
    once = _birimler(c)
    assert T.main(["--db", db_path]) == 0
    assert _birimler(c) == once


def test_yalniz_sayisal_ve_esit_temizlenir(db_path):
    c = _kur(db_path)
    assert T.main(["--db", db_path, "--uygula", "--yedeksiz"]) == 0
    b = _birimler(c)
    assert b[1] is None and b[2] is None           # sayısal, fiyata eşit
    assert b[7] is None and b[8] is None           # bilimsel gösterimli fiyat kopyası
    assert b[3] == "AD" and b[10] == "KG1"         # gerçek birim / sözcük korunur
    assert b[4] == "7"                             # fiyata eşit değil → dokunulmaz
    assert b[6] == "3"                             # fiyat yok → dokunulmaz
    assert b[9] == "1.500"                         # 1,5 ≠ 1500 → belirsiz, dokunulmaz
    assert c.execute("SELECT unit_price FROM order_items WHERE id=1").fetchone()[0] == 12.5


def test_yazmadan_once_yedek_alinir(db_path, monkeypatch):
    c = _kur(db_path)
    from app.services import backup
    cagri = []
    monkeypatch.setattr(backup, "create_backup", lambda neden: cagri.append((neden, database.DB_PATH)) or {"name": "y"})
    assert T.main(["--db", db_path, "--uygula"]) == 0
    assert cagri == [("tur4-birim-temizligi-oncesi", db_path)]   # yedek, yazılan veritabanından
    assert _birimler(c)[1] is None


def test_yedek_alinamazsa_yazilmaz(db_path, monkeypatch):
    c = _kur(db_path)
    once = _birimler(c)
    from app.services import backup

    def patla(neden):
        raise backup.BackupError("disk dolu")
    monkeypatch.setattr(backup, "create_backup", patla)
    with pytest.raises(backup.BackupError):
        T.main(["--db", db_path, "--uygula"])
    assert _birimler(c) == once


def test_yedeksiz_yalniz_kopya_ile():
    assert T.main(["--uygula", "--yedeksiz"]) == 2
