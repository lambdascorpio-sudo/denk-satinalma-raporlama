"""Tur 14E — Veri düzeltme merkezi: elle düzeltilecek (değerli uç, üç karar, grup kararı, geri al) · benzer adlar
(öneri kümeleri, etki önizlemesi, birleştir + geri al, "Bunlar farklı") · değişiklik kaydı. Tüm veri UYDURMADIR."""
import json
import sqlite3

import pytest

from app.services import veri_duzeltme as V
from app.services.kimlik import ad_anahtari_gevsek as G


def _x(db_path, sql, prm=()):
    c = sqlite3.connect(db_path)
    c.execute("PRAGMA foreign_keys=ON")
    if prm:
        c.execute(sql, prm)
    else:
        c.executescript(sql)
    from app.database import anahtar_tamamla
    anahtar_tamamla(c)      # T15A: ham SQL fixture'ı saklı anahtarları doldurur (önce/sonra görüntüsü kanca yazımı içermez)
    c.commit()
    c.close()


def _q(db_path, sql, prm=()):
    c = sqlite3.connect(db_path)
    try:
        return c.execute(sql, prm).fetchall()
    finally:
        c.close()


TOHUM = """
INSERT INTO companies(id, code, name) VALUES(1, 'U01', 'Kurgu Firma');
INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES
  (1, 'Kurgu Ambalaj Ltd', '1000000000', 'T-1'),
  (2, 'Kurgü Ambalaj Ltd', NULL, NULL),          -- yalnız ASCII farkı (gevşek anahtar eşit)
  (3, 'Kurgu Ambalj Ltd', NULL, NULL),           -- gerçek yazım farkı (1 harf)
  (4, 'Baska Tedarik', '2000000002', NULL),
  (5, 'Baska Tedarık', '3000000003', NULL),      -- ASCII farkı ama FARKLI dolu VKN → engel
  (6, 'Ornek 1 Ltd', NULL, NULL), (7, 'Ornek 2 Ltd', NULL, NULL),   -- sayı farkı → önerilmez
  (8, 'Tekil Sanayi', NULL, NULL);
INSERT INTO products(id, code, name, unit) VALUES
  (1, 'K-0412', 'Kurgu Vida M8x20 DIN 933', 'ADET'),
  (2, 'K-1188', 'Kurgu Vida M 8x20 DIN933', 'ADET'),
  (3, 'K-0413', 'Kurgu Vida M8x25 DIN 933', 'ADET');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) VALUES
  (1, 'S-1', 1, 1, '2026-01-10', 'TL', NULL), (2, 'S-2', 1, 1, '2026-02-10', 'TL', NULL),
  (3, 'S-3', 1, 2, '2026-03-10', 'TL', NULL), (4, 'S-4', 1, 3, '2026-04-10', 'USD', 30),
  (5, 'S-5', 1, 4, '2026-05-10', 'TL', NULL);
INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax) VALUES
  (1, 1, 1, 1, 100, 100), (2, 2, 1, 1, 100, 100), (3, 3, 2, 1, 50, 50), (4, 4, 2, 1, 10, 10), (5, 5, 3, 1, 70, 70);
INSERT INTO quotes(id, rfq_no, supplier_id, company_id, product_id, price, currency) VALUES
  (1, 'R-1', 2, 1, 2, 5, 'TL'), (2, 'R-1', 2, 1, 2, 6, 'TL'), (3, 'R-2', 1, 1, 1, 4, 'TL');
INSERT INTO kayitli_listeler(id, ad, tur, sahip_kullanici) VALUES(1, 'Kurgu grup', 'tedarikci', 1),
  (2, 'Kurgu urunler', 'urun', 1);
INSERT INTO kayitli_liste_kalemleri(liste_id, kayit_id) VALUES(1, 1), (1, 2), (1, 3), (2, 2);
"""


def _tablolar(db_path):
    return {t: sorted(_q(db_path, f"SELECT * FROM {t}"), key=repr) for t in (
        "suppliers", "products", "purchase_orders", "order_items", "quotes", "kayitli_liste_kalemleri")}


