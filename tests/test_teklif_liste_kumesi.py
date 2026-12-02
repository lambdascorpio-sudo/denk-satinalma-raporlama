"""Sipariş çekmecesi › Teklifler sekmesi = "Karşılaştırmayı göster" pop-up'ıyla AYNI küme (karar 2026-10-04).
Tüm veri UYDURMA.

Sorun: sekme siparişin dahili talep no'sundaki TÜM teklifleri listeliyordu (aynı talepteki başka ürünler, başka
tedarikçiler, 0 fiyatlı satırlar — "66 teklif"); pop-up ise yalnız kalemlerin ürünleriyle eşleşenleri seçiyordu.
Kural: ana liste = siparişin kalemleriyle aynı (firma + kalem dahili no + ürün) teklifler — tek yardımcı
(`teklif_karsilastirma.siparis_teklif_kumesi`), iki yer onu çağırır. Diğer ürünlerin teklifleri ayrı alanda
(`diger_quotes`), kaybolmaz. Fiyatı 0/boş teklif "fiyat yok" (None), ürün grubunun sonunda.
"""
import sqlite3

from tests.test_t37d_kalem_teklif_bagi import S_BASLIK, S_ESLEME, T_BASLIK, T_ESLEME

SIPARIS = [["UYD-TL", "01", "Uyd Ted A", "TK-1", "Uyd Kalem 1", "05.01.2026", "100", "1", "DS-TL", "100"],
           ["UYD-TL", "01", "Uyd Ted A", "TK-2", "Uyd Kalem 2", "05.01.2026", "200", "2", "DS-TL", "100"]]
URUNLER = [("TK-1", "Uyd Kalem 1"), ("TK-2", "Uyd Kalem 2"),
           ("TX-3", "Uyd Diger 3"), ("TX-4", "Uyd Diger 4"), ("TX-5", "Uyd Diger 5")]
TEDARIKCILER = [("Uyd Ted A", 0), ("Uyd Ted B", 5), ("Uyd Ted C", -5)]
TEKLIF = [["DS-TL", "01", ted, kod, ad, str(90 + i * 10 + fark), "TRY", "01.01.2026"]
          for i, (kod, ad) in enumerate(URUNLER) for ted, fark in TEDARIKCILER]
# aynı talepte, sipariş kaleminin ürününe 0 fiyatlı teklif (fiyat yok)
TEKLIF.append(["DS-TL", "01", "Uyd Ted D", "TK-1", "Uyd Kalem 1", "0", "TRY", "01.01.2026"])


def _yukle(c):
    import tests.test_kalem_yenileme as kv
    eski = kv.BASLIK
    try:
        kv.BASLIK = S_BASLIK
        kv._yapistir(c, SIPARIS, esleme=S_ESLEME)
        kv.BASLIK = T_BASLIK
        kv._yapistir(c, TEKLIF, data_type="quotes", esleme=T_ESLEME)
    finally:
        kv.BASLIK = eski


def _oid(db_path):
    c = sqlite3.connect(db_path)
    try:
        return c.execute("SELECT id FROM purchase_orders WHERE order_no='UYD-TL'").fetchone()[0]
    finally:
        c.close()


def test_sekme_popup_ile_ayni_kume(admin_client, db_path):
    _yukle(admin_client)
    oid = _oid(db_path)
    p = admin_client.get(f"/api/orders/{oid}/process").json()
    k = admin_client.get(f"/api/orders/{oid}/teklif-karsilastirma").json()
    sekme = {q["id"] for q in p["actual_quotes"]}
    popup = {h["teklif_id"] for s in k["satirlar"] for h in s["hucreler"].values()}
    # 2 kalem ürünü × 3 tedarikçi + 1 fiyatsız = 7 (bugün 16: talepteki 5 ürün × 3 + 1)
    assert len(sekme) == 7, len(sekme)
    assert popup <= sekme
    assert {q["product_name"] for q in p["actual_quotes"]} == {"Uyd Kalem 1", "Uyd Kalem 2"}
    assert k["teklif_sayisi"] - k["eslesmeyen_teklif"] == len(sekme)


def test_diger_urunler_ayri_alanda_kaybolmaz(admin_client, db_path):
    _yukle(admin_client)
    p = admin_client.get(f"/api/orders/{_oid(db_path)}/process").json()
    diger = p["diger_quotes"]
    assert len(diger) == 9
    assert {q["product_name"] for q in diger} == {"Uyd Diger 3", "Uyd Diger 4", "Uyd Diger 5"}
    assert not ({q["id"] for q in diger} & {q["id"] for q in p["actual_quotes"]})


def test_fiyatsiz_teklif_fiyat_yok_ve_grubun_sonunda(admin_client, db_path):
    _yukle(admin_client)
    p = admin_client.get(f"/api/orders/{_oid(db_path)}/process").json()
    qs = p["actual_quotes"]
    # sıra: kalem (ürün) → fiyat; fiyatsız kendi ürün grubunun sonunda
    assert [q["product_name"] for q in qs] == ["Uyd Kalem 1"] * 4 + ["Uyd Kalem 2"] * 3
    assert [q["price"] for q in qs[:4]] == [85, 90, 95, None]
    assert [q["price"] for q in qs[4:]] == [95, 100, 105]
    assert all(q["kalem_id"] is not None for q in qs)
    assert len({q["kalem_id"] for q in qs}) == 2


def test_popup_fiyatsiz_teklifi_en_dusuke_katmaz(admin_client, db_path):
    _yukle(admin_client)
    k = admin_client.get(f"/api/orders/{_oid(db_path)}/teklif-karsilastirma").json()
    s1 = next(s for s in k["satirlar"] if s["kalem"] == "Uyd Kalem 1")
    d = next(c["anahtar"] for c in k["sutunlar"] if c["tedarikci"] == "Uyd Ted D")
    assert s1["hucreler"][d]["birim_fiyat"] is None
    assert d not in s1["en_dusuk"]
