"""Tur 37-B — sunucu doğruluk küçükleri (fixture uydurma; gerçek ad yok).

1. Ürün listesi kalem düzeyi süzgeç: `f=kategori…` yalnız EŞLEŞEN kalemlerin ürünleri (siparişteki başka ürün yok);
   tutar/adet de yalnız onlardan. Sipariş düzeyi süzgeç davranışı değişmez.
2. `/api/filters/values?field=kategori_agaci` → 400 (gizli bağlantı süzgeci); menü alanları aynen.
3. Arama ısıtması firma kısıtlı kullanıcının kapsamını da kurar; kapsamlar karışmaz (başka firmanın sonucu/sayısı yok).
4. Karne "tutarsız tarih" sayacı tablo ile AYNI kümeyi sayar; tablo dışı kalan dürüst etiketle ayrı.
"""
import sqlite3
import threading

import pytest

A, B = 1, 2


def _seed(db_path):
    """Kategori ağacı 10 › 11, 12; 20 ayrı. Ürün 1→11, 2→12, 5→20. Sipariş 2'de ürün 2 (kat 12) + ürün 5 (kat 20):
    kalem süzgecinin sipariş düzeyine çevrildiği hatayı görünür kılan karma sipariş. Sipariş 3 (evrak PO2) yalnız A.
    Tedarikçi 3 ('Gizli Tedarikci') yalnız firma A'da: B'ye kısıtlı izleyici onu hiç görmemeli."""
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Firma A'), ({B}, 'B02', 'Firma B');
        INSERT INTO suppliers(id, name) VALUES (1, 'Ted Bir'), (2, 'Ted Iki'), (3, 'Gizli Tedarikci');
        INSERT INTO product_categories(id, name, parent_id) VALUES
            (10, 'Kok Grup', NULL), (11, 'Alt Bir', 10), (12, 'Alt Iki', 10), (20, 'Baska Kok', NULL);
        INSERT INTO products(id, code, name, category_id) VALUES
            (1, 'U1', 'Urun Bir', 11), (2, 'U2', 'Urun Iki', 12), (5, 'U5', 'Urun Bes', 20);
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate,
                                    order_type) VALUES
            (1, 'S-1', {A}, 1, '2026-01-10', 'TRY', 1.0, 'PO1'), (2, 'S-2', {A}, 1, '2026-02-10', 'TRY', 1.0, 'PO1'),
            (3, 'S-3', {A}, 3, '2026-03-10', 'TRY', 1.0, 'PO2'), (7, 'S-7', {B}, 1, '2026-01-15', 'TRY', 1.0, 'PO1');
        INSERT INTO order_items(id, order_id, product_id, amount_excl_tax, quantity, delivery_status) VALUES
            (1, 1, 1, 100, 1, 'OK'), (2, 2, 2, 200, 2, 'OK'), (3, 2, 5, 50, 5, 'OK'), (4, 3, 5, 300, 3, 'OK'),
            (7, 7, 1, 700, 7, 'OK');
    """)
    c.commit()
    c.close()


@pytest.fixture
def ac(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _urunler(client, **params):
    r = client.get("/api/products/", params={**params, "page_size": 1000})
    assert r.status_code == 200, r.text
    return r.json()


def _pids(client, **params):
    return sorted(s["product_id"] for s in _urunler(client, **params)["data"])


# ── 1. Ürün listesi kalem süzgeci ─────────────────────────────────────────────────────────────────────────────────

def test_urun_listesi_kalem_suzgeci_yalniz_eslesen_kalemler(ac):
    # Kök 10 ağacı: ürün 1 (11) + ürün 2 (12). Ürün 5 (20) sipariş 2'de birlikte alındı diye listeye GİRMEZ.
    assert _pids(ac, f="kategori_agaci:10") == [1, 2]
    assert _pids(ac, f="kategori:12") == [2]
    d = _urunler(ac, f="kategori_agaci:10")
    # tutar/adet yalnız eşleşen kalemlerden; sayılar dayanakla tutarlı
    assert d["basis"]["sayilar"]["items"] == 3                    # kalem 1, 2, 7 (kalem 3 kat 20 → dışarıda)
    assert d["basis"]["spend_total_try"] == pytest.approx(1000)   # 100 + 200 + 700 (50 dahil değil)
    assert sum(s["share_pct"] for s in d["data"]) == pytest.approx(100)


def test_urun_listesi_kalem_suzgeci_tedarikci_ve_bos_kova(ac):
    # tedarikçi süzgeci (supplier_id) + kalem süzgeci: Ted Bir'in siparişlerinde yalnız kat 20 kalemi = ürün 5
    assert _pids(ac, f="kategori:20", supplier_id=1) == [5]
    # Kalem süzgeci olmadan ürün 5 hem sipariş 2 hem sipariş 3'ten gelir
    tum = {s["product_id"]: s for s in _urunler(ac)["data"]}
    k20 = {s["product_id"]: s for s in _urunler(ac, f="kategori:20")["data"]}
    assert tum[5]["total_spend"] == k20[5]["total_spend"] == pytest.approx(350)


def test_urun_listesi_siparis_duzeyi_suzgec_degismez(ac):
    """Sipariş düzeyi süzgeç (evrak tipi) siparişin TÜM kalemlerini kapsar — kilit (davranış aynı kalır)."""
    assert _pids(ac, f="evrak_tipi:PO1") == [1, 2, 5]             # sipariş 2'nin iki ürünü de
    d = _urunler(ac, f="evrak_tipi:PO1")
    assert d["basis"]["sayilar"]["items"] == 4                    # kalem 1, 2, 3, 7
    assert _pids(ac, f="evrak_tipi:PO2") == [5]


# ── 2. values: gizli alan ─────────────────────────────────────────────────────────────────────────────────────────

def test_values_gizli_alan_400(ac):
    r = ac.get("/api/filters/values", params={"field": "kategori_agaci"})
    assert r.status_code == 400, r.text
    assert "kategori_agaci" in r.json()["detail"]
    for alan in ("kategori", "evrak_tipi", "tedarikci", "birim"):          # menüdeki alanlar aynen
        assert ac.get("/api/filters/values", params={"field": alan}).status_code == 200, alan


# ── 3. Arama ısıtması: kullanıcı kapsamları ───────────────────────────────────────────────────────────────────────

def _ara_kapsamlari():
    from app.services.analytics import icgoru as I
    surum = I.veri_surumu()
    with I._KILIT:
        return {(k[2], k[3]) for k in I._ONBELLEK if k[0] == "ara_dizin" and k[1] == surum}


def _izleyici(ac, ad, firmalar):
    from fastapi.testclient import TestClient
    from app.main import app
    from tests.test_firma_yetki_detektor import _giris, _izleyici_ac
    _izleyici_ac(ac, ad, firmalar)
    iz = TestClient(app)
    _giris(iz, ad, "Gecici-1234", "Izleyici-37b-2026")
    return iz


def test_isitma_firma_kisitli_kapsami_kurar_ve_sizmaz(ac):
    from app.services import arama
    from app.services.analytics import icgoru as I
    iz = _izleyici(ac, "izci37b", [B])
    I.onbellek_temizle()
    soguk_b = iz.get("/api/ara", params={"q": "Ted"}).json()
    soguk_gizli = iz.get("/api/ara", params={"q": "Gizli"}).json()
    I.onbellek_temizle()
    assert not _ara_kapsamlari()
    th = threading.Thread(target=arama.dizin_isit)       # arka plan ısıtması gibi: boş bağlam (tam kapsam)
    th.start()
    th.join(60)
    kapsamlar = _ara_kapsamlari()
    assert (None, ()) in kapsamlar                        # tam kapsam (mevcut davranış)
    assert (frozenset({B}), ()) in kapsamlar              # firma kısıtlı kullanıcının kapsamı da hazır
    # ısınmış sonuç soğukla birebir; başka firmanın kaydı ya da sayısı yok
    assert iz.get("/api/ara", params={"q": "Ted"}).json() == soguk_b
    sicak_gizli = iz.get("/api/ara", params={"q": "Gizli"}).json()
    assert sicak_gizli == soguk_gizli
    assert "Gizli Tedarikci" not in str(sicak_gizli)
    assert "Gizli Tedarikci" in str(ac.get("/api/ara", params={"q": "Gizli"}).json())   # yönetici görür (kanıt)


def test_isitma_kapsam_tavani(ac, monkeypatch):
    from app.services import arama
    from app.services.analytics import icgoru as I
    monkeypatch.setattr(arama, "ISIT_KAPSAM_EN_COK", 1)
    _izleyici(ac, "izci37b_a", [A])
    _izleyici(ac, "izci37b_b", [B])
    I.onbellek_temizle()
    th = threading.Thread(target=arama.dizin_isit)
    th.start()
    th.join(60)
    kisitli = [k for k in _ara_kapsamlari() if k != (None, ())]
    assert len(kisitli) == 1                              # bellek tavanı: en çok N ek kapsam


# ── 4. Karne tutarsız tarih sayacı ────────────────────────────────────────────────────────────────────────────────

def _karne_seed(db_path):
    """Ted Bir: 3 sipariş (tabloda) — 2 tutarsız kalem. Ted Iki: 1 sipariş (2'den az, tabloda yok) — 1 tutarsız.
    Tedarikçisiz sipariş — 1 tutarsız (karne tedarikçisiz kalemi hiç saymaz). Tutarsız = stok girişi onaydan önce."""
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Firma A');
        INSERT INTO suppliers(id, name) VALUES (1, 'Ted Bir'), (2, 'Ted Iki');
        INSERT INTO products(id, code, name) VALUES (1, 'U1', 'Urun Bir');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) VALUES
            (1, 'S-1', {A}, 1, '2026-01-10', 'TRY', 1.0), (2, 'S-2', {A}, 1, '2026-02-10', 'TRY', 1.0),
            (3, 'S-3', {A}, 1, '2026-03-10', 'TRY', 1.0), (4, 'S-4', {A}, 2, '2026-03-10', 'TRY', 1.0),
            (5, 'S-5', {A}, NULL, '2026-03-10', 'TRY', 1.0);
        INSERT INTO order_items(id, order_id, product_id, amount_excl_tax, delivery_status, stock_entry_date) VALUES
            (1, 1, 1, 10, 'OK', '2026-01-05'), (2, 2, 1, 10, 'OK', '2026-02-01'), (3, 3, 1, 10, 'OK', '2026-03-20'),
            (4, 4, 1, 10, 'OK', '2026-03-01'), (5, 5, 1, 10, 'OK', '2026-03-01');
    """)
    c.commit()
    c.close()


def test_karne_tutarsiz_tarih_tablo_ile_ayni_kume(admin_client, db_path):
    _karne_seed(db_path)
    r = admin_client.get("/api/analytics/supplier-scorecard")
    assert r.status_code == 200, r.text
    import json
    rows = r.json()                                       # liste ucu: gövde = tablo satırları, dayanak X-Basis'te
    b = json.loads(r.headers["X-Basis"])
    tablo = sum(x["delivery_tutarsiz_tarih"] for x in rows)
    assert tablo == 2
    assert b["tutarsiz_tarih"] == tablo                   # sayaç = tablo toplamı (aynı küme)
    disi = b["tutarsiz_tarih_tablo_disi"]
    assert disi["az_siparis_tedarikci"] == 1 and disi["az_siparis_kalem"] == 1
    assert disi["tedarikcisiz_kalem"] == 1
    assert b["tutarsiz_tarih"] + disi["az_siparis_kalem"] + disi["tedarikcisiz_kalem"] == 4   # süzgeçteki tümü
    assert "1 tedarikçi" in disi["etiket"] and "tabloda yok" in disi["etiket"]
