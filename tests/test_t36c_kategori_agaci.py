"""Tur 36-C — kategori AĞACI süzgeci (`?f=kategori_agaci:<id>`) + tedarikçi çekmecesi 24 ay eğilim.

Sorun (35-D): liste süzgeci `f=kategori:<id>` yalnız ürünün KENDİ kategorisiyle (yaprak) eşleşir; üst kategori/ürün
grubu (cüzdan payı, firma Kategoriler, kişi Portföy satırları) bağlantısı alt kategorileri düşürüp EKSİK liste verir.
`kategori_agaci`: seçilen kategori + TÜM alt kategorileri. Toplam doğruluğu: üst = alt kategorilerin birleşimi.
Fixture uydurma; gerçek ad yok.
"""
import sqlite3

import pytest

A, B = 1, 2


def _seed(db_path):
    """Ağaç: 10 Kök › 11 Alt-1 › 13 Torun; 10 Kök › 12 Alt-2; 20 Başka kök. Ürün 1→11, 2→12, 3→13, 4→10 (doğrudan
    kök), 5→20, 6 kategorisiz. Firma A siparişleri 1..6, firma B sipariş 7 (ürün 1)."""
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Firma A'), ({B}, 'B02', 'Firma B');
        INSERT INTO suppliers(id, name) VALUES (1, 'Ted Bir'), (2, 'Ted Iki');
        INSERT INTO product_categories(id, name, parent_id) VALUES
            (10, 'Kok Grup', NULL), (11, 'Alt Bir', 10), (12, 'Alt Iki', 10), (13, 'Torun', 11), (20, 'Baska Kok', NULL);
        INSERT INTO products(id, code, name, category_id) VALUES
            (1, 'U1', 'Urun 1', 11), (2, 'U2', 'Urun 2', 12), (3, 'U3', 'Urun 3', 13), (4, 'U4', 'Urun 4', 10),
            (5, 'U5', 'Urun 5', 20), (6, 'U6', 'Urun 6', NULL);
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) VALUES
            (1, 'S-1', {A}, 1, '2026-01-10', 'TRY', 1.0), (2, 'S-2', {A}, 1, '2026-02-10', 'TRY', 1.0),
            (3, 'S-3', {A}, 2, '2026-03-10', 'TRY', 1.0), (4, 'S-4', {A}, 2, '2026-04-10', 'TRY', 1.0),
            (5, 'S-5', {A}, 1, '2026-05-10', 'TRY', 1.0), (6, 'S-6', {A}, 2, '2026-06-10', 'TRY', 1.0),
            (7, 'S-7', {B}, 1, '2026-01-15', 'TRY', 1.0);
        INSERT INTO order_items(id, order_id, product_id, amount_excl_tax, delivery_status) VALUES
            (1, 1, 1, 100, 'OK'), (2, 2, 2, 200, 'OK'), (3, 3, 3, 300, 'OK'), (4, 4, 4, 400, 'OK'),
            (5, 5, 5, 500, 'OK'), (6, 6, 6, 600, 'OK'), (7, 7, 1, 700, 'OK'), (8, 2, 5, 50, 'OK');
    """)
    c.commit()
    c.close()


@pytest.fixture
def ac(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _siparisler(client, **params):
    r = client.get("/api/orders/", params={**params, "page_size": 1000})
    assert r.status_code == 200, r.text
    return r.json()


def _ids(client, **params):
    return sorted(o["id"] for o in _siparisler(client, **params)["data"])


def test_agac_alt_kategorileri_kapsar(ac):
    # yaprak eşitliği (eski): kök seçilince yalnız köke DOĞRUDAN bağlı ürün (4) → eksik liste
    assert _ids(ac, f="kategori:10") == [4]
    # ağaç: kök + Alt Bir + Alt İki + Torun → ürün 1, 2, 3, 4 → sipariş 1, 2, 3, 4, 7
    assert _ids(ac, f="kategori_agaci:10") == [1, 2, 3, 4, 7]
    # ara düğüm: kendisi + torunu
    assert _ids(ac, f="kategori_agaci:11") == [1, 3, 7]
    # yaprak: yaprak eşitliğiyle aynı
    assert _ids(ac, f="kategori_agaci:12") == _ids(ac, f="kategori:12") == [2]


def test_ust_kategori_alt_kategorilerin_birlesimi(ac):
    ust = set(_ids(ac, f="kategori_agaci:10"))
    alt = set()
    for k in (10, 11, 12, 13):          # kök kendisi (doğrudan bağlı ürün) + tüm alt düğümler, yaprak eşitliğiyle
        alt |= set(_ids(ac, f=f"kategori:{k}"))
    assert ust == alt
    # toplam (gerçek sayı) liste satırlarıyla aynı — sessiz kesme yok
    assert _siparisler(ac, f="kategori_agaci:10")["total"] == len(ust)


def test_agac_firma_ve_tedarikci_suzgeciyle_ve(ac):
    assert _ids(ac, f="kategori_agaci:10", company_id=A) == [1, 2, 3, 4]
    assert _ids(ac, f="kategori_agaci:10", supplier_id=1) == [1, 2, 7]
    assert _ids(ac, f="kategori_agaci:10", supplier_id=1, company_id=A) == [1, 2]


def test_agac_coklu_deger_ve_dongu_guvenli(ac, db_path):
    assert _ids(ac, f="kategori_agaci:12|20") == [2, 5]
    # bozuk veri: döngülü ebeveyn zinciri sonsuz döngüye girmez (UNION tekrarı keser)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE product_categories SET parent_id = 13 WHERE id = 10")
    c.commit()
    c.close()
    assert _ids(ac, f="kategori_agaci:11") == [1, 2, 3, 4, 7]


def test_agac_degeri_kimlik_olmali(ac):
    r = ac.get("/api/orders/", params={"f": "kategori_agaci:abc"})
    assert r.status_code == 400
    r = ac.get("/api/orders/", params={"f": "kategori_agaci:1) OR 1=1--"})
    assert r.status_code == 400


def test_agac_alani_suzgec_menusunde_listelenmez(ac):
    # bağlantı süzgecidir; sütun süzgeci menüsünde ikinci "Kategori" satırı açılmaz
    r = ac.get("/api/filters/fields")
    assert r.status_code == 200, r.text
    alanlar = [f["field"] for f in r.json().get("fields", r.json() if isinstance(r.json(), list) else [])]
    assert "kategori" in alanlar
    assert "kategori_agaci" not in alanlar


def test_agac_firma_yetkisini_genisletmez(ac):
    """izleyici yalnız firma B'yi görür: ağaç süzgeci A'nın siparişini göstermez."""
    from fastapi.testclient import TestClient
    from app.main import app
    from tests.test_firma_yetki_detektor import _giris, _izleyici_ac
    _izleyici_ac(ac, "izci36c", [B])
    iz = TestClient(app)
    _giris(iz, "izci36c", "Gecici-1234", "Izleyici-36c-2026")
    r = iz.get("/api/orders/", params={"f": "kategori_agaci:10", "page_size": 1000})
    assert r.status_code == 200, r.text
    assert sorted(o["id"] for o in r.json()["data"]) == [7]


def test_tedarikci_aylik_egilim_24_ay(ac, db_path):
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) VALUES
            (20, 'S-20', 1, 1, '2024-07-10', 'TRY', 1.0), (21, 'S-21', 1, 1, '2024-03-10', 'TRY', 1.0);
        INSERT INTO order_items(id, order_id, product_id, amount_excl_tax) VALUES (20, 20, 1, 10), (21, 21, 1, 10);
    """)
    c.commit()
    c.close()
    d = ac.get("/api/suppliers/1").json()
    aylar = [m["month"] for m in d["monthly_trend"]]
    assert "2024-07" in aylar          # veri tarihi 2026-05 → 22 ay önce: 24 aylık pencerede
    assert "2024-03" not in aylar      # 26 ay önce: pencere dışı
    assert "24 ay" in d["basis"]["monthly_trend_window"]


def test_agac_cipi_okunur_etiket_ve_sayi(ac):
    """Liste sayfasının süzgeç çipi: alan adı + kategori adı sunucudan (ham kimlik yazılmaz); sayı listeyle aynı."""
    r = ac.get("/api/filters/count", params={"f": "kategori_agaci:10"})
    assert r.status_code == 200, r.text
    d = r.json()
    f = next(x for x in d["filters"] if x["field"] == "kategori_agaci")
    assert f["label"] == "Kategori (alt kategorileriyle)"
    assert "Kok Grup" in str(f)