# ─── Benzerlik kuralı (eşik testle ayarlandı) ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("a,b,sirket,beklenen", [
    ("ÇAM LTD", "CAM LTD", True, True),                         # ASCII farkı
    ("Kurgu Ambalaj", "Kurgu Ambalj", True, True),              # 1 harf yazım farkı
    ("Vida M8x20 DIN 933", "Vida M 8x20 DIN933", False, True),  # boşluk yeri farkı, sayılar aynı
    ("Vida M8x20", "Vida M8x25", False, False),                 # ölçü farkı → asla
    ("Ornek 1 Ltd", "Ornek 2 Ltd", True, False),                # numara farkı → asla
    ("Alfa Makina", "Beta Makina", True, False),                # farklı ad (0,64)
    ("Deniz Gıda", "Deniz Yapı", True, False),                   # ortak ilk kelime yetmez
    ("Ted A", "Ted A Ltd Şti", True, True),                      # şirket eki olmadan gövde aynı
    ("Kaya Mermer", "Kaya Mremer", True, True),                  # komşu harf yer değiştirmesi = 1 düzenleme
    ("Mavi Kagit", "Mavi Kagitcilik", True, False),             # ek sözcük parçası: ayrı iş olabilir
    ("Zarf Kurgu Fincan 25*2 Gr", "Kutu Kurgu Fincan 25*2 Gr", False, False),   # farklı kelime (ambalaj türü)
    ("Makine Bakim Onarim Giderleri", "Bina Bakim Onarim Giderleri", False, False),
    ("Kurgu Elekt Insaat Gida", "Kurgu Elektrik Insaat Gida", True, True),        # kısaltma
    ("Remta Makina Ith", "Remta Makina Ith Ihr San Tic Ltd Sti", True, True),    # gövde (ek dizisi)
])
def test_benzerlik_esigi(a, b, sirket, beklenen):
    assert (V.ad_benzerligi(G(a), G(b), sirket) >= V.BENZERLIK_ESIK) is beklenen


def test_kumele_zincirlemez_merkez_kalandir():
    """A~B ve B~C ama A≁C: C, A'nın kümesine zincirle girmez; merkez en öncelikli (en çok siparişli) addır."""
    adlar = {1: "Kurgu Tekstil", 2: "Kurgu Tekstl", 3: "Kurgu Tkstl"}
    assert V.ad_benzerligi(G(adlar[1]), G(adlar[2]), False) >= V.BENZERLIK_ESIK
    assert V.ad_benzerligi(G(adlar[2]), G(adlar[3]), False) >= V.BENZERLIK_ESIK
    assert V.ad_benzerligi(G(adlar[1]), G(adlar[3]), False) < V.BENZERLIK_ESIK
    assert V.kumele(adlar, sirket=False, oncelik={1: 5}) == [[1, 2]]
    assert V.kumele(adlar, sirket=False, oncelik={2: 5}) == [[1, 2, 3]]


def test_kumele_baglantili_bilesen_ve_tekil():
    k = V.kumele({1: "Kurgu Ambalaj Ltd", 2: "Kurgü Ambalaj Ltd", 3: "Kurgu Ambalj Ltd", 4: "Tekil Sanayi",
                  5: "Ornek 1 Ltd", 6: "Ornek 2 Ltd"}, sirket=True)
    assert k == [[1, 2, 3]]


# ─── Benzer adlar uçları ───────────────────────────────────────────────────────────────────────────────────

def test_benzer_kumeler_ve_istatistik(db_path, admin_client):
    _x(db_path, TOHUM)
    r = admin_client.get("/api/veri-duzeltme/benzer", params={"varlik": "tedarikci"}).json()
    kumeler = {k["imza"]: k for k in r["kumeler"]}
    # T17C (H5): 4 ve 5 farklı dolu VKN'li → artık aynı kümeye girmez (eskiden "birleştirilemez" diye kilitli küme)
    assert set(kumeler) == {"tedarikci:1,2,3"}
    a = kumeler["tedarikci:1,2,3"]
    assert a["varsayilan_kalan"] == 1 and a["engel"] is None             # en çok siparişli
    v = {x["id"]: x for x in a["varyantlar"]}
    assert (v[1]["siparis"], v[1]["harcama_try"], v[1]["teklif_grubu"]) == (2, 200.0, 1)
    assert (v[3]["siparis"], v[3]["harcama_try"]) == (1, 300.0)          # USD 10 × 30
    assert v[2]["teklif_grubu"] == 1 and v[1]["benzerlik"] == 100 and v[2]["benzerlik"] == 100
    u = admin_client.get("/api/veri-duzeltme/benzer", params={"varlik": "urun"}).json()["kumeler"]
    assert [k["imza"] for k in u] == ["urun:1,2"]                        # M8x25 ayrı ürün
    o = admin_client.get("/api/veri-duzeltme/ozet").json()
    assert o["benzer"] == {"tedarikci": 1, "urun": 1} and o["benzer_kume"] == 2      # T17C: önceki 2 / 3


