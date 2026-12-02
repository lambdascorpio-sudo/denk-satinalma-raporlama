"""Çekirdek güvenceler — kırmızıysa merge yok (KADEME: AĞIR)."""
import datetime
import sqlite3

import pytest

from app.services.importer import _date


# ── 1. ERP yer tutucu tarihleri (01.01.1975) veri sayılmaz ─────────────────────

@pytest.mark.parametrize("girdi, beklenen", [
    ("01.01.1975", None),
    (datetime.datetime(1975, 1, 1), None),
    ("1975-01-01", None),
    ("05.01.2026", "2026-01-05"),
    (datetime.datetime(2026, 2, 4), "2026-02-04"),
    ("tarih degil", None),
    ("", None),
    (None, None),
])
def test_importer_tarih(girdi, beklenen):
    assert _date([girdi], 0) == beklenen


def test_acilis_yer_tutucu_tarihleri_temizler(db_path):
    from app.database import init_db
    init_db()
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'01','Test A.Ş.')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, approval_date) "
              "VALUES(1,'P1',1,'2026-01-10')")
    c.execute("INSERT INTO order_items(order_id, stock_entry_date, invoice_date) "
              "VALUES(1,'1975-01-01','2026-01-20')")
    c.commit()
    c.close()

    init_db()  # ikinci açılış: idempotent temizlik

    c = sqlite3.connect(db_path)
    stok, fatura = c.execute("SELECT stock_entry_date, invoice_date FROM order_items").fetchone()
    assert stok is None
    assert fatura == "2026-01-20"


def test_teslim_suresi_negatif_olmaz(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'01','Test A.Ş.')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, approval_date) "
              "VALUES(1,'P1',1,'2026-01-10')")
    c.execute("INSERT INTO order_items(order_id, amount_excl_tax, stock_entry_date) "
              "VALUES(1, 100, '2026-01-20')")
    c.execute("INSERT INTO order_items(order_id, amount_excl_tax, stock_entry_date) "
              "VALUES(1, 100, '1975-01-01')")
    c.commit()
    c.close()
    from app.database import init_db
    init_db()
    k = admin_client.get("/api/analytics/kpis").json()
    assert k["avg_lead_time"] == pytest.approx(10.0)


# ── 2. Varsayılan şifre kapısı ────────────────────────────────────────────────

def test_varsayilan_sifre_veriye_erisemez(client):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert r.status_code == 200 and r.json()["must_change_password"] is True
    assert client.get("/api/auth/me").status_code == 200
    assert client.get("/api/analytics/kpis").status_code == 403
    assert client.get("/api/orders/").status_code == 403


def test_sifre_degistirme_kurallari(client):
    client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    kisa = client.post("/api/auth/change-password",
                       json={"old_password": "admin123", "new_password": "kisa"})
    assert kisa.status_code == 400
    yanlis = client.post("/api/auth/change-password",
                         json={"old_password": "yanlis", "new_password": "Uzun-Sifre-1"})
    assert yanlis.status_code == 401
    ayni = client.post("/api/auth/change-password",
                       json={"old_password": "admin123", "new_password": "admin123"})
    assert ayni.status_code == 400


def test_sifre_degisince_veri_acilir(admin_client):
    assert admin_client.get("/api/analytics/kpis").status_code == 200
    assert admin_client.get("/api/auth/me").json()["must_change_password"] is False


def test_oturumsuz_erisim_yok(client):
    assert client.get("/api/analytics/kpis").status_code == 401


def test_admin_verdigi_sifre_gecicidir(admin_client):
    r = admin_client.post("/api/auth/users",
                          json={"username": "ali", "password": "Gecici-123", "role": "viewer"})
    assert r.status_code == 200
    admin_client.post("/api/auth/logout")
    r = admin_client.post("/api/auth/login", json={"username": "ali", "password": "Gecici-123"})
    assert r.json()["must_change_password"] is True
    assert admin_client.get("/api/analytics/kpis").status_code == 403


# ── 3. Duman testi: her analiz ucu boş veritabanında çökmez ──────────────────

UCLAR = [
    "/api/analytics/kpis", "/api/analytics/monthly-trend", "/api/analytics/pareto",
    "/api/analytics/kraljic", "/api/analytics/sankey", "/api/analytics/lead-time",
    "/api/analytics/risk", "/api/analytics/supplier-segments", "/api/analytics/payments",
    "/api/analytics/supplier-spend", "/api/analytics/companies",
    "/api/analytics/category-spend", "/api/orders/", "/api/suppliers/",
    "/api/settings/", "/api/import/data-types",
]


@pytest.mark.parametrize("uc", UCLAR)
def test_uc_bos_veride_calisir(admin_client, uc):
    assert admin_client.get(uc).status_code == 200


def test_ana_sayfa_app_e_yonlenir(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/app"
