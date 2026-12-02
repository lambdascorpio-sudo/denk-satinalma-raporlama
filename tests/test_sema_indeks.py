"""Tur 4 şema (karar 2026-09-26): içe aktarma kimlik aramaları için indeksler. Yalnız indeks eklenir;
eski veritabanında _migrate idempotent çalışır, veri değişmez."""
import sqlite3

from app import database


def _indeksler(conn):
    return {r[1] for r in conn.execute("SELECT type, name FROM sqlite_master WHERE type='index'")}


def test_yeni_veritabaninda_indeksler_var(db_path):
    database.init_db()
    c = sqlite3.connect(db_path)
    assert {"idx_products_code", "idx_products_name", "idx_suppliers_name"} <= _indeksler(c)
    plan = " ".join(r[3] for r in c.execute("EXPLAIN QUERY PLAN SELECT id FROM products WHERE code = 'X'"))
    assert "idx_products_code" in plan
    plan = " ".join(r[3] for r in c.execute("EXPLAIN QUERY PLAN SELECT id FROM suppliers WHERE name = 'X'"))
    assert "idx_suppliers_name" in plan


def test_migrate_iki_kez_calisir_veri_degismez(db_path):
    database.init_db()
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO products(code, name) VALUES('K1','Urun')")
    c.execute("INSERT INTO suppliers(name) VALUES('Ted')")
    c.commit()
    once = (c.execute("SELECT * FROM products").fetchall(), c.execute("SELECT * FROM suppliers").fetchall())
    c.execute("DROP INDEX idx_products_code")          # eski veritabanı taklidi
    c.commit()
    database._migrate(c)
    database._migrate(c)                               # idempotent
    c.commit()
    assert "idx_products_code" in _indeksler(c)
    assert (c.execute("SELECT * FROM products").fetchall(), c.execute("SELECT * FROM suppliers").fetchall()) == once