def test_onizleme_birlestir_geri_al_tedarikci(db_path, admin_client):
    _x(db_path, TOHUM)
    once = _tablolar(db_path)
    on = admin_client.post("/api/veri-duzeltme/benzer/onizleme",
                           json={"varlik": "tedarikci", "kalan_id": 1, "ids": [2, 3]}).json()
    assert on["engel"] is None
    assert (on["siparis"], on["teklif_grubu"], on["harcama_try"]) == (2, 1, 350.0)
    assert on["listeler"]["liste"] == 1 and on["listeler"]["kalem"] == 2 and on["listeler"]["adlar"][0]["ad"] == "Kurgu grup"
    assert _tablolar(db_path) == once                                    # önizleme veri yazmaz
    r = admin_client.post("/api/veri-duzeltme/benzer/birlestir",
                          json={"varlik": "tedarikci", "kalan_id": 1, "ids": [2, 3]})
    assert r.status_code == 200, r.text
    s = r.json()
    assert _q(db_path, "SELECT id FROM suppliers WHERE id IN (1,2,3)") == [(1,)]
    assert _q(db_path, "SELECT DISTINCT supplier_id FROM purchase_orders WHERE id IN (1,2,3,4)") == [(1,)]
    assert _q(db_path, "SELECT DISTINCT supplier_id FROM quotes") == [(1,)]
    # liste kalemleri kalana taşındı: kalan zaten listedeydi → birleşenlerin kalemi düştü (aynı kayıt iki kez olmaz)
    assert _q(db_path, "SELECT kayit_id FROM kayitli_liste_kalemleri WHERE liste_id=1") == [(1,)]
    k = admin_client.get("/api/veri-duzeltme/kayit").json()["kayitlar"]
    assert k[0]["tur"] == "birlestirme" and k[0]["eski"] is None and k[0]["kullanici"] == "admin"
    # birleşen kümeler öneriden düşer
    assert "tedarikci:1,2,3" not in {x["imza"] for x in admin_client.get(
        "/api/veri-duzeltme/benzer", params={"varlik": "tedarikci"}).json()["kumeler"]}
    g = admin_client.post("/api/veri-duzeltme/geri-al", json={"degisiklik_id": s["degisiklik_id"]})
    assert g.status_code == 200, g.text
    assert _tablolar(db_path) == once                                    # birebir geri
    k = admin_client.get("/api/veri-duzeltme/kayit").json()["kayitlar"]
    assert k[0]["tur"] == "geri_al" and k[1]["geri_alindi"] == 1
    assert admin_client.post("/api/veri-duzeltme/geri-al", json={"degisiklik_id": s["degisiklik_id"]}).status_code == 409


def test_farkli_vkn_birlestirilmez(db_path, admin_client):
    _x(db_path, TOHUM)
    on = admin_client.post("/api/veri-duzeltme/benzer/onizleme",
                           json={"varlik": "tedarikci", "kalan_id": 4, "ids": [5]}).json()
    assert "VKN" in on["engel"]
    r = admin_client.post("/api/veri-duzeltme/benzer/birlestir", json={"varlik": "tedarikci", "kalan_id": 4, "ids": [5]})
    assert r.status_code == 409 and "VKN" in r.json()["detail"]
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers WHERE id IN (4,5)") == [(2,)]


def test_urun_birlestir_liste_ve_geri_al(db_path, admin_client):
    _x(db_path, TOHUM + "INSERT INTO watchlist(entity_type, entity_id) VALUES('product', 2);")
    once = _tablolar(db_path)
    on = admin_client.post("/api/veri-duzeltme/benzer/onizleme",
                           json={"varlik": "urun", "kalan_id": 1, "ids": [2]}).json()
    assert on["engel"] is None and on["siparis"] == 2 and on["alim_toplam"] == 4 and on["alim_kalan"] == 2
    assert "Kod K-1188 bir sonraki yüklemede de bu ürüne bağlanır" in on["sonraki_yukleme"]   # Tur 15B: takma ad
    r = admin_client.post("/api/veri-duzeltme/benzer/birlestir", json={"varlik": "urun", "kalan_id": 1, "ids": [2]})
    assert r.status_code == 200, r.text
    assert _q(db_path, "SELECT DISTINCT product_id FROM order_items WHERE id IN (1,2,3,4)") == [(1,)]
    assert _q(db_path, "SELECT entity_id FROM watchlist") == [(1,)]
    assert _q(db_path, "SELECT kayit_id FROM kayitli_liste_kalemleri WHERE liste_id=2") == [(1,)]   # taşındı
    admin_client.post("/api/veri-duzeltme/geri-al", json={"grup_id": r.json()["grup_id"]})
    assert _tablolar(db_path) == once
    assert _q(db_path, "SELECT entity_id FROM watchlist") == [(2,)]


