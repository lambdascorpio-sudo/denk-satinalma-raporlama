"""Mesaj 30 — tablo sütun filtresi (`tf`), sütun kataloğu, değer listesi, tablo_ozet, Excel (`tf` + `sutunlar`),
Talepler listesi, tablo görünümü (saved_views). Fixture UYDURMA (gerçek firma/ürün adı yok).

Sözleşme: tablo filtresi ortak sözleşmesi (depo dışı iş emri belgesi).
"""
import io
import json
import sqlite3

import openpyxl
import pytest
from fastapi.testclient import TestClient

from tests.test_firma_yetki_detektor import _firma_ver

A, B = 1, 2
GRUPLAR = {"siparis", "tedarikci", "malzeme", "tutar", "teslim", "fatura", "onay", "bag", "nakliye", "organizasyon",
           "hesaplanan", "diger"}
TURLER = {"metin", "sayi", "para", "tarih", "durum", "evet_hayir"}
TABLOLAR = ("siparisler", "kalemler", "tedarikciler", "urunler", "teklifler", "talepler", "tasarruf")


def _seed(db_path):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'A1','Uyd Firma A'),(2,'B2','Uyd Firma B')")
    x("INSERT INTO suppliers(id, name, supplier_code, vkn) VALUES(1,'Çamkıya Uyd Ltd','C-1','1111111111'),"
      "(2,'Deniz Uyd AŞ','C-2','2222222222'),(3,'GIZLI-B Uyd','C-3','3333333333')")
    x("INSERT INTO products(id, code, name, extra) VALUES(1,'U-1','Vida Uyd','{\"malzeme_grubu\":\"BAG\"}'),"
      "(2,'U-2','Kablo Uyd','{\"malzeme_grubu\":\"ELK\"}'),(3,'U-3','Conta Uyd',NULL)")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_date, currency, "
          "exchange_rate, order_type, payment_terms, buyer, source) VALUES(?,?,?,?,?,?,?,?,?,?,?,'SA')")
    for r in [(1, 'PO-1', A, 1, '2025-03-01', '2025-03-01', 'TRY', None, 'PO001', '30 gün', 'Uyd Alıcı'),
              (2, 'PO-2', A, 2, '2025-04-01', '2025-04-01', 'EUR', 30.0, 'PO003', '60 gün', 'Uyd Alıcı'),
              (3, 'PO-3', A, 2, '2025-05-01', '2025-05-01', 'USD', None, 'PO001', None, None),
              (4, 'PO-4', A, 1, '2025-06-01', '2025-06-01', 'TRY', 1.0, 'PO006', '30 gün', 'İkinci Alıcı'),
              (9, 'GIZLI-B-PO', B, 3, '2025-06-01', '2025-06-01', 'TRY', 1.0, 'PO001', '30 gün', 'GIZLI-B-ALICI')]:
        x(po, r)
    oi = ("INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, "
          "delivery_status, invoice_status, promised_date, req_no, extra) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)")
    for r in [(1, 1, 1, 10, 'AD', 12, 120, 'OK', 'OK', '2025-03-10', 'T-1', '{"mal_merkezi":"Üretim Çağrı"}'),
              (2, 1, 2, 5, 'M', 2000, 10000, 'Kısmen', 'Hiç', '2025-03-20', 'T-1', '{"mal_merkezi":"ÜRETİM ÇAĞRI"}'),
              (3, 2, 2, 2, 'M', 100, 200, 'OK', 'OK', '2025-04-15', None, '{"mal_merkezi":"Bakım"}'),
              (4, 3, 3, 1, 'AD', 50, 50, 'Hiç', 'Hiç', '2025-05-10', None, None),
              (5, 4, 1, 100, 'AD', 25000, 2500000, 'Hiç', 'Hiç', '2025-06-20', 'T-2', '  '),
              (9, 9, 1, 1, 'AD', 777777, 777777, 'Hiç', 'Hiç', '2025-06-20', 'B-T-9', '{"mal_merkezi":"GIZLI-B-MM"}')]:
        x(oi, r)
    x("INSERT INTO field_registry(key, label, entity, source) VALUES('mal_merkezi','Mal.Merkezi','order_items','serbest'),"
      "('malzeme_grubu','Malzeme Grubu','products','taninan')")
    rq = ("INSERT INTO requisitions(id, req_no, company_id, product_id, quantity, unit, request_date, requestor, "
          "req_type) VALUES(?,?,?,?,?,?,?,?,?)")
    for r in [(1, 'T-1', A, 1, 10, 'AD', '2025-02-20', 'Uyd Talepçi', 'Malzeme'),
              (2, 'T-2', A, 1, 100, 'AD', '2025-05-22', 'Uyd Talepçi', 'Malzeme'),
              (3, 'T-3', A, 3, 4, 'AD', '2025-06-01', 'Başka Talepçi', 'Hizmet'),
              (4, 'B-T-9', B, 1, 1, 'AD', '2025-05-01', 'GIZLI-B-TALEPCI', 'Malzeme')]:
        x(rq, r)
    for i in (1, 2, 3, 4):
        x("INSERT INTO requisition_items(requisition_id, line_no, product_id, quantity, unit) "
          "SELECT id, 1, product_id, quantity, unit FROM requisitions WHERE id = ?", (i,))
    q = ("INSERT INTO quotes(id, company_id, internal_req_no, product_id, supplier_id, price, unit, currency, "
         "quote_date) VALUES(?,?,?,?,?,?,?,?,?)")
    for r in [(1, A, 'D-1', 1, 1, 10, 'AD', 'TRY', '2025-02-25'), (2, A, 'D-1', 1, 2, 12, 'AD', 'TRY', '2025-02-26'),
              (3, A, 'D-2', 2, 2, 90, 'M', 'EUR', '2025-03-25'), (4, B, 'D-9', 1, 3, 1, 'AD', 'TRY', '2025-05-01')]:
        x(q, r)
    c.commit()
    c.close()


