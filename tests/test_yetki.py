"""Yetki kapıları (izleyici rolü yönetici uçlarına giremez) + eski CSV ucunun kalkanı ve filtresi."""
import csv
import io
import json

import pytest

from tests.test_export import EVIL, _seed
from tests.test_ice_aktarma import ORDERS_HEADERS, ORDERS_MAPPING, _xlsx_bytes


@pytest.fixture
def viewer_client(admin_client):
    r = admin_client.post("/api/auth/users",
                          json={"username": "izleyici", "password": "Gecici-123", "role": "viewer"})
    assert r.status_code == 200
    admin_client.post("/api/auth/logout")
    r = admin_client.post("/api/auth/login", json={"username": "izleyici", "password": "Gecici-123"})
    assert r.status_code == 200
    r = admin_client.post("/api/auth/change-password",
                          json={"old_password": "Gecici-123", "new_password": "Izleyici-2026"})
    assert r.status_code == 200
    assert admin_client.get("/api/auth/me").json()["role"] == "viewer"
    return admin_client


ADMIN_UCLARI = [
    ("get", "/api/settings/"),
    ("get", "/api/import/data-types"),
    ("get", "/api/settings/backups"),
    ("post", "/api/settings/backups"),
    ("post", "/api/settings/backups/procurement-20200101-000000-elle.db/restore"),
    ("put", "/api/settings/org_name"),
    ("post", "/api/settings/templates"),
    ("delete", "/api/settings/templates/1"),
    ("post", "/api/settings/veri/sayim"),
    ("post", "/api/settings/veri/uygula"),
    ("get", "/api/settings/veri/durum"),
    ("get", "/api/auth/users"),
    ("post", "/api/auth/users"),
    ("put", "/api/auth/users/1"),
    ("delete", "/api/auth/users/1"),
]


@pytest.mark.parametrize("method,url", ADMIN_UCLARI)
def test_izleyici_yonetici_ucuna_giremez(viewer_client, method, url):
    kw = {"json": {"value": "x"}} if method in ("put", "post") else {}
    r = getattr(viewer_client, method)(url, **kw)
    assert r.status_code == 403, (url, r.status_code, r.text)


def test_izleyici_ice_aktaramaz(viewer_client, db_path):
    content = _xlsx_bytes(ORDERS_HEADERS, [["P1", "01", "T", "U", "05.01.2026", "10.01.2026", 1, 1]])
    for url, data in [
        ("/api/import/apply", {"data_type": "orders", "mapping_json": json.dumps(ORDERS_MAPPING),
                               "dry_run": "false"}),
        ("/api/import/preview", {}),
    ]:
        r = viewer_client.post(url, files={"file": ("v.xlsx", content)}, data=data)
        assert r.status_code == 403, (url, r.text)
    import sqlite3
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0] == 0
    c.close()


def test_izleyici_okuma_ekranlari_acik(viewer_client):
    """Kapı sıkılaştırması izleyicinin kendi ekranlarını kırmaz."""
    for url in ["/api/orders/", "/api/suppliers/", "/api/analytics/kpis", "/api/orders/export/csv"]:
        assert viewer_client.get(url).status_code == 200, url


def test_yonetici_settings_ve_data_types_acik(admin_client):
    assert admin_client.get("/api/settings/").status_code == 200
    assert "orders" in admin_client.get("/api/import/data-types").json()


# ── Eski CSV ucu ─────────────────────────────────────────────────────────────

def _csv_rows(resp):
    assert resp.status_code == 200, resp.text
    text = resp.content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    return rows[0], rows[1:]


def test_csv_formul_kalkani(admin_client, db_path):
    _seed(db_path)
    header, rows = _csv_rows(admin_client.get("/api/orders/export/csv", params={"year": 2026}))
    col = header.index("Tedarikçi")
    names = {r[col] for r in rows}
    for evil in EVIL:
        assert ("'" + evil.replace('"', "'")) in names, (evil, names)
    for r in rows:
        for cell in r:
            assert not cell.startswith(("=", "+", "@")), cell


@pytest.mark.parametrize("params", [
    {},
    {"year": 2026},
    {"year": 2025},
    {"company_id": 2},
    {"search": "HYPERLINK"},
    {"search": "0000100"},
    {"source": "sa"},
    {"status": "pending_delivery"},
])
def test_csv_filtre_liste_ucuyla_ayni(admin_client, db_path, params):
    _seed(db_path)
    liste = admin_client.get("/api/orders/", params={**params, "page_size": 1000}).json()
    _, rows = _csv_rows(admin_client.get("/api/orders/export/csv", params=params))
    assert len(rows) == liste["total"]
    assert [r[0] for r in rows] == [o["order_no"] for o in liste["data"]]


@pytest.mark.parametrize("url", ["/api/settings/templates", "/api/import/template/orders"])
def test_izleyici_sablonlara_giremez(viewer_client, url):
    assert viewer_client.get(url).status_code == 403


def test_yonetici_sablonlara_girer(admin_client):
    assert admin_client.get("/api/settings/templates").status_code == 200
    assert admin_client.get("/api/import/template/orders").status_code == 200