def test_bunlar_farkli_kalici_ve_geri_acilir(db_path, admin_client):
    _x(db_path, TOHUM)
    r = admin_client.post("/api/veri-duzeltme/benzer/ayri", json={"varlik": "urun", "ids": [1, 2]})
    assert r.status_code == 200
    assert admin_client.get("/api/veri-duzeltme/benzer", params={"varlik": "urun"}).json()["kumeler"] == []
    ayri = admin_client.get("/api/veri-duzeltme/kayit").json()["ayri_tutulan"]
    assert len(ayri) == 1 and ayri[0]["adlar"] == ["Kurgu Vida M8x20 DIN 933", "Kurgu Vida M 8x20 DIN933"]
    assert admin_client.delete(f"/api/veri-duzeltme/benzer/ayri/{ayri[0]['id']}").status_code == 200
    assert len(admin_client.get("/api/veri-duzeltme/benzer", params={"varlik": "urun"}).json()["kumeler"]) == 1


# ─── Elle düzeltilecek ──────────────────────────────────────────────────────────────────────────────────────

ELLE = TOHUM + """
UPDATE purchase_orders SET extra='{"departman": "Satinalma"}' WHERE id IN (1, 2);
UPDATE purchase_orders SET extra='{"departman": "Planlama"}' WHERE id = 3;     -- sonradan başka değer yazıldı
UPDATE purchase_orders SET extra=NULL WHERE id = 4;                              -- değer boşaldı (dosyadaki ile aynı)
UPDATE purchase_orders SET extra='{"departman": "Uretim", "not": "x"}' WHERE id = 5;
INSERT INTO import_runs(id, kaynak_tur, data_type, dry_run, kalite) VALUES(9, 'yeniden_esleme', 'orders', 0, ?);
"""
KALITE = {"temizlenmedi": [
    {"tablo": "purchase_orders", "duzey": "sipariş başlığı", "alan": "alan:departman", "kaynak_sutun": "Departman",
     "kayit": 5, "degerler": [[1, "Satinalma"], [2, "Satinalma"], [3, "Satinalma"], [4, "Satinalma"], [5, "Uretim"]]},
    {"tablo": "suppliers", "duzey": "tedarikçi", "alan": "vkn", "kaynak_sutun": "VKN", "kayit": 1,
     "degerler": [[4, "2000000002"]]}]}


def _elle_kur(db_path):
    c = sqlite3.connect(db_path)
    ana, ek = ELLE.split("INSERT INTO import_runs")
    c.executescript(ana)
    c.execute("INSERT INTO import_runs" + ek.strip().rstrip(";"), (json.dumps(KALITE),))
    c.commit()
    c.close()


def _grup(api, tablo="purchase_orders", alan="alan:departman"):
    return api.get("/api/veri-duzeltme/elle/grup", params={"tablo": tablo, "alan": alan}).json()


def test_elle_degerli_uc_ve_kendiliginden_kapanan(db_path, admin_client):
    _elle_kur(db_path)
    g = _grup(admin_client)
    assert [(k["kayit_id"], k["panoda"], k["dosyada"]) for k in g["kayitlar"]] == \
        [(1, "Satinalma", None), (2, "Satinalma", None), (5, "Uretim", None)]
    assert (g["acik"], g["kendiliginden"], g["degisti"], g["alan_adi"]) == (3, 1, 1, "Departman")
    assert g["kayitlar"][0]["baslik"] == "S-1" and g["kayitlar"][0]["alt"] == "Kurgu Firma"
    ozet = admin_client.get("/api/veri-duzeltme/elle").json()
    assert ozet["toplam_acik"] == 4                                       # 3 departman + 1 VKN
    assert admin_client.get("/api/import/runs/9").json()["elle_duzeltilecek"] == 4