def _izleyici(admin, ad="iz_tf"):
    r = admin.post("/api/auth/users", json={"username": ad, "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == ad)
    _firma_ver(admin, uid, [A], tum=False)
    from app.main import app
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": ad, "password": "Gecici-1234"}).status_code == 200
    assert c.post("/api/auth/change-password",
                  json={"old_password": "Gecici-1234", "new_password": "Izleyici-TF-2026"}).status_code == 200
    return c, uid


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    iz, uid = _izleyici(admin_client)
    return admin_client, iz, uid


def _tf(*xs):
    return [("tf", x) for x in xs]


# ── Katalog ──────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("tablo", TABLOLAR)
def test_katalog_sozlesme_bicimi(ortam, tablo):
    _, iz, _ = ortam
    r = iz.get(f"/api/tablolar/{tablo}/sutunlar")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["tablo"] == tablo
    assert {g["anahtar"] for g in d["gruplar"]} <= GRUPLAR and all(g["ad"] for g in d["gruplar"])
    anahtarlar = [s["anahtar"] for s in d["sutunlar"]]
    assert len(anahtarlar) == len(set(anahtarlar)) and len(anahtarlar) >= 5
    for s in d["sutunlar"]:
        assert s["grup"] in GRUPLAR and s["tur"] in TURLER, s
        assert {"anahtar", "ad", "grup", "tur", "varsayilan_gorunur", "filtrelenir", "siralanir", "veri_yok"} <= set(s)
    assert any(s["varsayilan_gorunur"] for s in d["sutunlar"])


def test_katalog_kalemler_serbest_alan_ve_genis(ortam):
    _, iz, _ = ortam
    d = iz.get("/api/tablolar/kalemler/sutunlar").json()
    s = {x["anahtar"]: x for x in d["sutunlar"]}
    assert len(s) >= 36, len(s)        # Canias kalem dökümü 36 sütun + hesaplananlar
    mm = s["alan:mal_merkezi"]
    assert mm["ad"] == "Mal.Merkezi" and mm["kaynak_baslik"] == "Mal.Merkezi" and mm["filtrelenir"]
    assert s["alan:malzeme_grubu"]["grup"] in GRUPLAR
    assert s["amount_try"]["tur"] == "para" and s["amount_try"]["grup"] == "hesaplanan" and s["amount_try"]["kural"]
    for k in ("order_no", "supplier_name", "product_name", "order_type", "buyer", "promised_date", "gecikme_gun",
              "talepten_siparise_gun", "fatura_farki"):
        assert k in s, k


def test_katalog_ekran_kapisi_yokluk(ortam):
    admin, iz, uid = ortam
    u = next(x for x in admin.get("/api/auth/users").json() if x["id"] == uid)
    p = admin.get(f"/api/auth/profiller/{u['profil']['id']}").json()
    ekr = [e for e in list(p["ekranlar"]) + list(p["ozel_anahtarlar"]) if e != "urunler"]
    r = admin.put(f"/api/auth/profiller/{p['id']}", json={
        "ad": p["ad"], "aciklama": p.get("aciklama"), "tum_firmalar": False, "firmalar": [A],
        "kurallar": [], "ekranlar": ekr})
    assert r.status_code == 200, r.text
    assert iz.get("/api/tablolar/urunler/sutunlar").status_code in (403, 404)
    assert iz.get("/api/tablolar/kalemler/sutunlar").status_code == 200
    assert iz.get("/api/tablolar/yok/sutunlar").status_code == 404


# ── tf motoru ─────────────────────────────────────────────────────────────────────────────────────────────────────

def _kalemler(c, *tf, **q):
    r = c.get("/api/orders/items", params=list({"limit": 500, **q}.items()) + _tf(*tf))
    assert r.status_code == 200, r.text
    return r.json()


def test_tf_metin_katlama_ve_bos_kovasi(ortam):
    _, iz, _ = ortam
    d = _kalemler(iz, "alan:mal_merkezi:icerir:uretim cagri")
    assert sorted(x["item_id"] for x in d["data"]) == [1, 2]          # Türkçe katlama + büyük/küçük harf
    assert all(x["alan:mal_merkezi"] for x in d["data"])
    d = _kalemler(iz, "alan:mal_merkezi:in:Bakım|")                     # boş değer = (boş) kovası (yalnız boşluk dahil)
    assert sorted(x["item_id"] for x in d["data"]) == [3, 4, 5]
    d = _kalemler(iz, "alan:mal_merkezi:bos:")
    assert sorted(x["item_id"] for x in d["data"]) == [4, 5]
    d = _kalemler(iz, "supplier_name:baslar:camkiya")
    assert sorted(x["item_id"] for x in d["data"]) == [1, 2, 5]


def test_tf_para_kur_yok_kovasi_ve_tablo_ozet(ortam):
    _, iz, _ = ortam
    d = _kalemler(iz, "amount_try:gt:1000")
    assert sorted(x["item_id"] for x in d["data"]) == [2, 3, 5]       # 3: 200 EUR × 30 = 6000 TL; 4 USD kursuz
    o = d["tablo_ozet"]
    assert o["satir"] == 3 and o["toplam_satir"] == 5
    assert o["toplam_try"] == pytest.approx(10000 + 6000 + 2500000) and o["kural"]
    d = _kalemler(iz, "amount_try:in:(kur yok)")
    assert [x["item_id"] for x in d["data"]] == [4]
    d = _kalemler(iz, "amount_try:arasinda:100|6000")
    assert sorted(x["item_id"] for x in d["data"]) == [1, 3]
    d = _kalemler(iz, "amount_try:lt:100000", "order_type:in:PO001")    # alanlar arası VE
    assert sorted(x["item_id"] for x in d["data"]) == [1, 2]


def test_tf_tarih_goreli_veri_tarihine_gore(ortam):
    _, iz, _ = ortam
    # veri tarihi = görünür verideki en son sipariş dönem tarihi (2025-06-01): "bu ay" = Haziran 2025
    d = _kalemler(iz, "promised_date:bu_ay:")
    assert sorted(x["item_id"] for x in d["data"]) == [5]
    d = _kalemler(iz, "promised_date:termin_gecmis:")
    # Tur 46-D: termini geçmiş = gecikmiş AÇIK kalem (Süzgeç/Risk tanımı). Tur 47 A: açık = stok girişi boş ya da
    # 'Kısmen' (kullanıcı tanımı 3: stok girişi boş = teslim edilmemiş) — 1 ve 3 'OK' ama stok girişi YOK → açık sayılır
    assert sorted(x["item_id"] for x in d["data"]) == [1, 2, 3, 4]
    d = _kalemler(iz, "promised_date:arasinda:2025-03-15|2025-05-10")
    assert sorted(x["item_id"] for x in d["data"]) == [2, 3, 4]


def test_tf_gecersiz_400(ortam):
    _, iz, _ = ortam
    for bozuk in ("yok_sutun:in:x", "order_no:uydur:x", "amount_try:gt:abc", "promised_date:gt:31.02.2025",
                  "alan:yok_alan:in:x", "order_no"):
        r = iz.get("/api/orders/items", params=_tf(bozuk))
        assert r.status_code == 400, (bozuk, r.status_code)


def test_tf_firma_yetkisi_genislemez(ortam):
    _, iz, _ = ortam
    d = _kalemler(iz, "alan:mal_merkezi:in:GIZLI-B-MM")
    assert d["data"] == [] and d["tablo_ozet"]["satir"] == 0
    v = iz.get("/api/tablolar/kalemler/degerler", params={"sutun": "alan:mal_merkezi"}).json()
    assert "GIZLI-B" not in json.dumps(v, ensure_ascii=False)


# ── Değer listesi ────────────────────────────────────────────────────────────────────────────────────────────────

def test_degerler_diger_tf_uygulanir_kendi_haric(ortam):
    _, iz, _ = ortam
    v = iz.get("/api/tablolar/kalemler/degerler",
               params=[("sutun", "order_type"), ("tf", "order_type:in:PO003"), ("tf", "unit:in:AD")]).json()
    # kendi sütunu (order_type) hariç, diğer tf (birim AD) uygulanmış: 1 (PO001), 4 (PO001), 5 (PO006)
    assert {d["deger"]: d["sayi"] for d in v["degerler"]} == {"PO001": 2, "PO006": 1}
    assert v["degerler"][0]["deger"] == "PO001" and v["kesik"] is False and v["toplam_farkli"] == 2
    v = iz.get("/api/tablolar/kalemler/degerler", params={"sutun": "alan:mal_merkezi", "ara": "uretim"}).json()
    assert {d["deger"] for d in v["degerler"]} == {"Üretim Çağrı", "ÜRETİM ÇAĞRI"}
    v = iz.get("/api/tablolar/kalemler/degerler", params={"sutun": "alan:mal_merkezi"}).json()
    assert v["bos"] == 2


def test_degerler_para_sutunu_aralik(ortam):
    _, iz, _ = ortam
    v = iz.get("/api/tablolar/kalemler/degerler", params={"sutun": "amount_try"}).json()
    assert v["min"] == 120 and v["max"] == 2500000 and len(v["ceyrekler"]) == 3
    assert v["esikler"] == [10000, 100000, 1000000, 10000000] and v["kur_yok"] == 1


def test_degerler_suzgec_f_uygulanir(ortam):
    _, iz, _ = ortam
    v = iz.get("/api/tablolar/kalemler/degerler", params={"sutun": "unit", "f": "evrak_tipi:PO001"}).json()
    assert {d["deger"]: d["sayi"] for d in v["degerler"]} == {"AD": 2, "M": 1}


# ── Siparişler / tedarikçiler / ürünler / teklifler ─────────────────────────────────────────────────────────────

def test_siparisler_tf_ve_ek_sutunlar(ortam):
    _, iz, _ = ortam
    r = iz.get("/api/orders/", params=[("page_size", 100), ("tf", "buyer:icerir:alici"), ("tf", "total_try:ge:100")])
    assert r.status_code == 200, r.text
    d = r.json()
    assert sorted(x["order_no"] for x in d["data"]) == ["PO-1", "PO-2", "PO-4"]
    assert d["total"] == 3 and d["tablo_ozet"]["satir"] == 3 and d["tablo_ozet"]["toplam_satir"] == 4
    assert all("buyer" in x for x in d["data"])


def test_tedarikciler_tf(ortam):
    _, iz, _ = ortam
    r = iz.get("/api/suppliers/", params=[("page_size", 100), ("tf", "name:icerir:deniz")])
    assert r.status_code == 200, r.text
    d = r.json()
    assert [x["name"] for x in d["data"]] == ["Deniz Uyd AŞ"] and d["total"] == 1
    assert d["tablo_ozet"]["satir"] == 1


def test_urunler_tf_python_ayni_kural(ortam):
    _, iz, _ = ortam
    r = iz.get("/api/products/", params=[("page_size", 100), ("tf", "name:icerir:VİDA")])
    assert r.status_code == 200, r.text
    d = r.json()
    assert [x["code"] for x in d["data"]] == ["U-1"] and d["total"] == 1 and d["tablo_ozet"]["satir"] == 1


def test_teklifler_tf_python(ortam):
    _, iz, _ = ortam
    r = iz.get("/api/quotes/comparisons", params=[("page_size", 100), ("tf", "currency:in:EUR")])
    assert r.status_code == 200, r.text
    d = r.json()
    assert [x["currency"] for x in d["data"]] == ["EUR"] and d["tablo_ozet"]["satir"] == 1


# ── Talepler listesi ────────────────────────────────────────────────────────────────────────────────────────────

def test_talepler_liste_durum_bag_bekleme(ortam):
    _, iz, _ = ortam
    r = iz.get("/api/talepler/", params={"page_size": 50})
    assert r.status_code == 200, r.text
    d = r.json()
    t = {x["talep_no"]: x for x in d["data"]}
    assert set(t) == {"T-1", "T-2", "T-3"}                                # B firması görünmez
    assert t["T-1"]["durum"] == "siparise_dondu" and t["T-1"]["siparis_no"] == "PO-1"
    assert t["T-1"]["bekleme_gun"] == 9                                   # 2025-02-20 → 2025-03-01
    assert t["T-3"]["durum"] == "bekliyor" and t["T-3"]["siparis_no"] is None
    assert t["T-3"]["bekleme_gun"] == 0                                   # veri tarihi 2025-06-01
    assert d["total"] == 3 and d["tablo_ozet"]["toplam_try"] is None
    r = iz.get("/api/talepler/", params=[("tf", "durum:in:bekliyor")])
    assert [x["talep_no"] for x in r.json()["data"]] == ["T-3"]
    r = iz.get("/api/talepler/", params={"search": "T-2"})
    assert [x["talep_no"] for x in r.json()["data"]] == ["T-2"]


# ── Excel ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def _xlsx(r, sayfa):
    assert r.status_code == 200, r.text
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    return wb, list(wb[sayfa].iter_rows(values_only=True))


@pytest.mark.parametrize("liste,excel,sayfa,anahtar,tf,sayfalama", [
    ("/api/orders/items", "/api/export/order-items.xlsx", "Kalemler", "order_no", "amount_try:gt:1000", {"limit": 500}),
    ("/api/orders/", "/api/export/orders.xlsx", "Siparişler", "order_no", "buyer:icerir:alici", {"page_size": 1000}),
    ("/api/suppliers/", "/api/export/suppliers.xlsx", "Tedarikçiler", "name", "name:icerir:deniz", {"page_size": 1000}),
    ("/api/products/", "/api/export/products.xlsx", "Ürünler", "code", "name:icerir:vida", {"page_size": 1000}),
    ("/api/quotes/comparisons", "/api/export/quotes.xlsx", "Teklifler", "product_code", "currency:in:EUR",
     {"page_size": 500}),
    ("/api/talepler/", "/api/export/talepler.xlsx", "Talepler", "talep_no", "durum:in:siparise_dondu",
     {"page_size": 1000}),
])
def test_excel_tf_sutunlar_satir_esitligi(ortam, liste, excel, sayfa, anahtar, tf, sayfalama):
    _, iz, _ = ortam
    beklenen = [x[anahtar] for x in iz.get(liste, params=list(sayfalama.items()) + _tf(tf)).json()["data"]]
    assert beklenen, "tf hiçbir satır bırakmadı — karşılaştırma kör"
    katalog = {s["anahtar"]: s for s in iz.get(f"/api/tablolar/{_TABLO[excel]}/sutunlar").json()["sutunlar"]}
    secili = [anahtar] + [k for k in katalog if k != anahtar][:2]
    wb, satir = _xlsx(iz.get(excel, params=[("sutunlar", ",".join(secili))] + _tf(tf)), sayfa)
    assert list(satir[0]) == [katalog[k]["kisa"] for k in secili]       # T63-E EK-2: başlık kısa, tam ad Açıklamalar'da
    assert [s[0] for s in satir[1:]] == beklenen
    assert "Filtre" in wb.sheetnames
    filtre = [list(r) for r in wb["Filtre"].iter_rows(values_only=True)]
    assert any(katalog[tf.split(":")[0]]["ad"] in str(r) for r in filtre[1:]), filtre


_TABLO = {"/api/export/order-items.xlsx": "kalemler", "/api/export/orders.xlsx": "siparisler",
          "/api/export/suppliers.xlsx": "tedarikciler", "/api/export/products.xlsx": "urunler",
          "/api/export/quotes.xlsx": "teklifler", "/api/export/talepler.xlsx": "talepler"}


@pytest.mark.parametrize("q", [{}, {"search": "T-2"}, {"sort_by": "talep_no", "sort_dir": "asc"},
                               {"sort_by": "bekleme_gun"}, {"tf": "durum:in:bekliyor"}, {"year": 2025}])
def test_talepler_excel_liste_ile_ayni(ortam, q):
    """EXCEL_ESLEME kalıbı: Talepler Excel'i = liste (aynı sıra), standart sütunlarla."""
    _, iz, _ = ortam
    beklenen = [x["talep_no"] for x in iz.get("/api/talepler/", params={**q, "page_size": 1000}).json()["data"]]
    _wb, satir = _xlsx(iz.get("/api/export/talepler.xlsx", params=q), "Talepler")
    assert [s[0] for s in satir[1:]] == beklenen


def test_excel_sutunlar_bilinmeyen_400(ortam):
    _, iz, _ = ortam
    assert iz.get("/api/export/order-items.xlsx", params={"sutunlar": "order_no,uydurma"}).status_code == 400


# ── Kayıtlı tablo görünümü ──────────────────────────────────────────────────────────────────────────────────────

def _gorunum(c, ad, varsayilan=False, tf=("order_type:in:PO001",)):
    r = c.post("/api/views", json={"name": ad, "screen": "tablo-kalemler", "state": {
        "tablo": "kalemler", "tf": list(tf), "siralama": "tutar:desc", "sutunlar": ["order_no", "amount_try"],
        "varsayilan": varsayilan, "yildiz": True}})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_gorunum_kisisel_varsayilan_tek(ortam):
    _, iz, _ = ortam
    v1 = _gorunum(iz, "Benim 1", varsayilan=True)
    v2 = _gorunum(iz, "Benim 2", varsayilan=True)
    vs = {v["id"]: v for v in iz.get("/api/views", params={"screen": "tablo-kalemler"}).json()}
    assert vs[v2]["state"]["varsayilan"] is True and vs[v1]["state"]["varsayilan"] is False
    assert vs[v2]["state"]["tf"] == ["order_type:in:PO001"] and vs[v2]["state"]["sutunlar"] == ["order_no", "amount_try"]
    d = iz.get("/api/tablolar/kalemler/varsayilan-gorunum").json()
    assert d["gorunum"]["id"] == v2 and d["kaynak"] == "kisisel"
    r = iz.post("/api/views", json={"name": "Bozuk", "screen": "tablo-kalemler",
                                    "state": {"tablo": "kalemler", "tf": ["order_type"]}})
    assert r.status_code == 422


def test_gorunum_profil_varsayilani_yonetici(ortam):
    admin, iz, uid = ortam
    vid = _gorunum(admin, "Ekip görünümü", tf=("order_type:in:PO001", "supplier_name:in:GIZLI-B Uyd"))
    pid = next(x for x in admin.get("/api/auth/users").json() if x["id"] == uid)["profil"]["id"]
    assert iz.put("/api/tablolar/kalemler/profil-varsayilan",
                  json={"profil_id": pid, "gorunum_id": vid}).status_code == 403
    r = admin.put("/api/tablolar/kalemler/profil-varsayilan", json={"profil_id": pid, "gorunum_id": vid})
    assert r.status_code == 200, r.text
    d = iz.get("/api/tablolar/kalemler/varsayilan-gorunum").json()
    assert d["kaynak"] == "profil" and d["gorunum"]["state"]["sutunlar"] == ["order_no", "amount_try"]
    # alıcının kapsamında geçmeyen değer metni ayıklanır (yetki = yokluk); kaç koşulun düştüğü söylenir
    assert "GIZLI-B" not in json.dumps(d, ensure_ascii=False) and d["dropped"] == 1


# ── KAPI ek kararları (sözleşme boşlukları, 2026-10-05) ────────────────────────────────────────────────────────────

def test_ayni_sutun_veya_farkli_sutun_ve(ortam):
    """Ek 4: aynı anahtar → VEYA (tutar > 1 Mn VEYA kur yok), farklı anahtar → VE."""
    _, iz, _ = ortam
    d = _kalemler(iz, "amount_try:gt:1000000", "amount_try:in:(kur yok)")
    assert sorted(x["item_id"] for x in d["data"]) == [4, 5]
    d = _kalemler(iz, "amount_try:gt:1000000", "amount_try:in:(kur yok)", "order_type:in:PO001")
    assert [x["item_id"] for x in d["data"]] == [4]
    r = iz.get("/api/products/", params=[("page_size", 100), ("tf", "name:icerir:vida"), ("tf", "name:icerir:kablo")])
    assert sorted(x["code"] for x in r.json()["data"]) == ["U-1", "U-2"]
    v = iz.get("/api/tablolar/kalemler/degerler", params=[("sutun", "unit"), ("tf", "order_type:in:PO003"),
                                                           ("tf", "order_type:in:PO006")]).json()
    assert {d["deger"]: d["sayi"] for d in v["degerler"]} == {"M": 1, "AD": 1}


@pytest.mark.parametrize("liste,anahtar,siralama", [
    ("/api/orders/items", "item_id", "amount_try:asc"), ("/api/orders/", "order_no", "total_excl_tax:asc"),
    ("/api/suppliers/", "name", "name:asc"), ("/api/products/", "code", "code:desc"),
    ("/api/quotes/comparisons", "product_code", "product_code:asc"), ("/api/talepler/", "talep_no", "bekleme_gun:asc"),
])
def test_siralama_parametresi(ortam, liste, anahtar, siralama):
    """Ek 2: `siralama=<anahtar>:asc|desc` liste uçlarında; sıralanmayan sütun 400."""
    _, iz, _ = ortam
    r = iz.get(liste, params={"siralama": siralama, "page_size": 500, "limit": 500})
    assert r.status_code == 200, r.text
    alan, yon = siralama.split(":")
    vals = [x[alan] for x in r.json()["data"] if x.get(alan) is not None]
    assert len(vals) >= 2 and vals == sorted(vals, reverse=yon == "desc"), vals
    assert iz.get(liste, params={"siralama": "uydurma:asc"}).status_code == 400


def test_excel_siralama_liste_ile_ayni(ortam):
    _, iz, _ = ortam
    q = {"siralama": "amount_try:asc", "sutunlar": "order_no,amount_try"}
    beklenen = [x["order_no"] for x in iz.get("/api/orders/items", params={**q, "limit": 500}).json()["data"]]
    _wb, satir = _xlsx(iz.get("/api/export/order-items.xlsx", params=q), "Kalemler")
    assert [s[0] for s in satir[1:]] == beklenen


def test_katalog_suzgec_anahtari(ortam):
    """Ek 7: terfi yalnız Süzgeç'te karşılığı olan sütunda; yoksa null."""
    _, iz, _ = ortam
    s = {x["anahtar"]: x for x in iz.get("/api/tablolar/kalemler/sutunlar").json()["sutunlar"]}
    assert s["order_type"]["suzgec_anahtari"] == "evrak_tipi"
    assert s["alan:mal_merkezi"]["suzgec_anahtari"] == "alan:mal_merkezi"
    assert s["order_no"]["suzgec_anahtari"] is None and s["amount_try"]["suzgec_anahtari"] is None
    from app.filters import STANDART_ALANLAR
    for t in ("siparisler", "kalemler"):
        for x in iz.get(f"/api/tablolar/{t}/sutunlar").json()["sutunlar"]:
            z = x["suzgec_anahtari"]
            assert z is None or z in STANDART_ALANLAR or z.startswith("alan:"), x


# ── DENETIM-A düzeltmeleri (B1–B4) ──────────────────────────────────────────────────────────────────────────────────

def _gizli_b_alani(db_path):
    """B firmasına özgü serbest alan (A izleyicisinin kataloğunda YOK) + B'de sayı türlü 'inf' hücreli alan."""
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET extra = '{\"mal_merkezi\":\"GIZLI-B-MM\",\"gizli_b_alani\":\"GIZLI-B-DEGER\"}' "
              "WHERE id = 9")
    c.execute("INSERT INTO field_registry(key, label, entity, source) VALUES('gizli_b_alani','Gizli B','order_items',"
              "'serbest')")
    c.commit()
    c.close()


_GIZLI_TF = ["supplier_name:in:Çamkıya Uyd Ltd|GIZLI-B Uyd", "buyer:nin:GIZLI-B-ALICI",
             "alan:mal_merkezi:esit_degil:GIZLI-B-MM", "alan:mal_merkezi:icerir:gizli", "alan:mal_merkezi:esit:bakım",
             "alan:gizli_b_alani:in:GIZLI-B-DEGER", "order_type:in:PO001|PO003", "amount_try:gt:1000"]


def _gizli_gorunum(admin, ad="Ortak ekip", paylas=True):
    r = admin.post("/api/views", json={"name": ad, "screen": "tablo-kalemler", "shared": paylas, "state": {
        "tablo": "kalemler", "tf": _GIZLI_TF, "siralama": "alan:gizli_b_alani:desc",
        "sutunlar": ["order_no", "alan:gizli_b_alani", "amount_try"]}})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _gizli_yok(d):
    s = json.dumps(d, ensure_ascii=False)
    assert "GIZLI" not in s and "gizli" not in s, s


def test_b1_paylasilan_gorunum_deger_basina_ayiklanir(ortam, db_path):
    """DENETIM-A B1: ayıklama DEĞER başına; kapsam dışı serbest alan sütunlar/sıralamadan da düşer; serbest metin
    (icerir/esit_degil) başkasına dönmez; `dropped` sayısı doğru, değerler yanıtta yok."""
    admin, iz, _ = ortam
    _gizli_b_alani(db_path)
    vid = _gizli_gorunum(admin)
    sahip = {v["id"]: v for v in admin.get("/api/views", params={"screen": "tablo-kalemler"}).json()}[vid]
    assert sahip["state"]["tf"] == _GIZLI_TF and sahip["dropped"] == 0      # sahibine dokunulmaz
    v = {v["id"]: v for v in iz.get("/api/views", params={"screen": "tablo-kalemler"}).json()}[vid]
    _gizli_yok(v)
    assert v["state"]["tf"] == ["supplier_name:in:Çamkıya Uyd Ltd", "alan:mal_merkezi:esit:bakım",
                                "order_type:in:PO001|PO003", "amount_try:gt:1000"]
    assert v["state"]["sutunlar"] == ["order_no", "amount_try"] and v["state"]["siralama"] is None
    # düşen: GIZLI-B Uyd değeri + nin değeri + esit_degil + icerir + gizli alan koşulu = 5
    assert v["dropped"] == 5, v


def test_b1_profil_varsayilani_ayni_yoldan(ortam, db_path):
    admin, iz, uid = ortam
    _gizli_b_alani(db_path)
    vid = _gizli_gorunum(admin, "Profil ekip", paylas=False)
    pid = next(x for x in admin.get("/api/auth/users").json() if x["id"] == uid)["profil"]["id"]
    assert admin.put("/api/tablolar/kalemler/profil-varsayilan",
                     json={"profil_id": pid, "gorunum_id": vid}).status_code == 200
    d = iz.get("/api/tablolar/kalemler/varsayilan-gorunum").json()
    _gizli_yok(d)
    assert d["kaynak"] == "profil" and d["dropped"] == 5
    assert d["gorunum"]["state"]["sutunlar"] == ["order_no", "amount_try"]


def test_b2_sayi_alani_inf_nan_500_vermez(ortam, db_path):
    """DENETIM-A B2: 'inf'/'nan' hücresi sayı sayılmaz (değer listesi 500 vermez); gt:nan / gt:inf → 400."""
    admin, iz, _ = ortam
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET extra = json_set(COALESCE(NULLIF(TRIM(extra), ''), '{}'), '$.tuhaf', "
              "CASE id WHEN 1 THEN 'inf' WHEN 2 THEN 'nan' WHEN 3 THEN '-inf' ELSE '5' END) WHERE id IN (1,2,3,4)")
    c.execute("INSERT INTO field_registry(key, label, entity, source) VALUES('tuhaf','Tuhaf','order_items','serbest')")
    c.commit()
    c.close()
    for kim in (admin, iz):
        r = kim.get("/api/tablolar/kalemler/degerler", params={"sutun": "alan:tuhaf"})
        assert r.status_code == 200, r.text
    for x in ("nan", "inf", "-inf", "1e999999", "NaN"):
        assert iz.get("/api/orders/items", params=_tf(f"amount_try:gt:{x}")).status_code == 400, x
        assert iz.get("/api/orders/items", params=_tf(f"amount_try:arasinda:0|{x}")).status_code == 400, x


def test_b3_gorunum_listesi_tam_sorgu_kosmaz(ortam, monkeypatch):
    """DENETIM-A B3: başkasının 5 görünümü × 30 tf → okuyanın kapsamı tablo başına TEK küme sorgusuyla okunur."""
    admin, iz, _ = ortam
    tf = [f"alan:mal_merkezi:in:Bakım|X{i}" for i in range(10)] + [f"supplier_name:in:Deniz Uyd AŞ|Y{i}"
                                                                    for i in range(10)] + [
        f"amount_try:gt:{i}" for i in range(10)]
    for i in range(5):
        r = admin.post("/api/views", json={"name": f"Ağır {i}", "screen": "tablo-kalemler", "shared": True,
                                           "state": {"tablo": "kalemler", "tf": tf}})
        assert r.status_code == 200, r.text
    from app.routers import tablolar
    sayac = {"n": 0}
    asil = tablolar.kume

    def say(*a, **k):
        sayac["n"] += 1
        return asil(*a, **k)
    monkeypatch.setattr(tablolar, "kume", say)
    vs = [v for v in iz.get("/api/views", params={"screen": "tablo-kalemler"}).json() if not v["mine"]]
    assert len(vs) == 5 and all(v["dropped"] == 20 for v in vs), [v["dropped"] for v in vs]
    assert sayac["n"] <= 1, sayac


def test_b4_siparis_excel_secimde_tf_duser(ortam):
    """DENETIM-A B4: seçim varken tf düşer (kalem/ürün Excel'i ile aynı kural); atlanan yalnız yetkisiz/bulunmayan."""
    _, iz, _ = ortam
    r = iz.get("/api/export/orders.xlsx", params=[("secim", "siparis:1|2|9"), ("tf", "order_type:in:PO003")])
    _wb, satir = _xlsx(r, "Siparişler")
    assert sorted(s[0] for s in satir[1:]) == ["PO-1", "PO-2"]
    assert r.headers.get("X-Secim-Atlanan") == "1"      # yalnız B firmasının siparişi (yetkisiz)


def test_b4_tedarikci_excel_secimde_tf_duser_ve_dayanak(ortam):
    """B4 aynı sınıf: tedarikçi Excel'inde seçim + tf → tf düşer; `sutunlar` seçimi Dayanak'taki seçim notunu ezmez."""
    _, iz, _ = ortam
    r = iz.get("/api/export/suppliers.xlsx", params=[("secim", "tedarikci:1|2|3"), ("tf", "name:icerir:deniz")])
    wb, satir = _xlsx(r, "Tedarikçiler")
    assert sorted(s[0] for s in satir[1:]) == ["Deniz Uyd AŞ", "Çamkıya Uyd Ltd"]
    assert r.headers.get("X-Secim-Atlanan") == "1"
    dayanak = json.dumps([list(x) for x in wb["Dayanak"].iter_rows(values_only=True)], ensure_ascii=False, default=str)
    assert "seçili 3 tedarikçi" in dayanak, dayanak
    wb, _s = _xlsx(iz.get("/api/export/suppliers.xlsx", params={"sutunlar": "name,total_spend"}), "Tedarikçiler")
    dayanak = json.dumps([list(x) for x in wb["Dayanak"].iter_rows(values_only=True)], ensure_ascii=False, default=str)
    assert "seçili" not in dayanak, dayanak


# ── Teklifler › Tasarruf fırsatı (G1 filtre yayma): sunucu `tf` + tablo_ozet + Excel satır eşitliği ─────────────────

def _tasarruf_bagla(db_path):
    """İki kalemi teklif grubuna dahili talep no ile bağla: U-1 TRY (12 → rakip en ucuz 10) · U-2 EUR (100 → 90). Tur 81-B:
    fırsat yalnız rakipten doğar; en ucuz teklifler sipariş tedarikçisinin kendisinden rakip kayda (40) taşınır."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO suppliers(id, name) VALUES (40, 'Uyd Rakip')")
    c.execute("UPDATE quotes SET supplier_id = 40 WHERE id IN (1, 3)")
    c.execute("UPDATE order_items SET internal_req_no='D-1' WHERE id=1")
    c.execute("UPDATE order_items SET internal_req_no='D-2' WHERE id=3")
    c.commit()
    c.close()


def _savings(c, *tf, **q):
    r = c.get("/api/quotes/savings", params=list({"limit": 500, **q}.items()) + _tf(*tf))
    assert r.status_code == 200, r.text
    return r.json()


def test_tasarruf_tf_tablo_ozet_ve_siralama(ortam, db_path):
    _tasarruf_bagla(db_path)
    _, iz, _ = ortam
    hepsi = _savings(iz)
    assert sorted(x["product_code"] for x in hepsi["data"]) == ["U-1", "U-2"]
    d = _savings(iz, "currency:in:EUR")
    assert [x["product_code"] for x in d["data"]] == ["U-2"] and d["total"] == 1
    assert d["tablo_ozet"]["satir"] == 1 and d["tablo_ozet"]["toplam_satir"] == 2
    assert d["tablo_ozet"]["toplam_try"] is None                         # para birimleri toplanmaz
    assert d["totals_by_currency"] == hepsi["totals_by_currency"]         # sayfa özeti Süzgeç kapsamında kalır
    assert [x["product_code"] for x in _savings(iz, "product_name:icerir:vıda")["data"]] == ["U-1"]   # katlama
    assert _savings(iz, "saving:gt:1000")["data"] == []
    assert [x["product_code"] for x in _savings(iz, siralama="product_code:desc")["data"]] == ["U-2", "U-1"]
    assert [x["product_code"] for x in _savings(iz, siralama="product_code:asc")["data"]] == ["U-1", "U-2"]
    assert iz.get("/api/quotes/savings", params=_tf("yok:in:x")).status_code == 400
    assert iz.get("/api/quotes/savings", params={"siralama": "orders_yok:asc"}).status_code == 400


def test_tasarruf_degerler_diger_tf(ortam, db_path):
    _tasarruf_bagla(db_path)
    _, iz, _ = ortam
    r = iz.get("/api/tablolar/tasarruf/degerler", params=[("sutun", "currency")])
    assert r.status_code == 200, r.text
    assert {x["deger"]: x["sayi"] for x in r.json()["degerler"]} == {"TL": 1, "EUR": 1}   # TRY sunucuda TL olarak normalleşir
    r = iz.get("/api/tablolar/tasarruf/degerler", params=[("sutun", "currency")] + _tf("product_code:in:U-1"))
    assert {x["deger"] for x in r.json()["degerler"]} == {"TL"}


def test_tasarruf_degerler_ekran_para_birimini_izler(ortam, db_path):
    """DENETIM-FILTRE B5: Tasarruf ekranının para birimi seçimi (`currency`, /api/quotes/savings ile aynı) değer
    listesinin sayılarına da uygulanır — ekranda görünmeyen satır sayılmaz."""
    _tasarruf_bagla(db_path)
    _, iz, _ = ortam
    beklenen = {x["product_code"] for x in iz.get("/api/quotes/savings", params={"currency": "EUR"}).json()["data"]}
    assert beklenen == {"U-2"}
    r = iz.get("/api/tablolar/tasarruf/degerler", params={"sutun": "product_code", "currency": "EUR"})
    assert r.status_code == 200, r.text
    assert {x["deger"]: x["sayi"] for x in r.json()["degerler"]} == {"U-2": 1}
    r = iz.get("/api/tablolar/tasarruf/degerler", params={"sutun": "product_code"})
    assert {x["deger"] for x in r.json()["degerler"]} == {"U-1", "U-2"}


@pytest.mark.parametrize("tf,siralama", [("currency:in:EUR", None), ("saving:gt:0", "product_code:desc"),
                                         (None, "saving:asc")])
def test_tasarruf_excel_satir_esitligi(ortam, db_path, tf, siralama):
    _tasarruf_bagla(db_path)
    _, iz, _ = ortam
    q = [("siralama", siralama)] if siralama else []
    t = _tf(tf) if tf else []
    beklenen = [x["product_code"] for x in iz.get("/api/quotes/savings", params=[("limit", 500)] + q + t).json()["data"]]
    assert beklenen
    katalog = {s["anahtar"]: s for s in iz.get("/api/tablolar/tasarruf/sutunlar").json()["sutunlar"]}
    secili = ["product_code", "currency", "saving"]
    wb, satir = _xlsx(iz.get("/api/export/savings.xlsx", params=[("sutunlar", ",".join(secili))] + q + t), "Tasarruf")
    assert list(satir[0]) == [katalog[k]["kisa"] for k in secili]       # T63-E EK-2: başlık kısa
    assert [s[0] for s in satir[1:]] == beklenen
    _wb, std = _xlsx(iz.get("/api/export/savings.xlsx", params=q + t), "Tasarruf")   # standart sütunlar da aynı satırlar
    assert [s[0] for s in std[1:]] == beklenen