def test_elle_uc_karar_grup_karari_ve_geri_al(db_path, admin_client):
    _elle_kur(db_path)
    u = "/api/veri-duzeltme/elle/karar"
    r = admin_client.post(u, json={"tablo": "purchase_orders", "alan": "alan:departman", "karar": "kalsin",
                                   "kayit_ids": [1]}).json()
    assert r["yazilan"] == 1
    assert _q(db_path, "SELECT extra FROM purchase_orders WHERE id=1") == [('{"departman": "Satinalma"}',)]
    r = admin_client.post(u, json={"tablo": "purchase_orders", "alan": "alan:departman", "karar": "elle",
                                   "deger": " Uretim Planlama ", "kayit_ids": [2]}).json()
    assert json.loads(_q(db_path, "SELECT extra FROM purchase_orders WHERE id=2")[0][0]) == {"departman": "Uretim Planlama"}
    g = _grup(admin_client)
    assert g["acik"] == 1 and g["karar"] == 2
    assert admin_client.get("/api/import/runs/9").json()["elle_duzeltilecek"] == 2   # rozet merkezle aynı sayıyı görür
    r = admin_client.post(u, json={"tablo": "purchase_orders", "alan": "alan:departman", "karar": "al",
                                   "kapsam": "grup"}).json()
    assert r["yazilan"] == 1 and r["atlanan"] == 0
    assert json.loads(_q(db_path, "SELECT extra FROM purchase_orders WHERE id=5")[0][0]) == {"not": "x"}
    assert _grup(admin_client)["acik"] == 0
    # geri al: grup kararı (tek adım) → değer geri; kayıt yeniden açık
    admin_client.post("/api/veri-duzeltme/geri-al", json={"grup_id": r["grup_id"]})
    assert json.loads(_q(db_path, "SELECT extra FROM purchase_orders WHERE id=5")[0][0]) == {"departman": "Uretim",
                                                                                             "not": "x"}
    assert _grup(admin_client)["acik"] == 1
    k = admin_client.get("/api/veri-duzeltme/kayit").json()["kayitlar"]
    assert [x["tur"] for x in k] == ["geri_al", "duzeltme", "duzeltme", "duzeltme"]
    assert (k[1]["eski"], k[1]["yeni"], k[1]["geri_alindi"]) == ("Uretim", None, 1)
    # karardan sonra değer değişirse geri alma o kayda dokunmaz
    kid = k[2]["id"]                                                      # elle: Uretim Planlama
    _x(db_path, "UPDATE purchase_orders SET extra='{\"departman\": \"Baska\"}' WHERE id=2")
    assert admin_client.post("/api/veri-duzeltme/geri-al", json={"degisiklik_id": kid}).status_code == 409


def test_elle_tedarikci_vkn_ve_benzersizlik(db_path, admin_client):
    _elle_kur(db_path)
    u = "/api/veri-duzeltme/elle/karar"
    r = admin_client.post(u, json={"tablo": "suppliers", "alan": "vkn", "karar": "elle", "deger": "1000000000",
                                   "kayit_ids": [4]})
    assert r.status_code == 409                                           # VKN başka tedarikçide
    assert admin_client.post(u, json={"tablo": "suppliers", "alan": "vkn", "karar": "elle", "deger": "  ",
                                      "kayit_ids": [4]}).status_code == 400
    assert admin_client.post(u, json={"tablo": "suppliers", "alan": "vkn", "karar": "al",
                                      "kayit_ids": [4]}).json()["yazilan"] == 1
    assert _q(db_path, "SELECT vkn FROM suppliers WHERE id=4") == [(None,)]
    assert admin_client.post(u, json={"tablo": "orders", "alan": "x", "karar": "al",
                                      "kapsam": "grup"}).status_code == 400


def test_izleyici_giremez(db_path, admin_client):
    _x(db_path, TOHUM)
    admin_client.post("/api/auth/users", json={"username": "izle14e", "password": "Gecici-1234", "role": "viewer"})
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as iz:
        iz.post("/api/auth/login", json={"username": "izle14e", "password": "Gecici-1234"})
        for yol in ("/api/veri-duzeltme/ozet", "/api/veri-duzeltme/elle", "/api/veri-duzeltme/kayit",
                    "/api/veri-duzeltme/benzer?varlik=urun"):
            assert iz.get(yol).status_code in (401, 403), yol
        assert iz.post("/api/veri-duzeltme/benzer/birlestir",
                       json={"varlik": "urun", "kalan_id": 1, "ids": [2]}).status_code in (401, 403)
    assert _q(db_path, "SELECT COUNT(*) FROM products") == [(3,)]
