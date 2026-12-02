"""Veri girişi (karar 2026-10-04, şema onaylı): fatura birim fiyatı · teklif ticari şartları · sipariş takma ad
açıkları · göç (birebir + idempotent + extra'dan geri kazanım). Veri UYDURMA; ERP dökümü yalnız BAŞLIK adıyla
(başlık müşteri verisi değildir — iç kayıt)."""
import json
import sqlite3

import pytest

from app.services import importer as IM
from app.services.sources.base import Okuma


class _Bellek:
    def __init__(self, h, rows):
        self.h, self.rows = h, rows

    def oku(self, params):
        return Okuma(list(self.h), iter([list(r) for r in self.rows]))


# Canias dökümlerinin BAŞLIKLARI (SUTUNLAR.md §2–§3) — değer yok
GERCEK_TEKLIF = ["Dahili Sipariş No", "Firma Kodu", "Tedarikçi Adı", "RFQ / Teklif İsteği No", "Malzeme Adı", "Fiyat",
                 "Miktar", "Birim", "Para Birimi", "Kur", "Teklif Tarihi", "Teklif Son Tarihi", "Malzeme Kodu",
                 "Tedarikçi VKN", "Yükleme Tipi", "Ödeme Koşulu", "Teslim Günü"]
GERCEK_SIPARIS_ACIK = ["Sipariş Trh.", "Teslim Tarihi", "Fatura Br.Fiyat", "Mal.Merkezi", "Hizmet Verildi mi?", "KDV"]


def _oneri(basliklar, tur):
    m, _s = IM.suggest_mapping_detay(basliklar, tur)
    return {basliklar[i]: k for k, i in m.items() if i is not None}


# ─── Takma ad tanıma (gerçek başlık listesiyle) ─────────────────────────────────────────────────────────────────

def test_teklif_ticari_sart_basliklari_taninir():
    o = _oneri(GERCEK_TEKLIF, "quotes")
    assert o["Yükleme Tipi"] == "yukleme_tipi"
    assert o["Ödeme Koşulu"] == "odeme_kosulu"
    assert o["Teslim Günü"] == "teslim_gunu"
    assert o["Teklif Son Tarihi"] == "gecerlilik_tarihi"
    # eski tanınanlar bozulmadı
    assert o["Teklif Tarihi"] == "quote_date" and o["Fiyat"] == "price" and o["Kur"] == "exchange_rate"


def test_siparis_takma_ad_aciklari():
    o = _oneri(GERCEK_SIPARIS_ACIK + ["Birim Fiyat", "Fatura Tutarı"], "orders")
    assert o["Sipariş Trh."] == "order_date"
    assert o["Mal.Merkezi"] == "masraf_merkezi"
    assert o["Fatura Br.Fiyat"] == "fatura_birim_fiyati"
    assert o["Birim Fiyat"] == "unit_price" and o["Fatura Tutarı"] == "fatura_tutari"
    # yalın "Teslim Tarihi" BİLEREK tanınmaz (gerçekleşen mi söz verilen mi belirsiz) → extra
    assert "Teslim Tarihi" not in o


@pytest.mark.parametrize("baslik", ["Fatura Birim Fiyatı", "Fatura B.Fiyat", "Fat. Birim Fiyat", "Invoice Unit Price"])
def test_fatura_birim_fiyati_esanlamlari(baslik):
    assert _oneri([baslik], "orders") == {baslik: "fatura_birim_fiyati"}


# ─── Yükleme tipi normalleştirme ────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("ham,beklenen", [
    ("Nakliye Dahil", "nakliye_dahil"), ("NAKLİYE HARİÇ", "nakliye_haric"), ("Kendi Aracımız", "kendi_aracimiz"),
    ("Kargo Dahil", "kargo"), ("Kargo Karşı Ödemeli", "kargo_karsi_odemeli"), ("  nakliye dahil ", "nakliye_dahil"),
    ("Uydurma Şart", None), ("", None), (None, None)])
def test_yukleme_tipi_normalle(ham, beklenen):
    assert IM.yukleme_tipi_normalle(ham) == beklenen


TH = ["Dahili Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Fiyat", "Para Birimi", "Yükleme Tipi",
      "Ödeme Koşulu", "Teslim Günü", "Teklif Son Tarihi"]
TM = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "price": 4, "currency": 5,
      "yukleme_tipi": 6, "odeme_kosulu": 7, "teslim_gunu": 8, "gecerlilik_tarihi": 9}
SATIRLAR = [
    ["UT-1", "Z01", "Uyd Ted A", "Uyd Vida", 10.0, "TRY", "Nakliye Dahil", "30 GÜN", 14, "15.02.2026"],
    ["UT-1", "Z01", "Uyd Ted B", "Uyd Vida", 9.0, "TRY", "Nakliye Hariç", "PEŞİN", 0, "2026-02-20"],
    ["UT-1", "Z01", "Uyd Ted C", "Uyd Vida", 9.5, "TRY", "Uydurma Şart", None, None, None],
]


def _teklifler(db_path):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    try:
        return {r["ted"]: dict(r) for r in c.execute(
            "SELECT s.name AS ted, q.yukleme_tipi, q.odeme_kosulu, q.teslim_gunu, q.gecerlilik_tarihi, q.extra "
            "FROM quotes q JOIN suppliers s ON s.id = q.supplier_id")}
    finally:
        c.close()


def test_teklif_ticari_sartlar_yazilir_bilinmeyen_sayilir(admin_client, db_path):
    j = IM.apply_mapping(_Bellek(TH, SATIRLAR), "quotes", TM, mode="merge")
    q = _teklifler(db_path)
    assert (q["Uyd Ted A"]["yukleme_tipi"], q["Uyd Ted A"]["odeme_kosulu"], q["Uyd Ted A"]["teslim_gunu"],
            q["Uyd Ted A"]["gecerlilik_tarihi"]) == ("nakliye_dahil", "30 GÜN", 14, "2026-02-15")
    # "0" teslim günü = bilinmiyor → NULL (0 gün DEĞİL)
    assert (q["Uyd Ted B"]["yukleme_tipi"], q["Uyd Ted B"]["teslim_gunu"]) == ("nakliye_haric", None)
    # tanınmayan yükleme tipi: NULL + ham değer extra'da (sessiz düşme yok)
    assert q["Uyd Ted C"]["yukleme_tipi"] is None
    assert json.loads(q["Uyd Ted C"]["extra"])["yukleme_tipi"] == "Uydurma Şart"
    us = j["quality"]["unknown_status"]
    assert us["fields"] == {"yukleme_tipi": 1, "teslim_gunu": 1}


def test_fatura_birim_fiyati_kaleme_yazilir(admin_client, db_path):
    h = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Miktar", "Birim Fiyat", "Para Birimi",
         "Fatura Br.Fiyat"]
    m = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "quantity": 4, "unit_price": 5,
         "currency": 6, "fatura_birim_fiyati": 7}
    IM.apply_mapping(_Bellek(h, [["UP-1", "Z01", "Uyd Ted A", "Uyd Vida", 2, 10.0, "TRY", 10.5]]), "orders", m)
    c = sqlite3.connect(db_path)
    try:
        assert c.execute("SELECT unit_price, invoice_unit_price FROM order_items").fetchall() == [(10.0, 10.5)]
    finally:
        c.close()


# ─── Göç: birebir + idempotent + extra'dan geri kazanım ────────────────────────────────────────────────────────

YENI = {"order_items": ("invoice_unit_price",), "quotes": ("yukleme_tipi", "odeme_kosulu", "teslim_gunu",
                                                           "gecerlilik_tarihi")}


def _eski_db(db_path):
    """Bugünkü şemadan yeni sütunları düşürerek göç ÖNCESİ veritabanını kurar; eski yüklemenin serbest alanları."""
    from app import database
    database.init_db()
    c = sqlite3.connect(db_path)
    for t, ss in YENI.items():
        for s in ss:
            c.execute(f"ALTER TABLE {t} DROP COLUMN {s}")
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'Z01', 'Uyd Firma');
        INSERT INTO suppliers(id, name) VALUES (1, 'Uyd Ted A'), (2, 'Uyd Ted B');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id) VALUES (1, 'UP-1', 1, 1);
        INSERT INTO field_registry(key, label, entity, source) VALUES
            ('yukleme_tipi', 'Yükleme Tipi', 'quotes', 'serbest'), ('odeme_kosulu', 'Ödeme Koşulu', 'quotes', 'serbest'),
            ('teslim_gunu', 'Teslim Günü', 'quotes', 'serbest'),
            ('teklif_son_tarihi', 'Teklif Son Tarihi', 'quotes', 'serbest'),
            ('proje_x', 'Proje X', 'quotes', 'serbest'),
            ('fatura_br_fiyat', 'Fatura Br.Fiyat', 'order_items', 'serbest');
    """)
    q = "INSERT INTO quotes(id, internal_req_no, company_id, supplier_id, price, currency, extra) VALUES (?,?,1,?,?,?,?)"
    c.execute(q, (1, "UT-1", 1, 10.0, "TRY", json.dumps({"yukleme_tipi": "Nakliye Hariç", "odeme_kosulu": "60 GÜN",
                                                        "teslim_gunu": 7, "teklif_son_tarihi": "2026-03-01",
                                                        "proje_x": "P1"}, ensure_ascii=False)))
    c.execute(q, (2, "UT-1", 2, 11.0, "TRY", json.dumps({"yukleme_tipi": "Uydurma Şart", "teslim_gunu": 0},
                                                       ensure_ascii=False)))
    c.execute(q, (3, "UT-2", 1, 12.0, "USD", None))
    c.execute("INSERT INTO order_items(id, order_id, unit_price, quantity, extra) VALUES (1, 1, 10.0, 2, ?), "
              "(2, 1, 5.0, 1, ?)", (json.dumps({"fatura_br_fiyat": 10.4}), json.dumps({"fatura_br_fiyat": "yok"})))
    c.commit()
    return c


def _satirlar(c, t):
    c.row_factory = sqlite3.Row
    out = {}
    for r in c.execute(f"SELECT * FROM {t} ORDER BY id"):
        out[r["id"]] = {k: r[k] for k in r.keys() if k not in YENI[t] and k != "extra"}
    c.row_factory = None
    return out


def test_goc_birebir_idempotent_geri_kazanim(db_path):
    from app import database
    c = _eski_db(db_path)
    once = {t: _satirlar(c, t) for t in YENI}
    sayim = database.goc_veri_girisi(c)
    c.commit()
    # birebir: yeni sütunlar ve extra DIŞINDA hiçbir değer değişmedi
    assert {t: _satirlar(c, t) for t in YENI} == once
    r = c.execute("SELECT id, yukleme_tipi, odeme_kosulu, teslim_gunu, gecerlilik_tarihi, extra FROM quotes "
                  "ORDER BY id").fetchall()
    assert r[0][:5] == (1, "nakliye_haric", "60 GÜN", 7, "2026-03-01")
    assert json.loads(r[0][5]) == {"proje_x": "P1"}                      # taşınan anahtarlar çıktı, ilgisiz kaldı
    assert r[1][:5] == (2, None, None, None, None)
    assert json.loads(r[1][5]) == {"yukleme_tipi": "Uydurma Şart"}       # tanınmayan değer extra'da KALDI
    assert r[2] == (3, None, None, None, None, None)
    k = c.execute("SELECT id, invoice_unit_price, extra FROM order_items ORDER BY id").fetchall()
    assert k[0] == (1, 10.4, None)
    assert k[1][1] is None and json.loads(k[1][2]) == {"fatura_br_fiyat": "yok"}
    beklenen = {"order_items": {"invoice_unit_price": {"tasinan": 1, "bilinmiyor": 0, "ayristirilamadi": 1}},
                "quotes": {"yukleme_tipi": {"tasinan": 1, "bilinmiyor": 0, "ayristirilamadi": 1},
                           "odeme_kosulu": {"tasinan": 1, "bilinmiyor": 0, "ayristirilamadi": 0},
                           "teslim_gunu": {"tasinan": 1, "bilinmiyor": 1, "ayristirilamadi": 0},
                           "gecerlilik_tarihi": {"tasinan": 1, "bilinmiyor": 0, "ayristirilamadi": 0}}}
    assert sayim == beklenen
    assert json.loads(c.execute("SELECT value FROM settings WHERE key='goc_veri_girisi'").fetchone()[0]) == beklenen
    # idempotent: ikinci koşu hiçbir şey yapmaz (tam _migrate de yeni sütunlara/extra'ya dokunmaz; başka göçlerin
    # anahtar tamamlaması bu testin konusu değil)
    def durum():
        return ([tuple(x) for x in c.execute("SELECT * FROM quotes ORDER BY id")],
                [tuple(x) for x in c.execute("SELECT id, invoice_unit_price, extra FROM order_items ORDER BY id")],
                [tuple(x) for x in c.execute("SELECT id, yukleme_tipi, odeme_kosulu, teslim_gunu, gecerlilik_tarihi, "
                                             "extra FROM quotes ORDER BY id")])
    once2 = durum()
    assert database.goc_veri_girisi(c) is None
    assert durum() == once2
    database._migrate(c)
    assert durum()[1:] == once2[1:]
    c.close()


def test_goc_bos_veritabaninda_sayim_yazmaz(db_path):
    from app import database
    database.init_db()
    c = sqlite3.connect(db_path)
    try:
        cols = {r[1] for r in c.execute("PRAGMA table_info(quotes)")}
        assert set(YENI["quotes"]) <= cols
        assert "invoice_unit_price" in {r[1] for r in c.execute("PRAGMA table_info(order_items)")}
        assert c.execute("SELECT 1 FROM settings WHERE key='goc_veri_girisi'").fetchone() is None
    finally:
        c.close()


# ─── Fatura birim fiyat farkı (eşik sınırı) ─────────────────────────────────────────────────────────────────────

def _k(sip, fat, miktar=10, iptal=False, cur="TRY", kur=1.0):
    # Tur 47 B: fatura miktarı = gelen miktar (received_qty) — TL etkisi fark × gelen; teslim tamam (OK)
    return {"unit_price": sip, "invoice_unit_price": fat, "quantity": miktar, "kur": kur, "cur": cur,
            "line_status": "iptal" if iptal else None, "invoice_amount": None, "amount_excl_tax": sip * miktar,
            "invoice_status": None, "received_qty": miktar, "delivery_status": "OK",
            "stock_entry_date": "2026-01-10"}    # Tur 47 A: açık tanımı stok girişine bakar (teslim edildi)


def test_fatura_birim_fiyat_farki_esik_siniri():
    from app.services.analytics import icgoru as I
    bf = I.fatura_farki_ozeti([_k(100.0, 101.0), _k(100.0, 98.0), _k(100.0, 101.5), _k(50.0, None),
                               _k(0.0, 5.0), _k(100.0, 200.0, iptal=True)], 1.0)["birim_fiyat"]
    # %1 tam sınır fark DEĞİL (aşarsa fark) · %2 eksik fark · %1,5 fazla fark
    assert (bf["karsilastirilan"], bf["farkli"], bf["fazla_kalem"], bf["eksik_kalem"]) == (3, 2, 1, 1)
    assert bf["fazla_try"] == pytest.approx(15.0) and bf["eksik_try"] == pytest.approx(20.0)
    assert bf["haric"] == {"fatura_birim_fiyati_yok": 1, "birim_fiyat_yok": 1, "iptal": 1}
    assert I.fatura_farki_ozeti([_k(100.0, 101.5)], 2.0)["birim_fiyat"]["farkli"] == 0     # eşik Ayarlar'dan
    yok = I.fatura_farki_ozeti([_k(100.0, None)])["birim_fiyat"]
    assert yok["veri_yok"] and yok["eksik_sutun"] == "Fatura Birim Fiyatı" and yok["farkli"] == 0


# ─── Nakliye kalemi tanımı + ayrı nakliye + analiz + teklif karşılaştırma ───────────────────────────────────────

NAKLIYE_KURALI = {"kurallar": [{"tur": "kod", "deger": "*-HZM-403"}]}
SIZINTI = "777777"
YASAK_HUKUM = {"dahil", "nakliye_dahil", "nakliye dahil"}


def _degerler(x):
    if isinstance(x, dict):
        for v in x.values():
            yield from _degerler(v)
    elif isinstance(x, list):
        for v in x:
            yield from _degerler(v)
    else:
        yield x


@pytest.fixture
def nakliyeli(admin_client, db_path):
    from app.services.kimlik import numara_anahtari as na
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'Z01', 'Uyd Firma A'), (2, 'Z02', 'Uyd Firma B');
        INSERT INTO suppliers(id, name) VALUES (1, 'Uyd Ted Bir'), (2, 'Uyd Ted Iki'), (3, 'Uyd Ted Uc');
        INSERT INTO products(id, code, name) VALUES (1, 'UV-1', 'Uyd Vida'), (2, 'Z01GDR-HZM-403', 'Uyd Nakliye Gideri'),
                                                    (3, 'Z02GDR-HZM-403', 'Uyd Nakliye Gideri');
    """)
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
          "internal_req_no, internal_req_key) VALUES (?,?,?,?,?,'TRY',1.0,?,?)")
    oi = "INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) VALUES (?,?,?,?,?)"
    for r in [(1, "UP-1", 1, 1, "2026-01-10", "T-1"), (2, "UP-2", 1, 1, "2026-01-15", None),
              (3, "UP-3", 1, 1, "2026-03-30", None), (4, "UP-4", 1, 2, "2026-01-10", None),
              (5, "UP-5", 2, 3, "2026-01-12", None)]:
        c.execute(po, r + (na(r[5]),))
    for r in [(1, 1, 10, 100.0, 1000.0), (1, 2, 1, 50.0, 50.0), (2, 2, 1, 30.0, 30.0), (3, 2, 1, 40.0, 40.0),
              (4, 1, 5, 100.0, 500.0), (5, 1, 1, 777777.77, 777777.77), (5, 3, 1, 777777.77, 777777.77)]:
        c.execute(oi, r)
    q = ("INSERT INTO quotes(id, internal_req_no, internal_req_key, supplier_id, company_id, product_id, price, quantity, "
         "currency, quote_date, yukleme_tipi, odeme_kosulu, teslim_gunu) VALUES (?,?,?,?,1,1,?,10,'TRY','2026-01-05',?,?,?)")
    c.execute(q, (1, "T-1", na("T-1"), 1, 100.0, "nakliye_haric", "30 GÜN", 7))
    c.execute(q, (2, "T-1", na("T-1"), 2, 95.0, "nakliye_dahil", "30 GÜN", None))
    c.commit()
    c.close()
    return admin_client


def _kural(c, govde=NAKLIYE_KURALI):
    r = c.put("/api/settings/nakliye/kural", json=govde)
    assert r.status_code == 200, r.text
    return r.json()


def test_nakliye_kurali_bosken_hicbir_sey_nakliye_sayilmaz(nakliyeli, db_path):
    from app.database import get_db
    from app.services.analytics import nakliye as N
    d = nakliyeli.get("/api/orders/1").json()["nakliye"]
    assert d["kural_tanimli"] is False and d["ayri_nakliye"] == {"yok": "dahil olabilir, bilinmiyor"}
    a = nakliyeli.get("/api/analytics/nakliye").json()
    assert a["kural_tanimli"] is False and a["veri_yok"] is True and a["toplam"] is None
    conn = get_db()
    try:
        assert N.nakliye_kalemi_sql(conn) == ("(0)", [])
    finally:
        conn.close()


def test_ayri_nakliye_ayni_siparis_ve_pencere_dahil_demez(nakliyeli):
    assert _kural(nakliyeli)["kurallar"] == NAKLIYE_KURALI["kurallar"]
    d = nakliyeli.get("/api/orders/1").json()["nakliye"]
    an = d["ayri_nakliye"]
    # KAPI kararı 1 (Mesaj 29): aynı sipariş 50 KESİN; aynı tedarikçinin yalnız-nakliye siparişi ±15 gün (UP-2) 30
    # yalnız OLASI — toplama girmez; UP-3 pencere dışı
    assert an["var"] is True and an["tutar_try"] == 50.0 and an["kalem"] == 1
    assert [(x["order_no"], x["bag"]) for x in an["kaynak"]] == [("UP-1", "ayni_siparis")]
    assert [(x["order_no"], x["bag"]) for x in d["olasi"]["kaynak"]] == [("UP-2", "pencere")]
    assert d["olasi"]["tutar_try"] == 30.0
    assert d["mal"]["tutar_try"] == 1000.0 and d["nakliye_mal_orani_pct"] == 5.0
    yok = nakliyeli.get("/api/orders/4").json()["nakliye"]["ayri_nakliye"]
    assert yok == {"yok": "dahil olabilir, bilinmiyor"}
    for x in (d, yok):                    # "dahil" ASLA hüküm olarak söylenmez
        assert not YASAK_HUKUM & {v for v in _degerler(x) if isinstance(v, str)}


def test_nakliye_analizi_ve_firma_kapsami_disi_sayi_sizmaz(nakliyeli):
    from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil
    _kural(nakliyeli)
    a = nakliyeli.get("/api/analytics/nakliye").json()
    assert a["toplam"]["nakliye_try"] == pytest.approx(120 + 777777.77)
    ted = {x["tedarikci"]: x for x in a["tedarikci"]}
    # m29c: tüm nakliye 120 (kesin 50 + olası 30 + bağlanamayan 40); malın yüzdesi yalnız kesinden (KAPI kararı 1)
    assert ted["Uyd Ted Bir"]["nakliye_try"] == 120.0 and ted["Uyd Ted Bir"]["oran_pct"] == 5.0
    assert a["ayri_nakliyesiz_tedarikci"]["sayi"] == 1
    assert a["ayri_nakliyesiz_tedarikci"]["ilk"][0]["ayri_nakliye"] == {"yok": "dahil olabilir, bilinmiyor"}
    assert (a["toplam"]["siparis_yalniz_nakliye"], a["toplam"]["siparis_karma"]) == (2, 2)
    pid = _profil(nakliyeli, "P Nakliye A", [1])
    _kullanici(nakliyeli, "uyd_nakliye_a", pid)
    c = _istemci("uyd_nakliye_a")
    ra = c.get("/api/analytics/nakliye")
    assert ra.status_code == 200 and SIZINTI not in ra.text
    assert ra.json()["toplam"]["nakliye_try"] == 120.0
    assert c.get("/api/analytics/nakliye", params={"company_id": 2}).status_code == 403
    for yol in ("/api/orders/1", "/api/orders/1/teklif-karsilastirma"):
        r = c.get(yol)
        assert r.status_code == 200 and SIZINTI not in r.text, yol
    assert c.get("/api/orders/5").status_code == 404
    assert c.get("/api/settings/nakliye/oneri").status_code == 403


def test_nakliye_kural_dogrulama_ve_oneri(nakliyeli):
    assert nakliyeli.put("/api/settings/nakliye/kural", json={"kurallar": [{"tur": "x", "deger": "a"}]}).status_code == 400
    assert nakliyeli.put("/api/settings/nakliye/kural", json={"kurallar": [{"tur": "ad", "deger": " "}]}).status_code == 400
    o = nakliyeli.get("/api/settings/nakliye/oneri").json()
    assert {"tur": "kod", "deger": "*-HZM-403", "kalem": 4, "ornek": "Z01GDR-HZM-403"} in o["oneriler"]
    assert o["oneriler"][0] == {"tur": "ad", "deger": "Uyd Nakliye Gideri", "kalem": 4}
    assert o["mevcut"] == []                                        # öneri kendiliğinden kural OLMAZ


def test_teklif_karsilastirma_ticari_sartlar_toplam_maliyet(nakliyeli):
    _kural(nakliyeli)
    e = nakliyeli.get("/api/orders/1/teklif-karsilastirma").json()
    s = {x["tedarikci"]: x for x in e["sutunlar"]}
    sec, ucuz = s["Uyd Ted Bir"], s["Uyd Ted Iki"]
    assert sec["ticari_sartlar"] == {"yukleme_tipi": "nakliye_haric", "odeme_kosulu": "30 GÜN", "teslim_gunu": 7,
                                     "gecerlilik_tarihi": None}
    # seçilen nakliye hariç: bedel siparişin KESİN ayrı nakliye kaleminden (50; olası UP-2 toplama girmez) → 1000 + 50
    assert (sec["toplam_tl"], sec["nakliye_bedeli"], sec["toplam_maliyet"]) == (1000.0, 50.0, 1050.0)
    assert ucuz["toplam_maliyet"] == 950.0 and ucuz["secilene_gore"] == -50.0
    assert ucuz["secilene_gore_toplam_maliyet"] == -100.0
    assert ucuz["sart_farki"] == ("fark ticari şarttan olabilir: nakliye dahil (seçilen: nakliye hariç); "
                                  "teslim günü bilinmiyor")


def test_teklif_grubu_en_ucuz_secilmedi_sart_farki_iki_sayi(nakliyeli, db_path):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE quotes SET yukleme_tipi = CASE id WHEN 1 THEN 'nakliye_dahil' ELSE 'nakliye_haric' END")
    c.commit()
    c.close()
    g = nakliyeli.get("/api/quotes/comparisons").json()["data"]
    key = next(x["key"] for x in g if x["internal_req_no"] == "T-1")
    d = nakliyeli.get(f"/api/quotes/comparisons/{key}").json()
    gr = d["group"]
    assert gr["winner_is_cheapest"] is False and gr["overpaid"] == 50.0
    assert gr["fiyat_farki"] == 50.0 and gr["toplam_maliyet_farki"] is None
    assert gr["sart_farki"] == ("fark ticari şarttan olabilir: nakliye hariç (seçilen: nakliye dahil); "
                                "teslim günü bilinmiyor")
    assert "bedeli bilinmiyor" in gr["toplam_maliyet_notu"]
    assert {q["supplier_name"]: q["ticari_sartlar"]["yukleme_tipi"] for q in d["quotes"]} == {
        "Uyd Ted Bir": "nakliye_dahil", "Uyd Ted Iki": "nakliye_haric"}


def test_pencere_baska_firmanin_nakliyesini_baglamaz(nakliyeli, db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) "
              "VALUES (6, 'UP-6', 2, 1, '2026-01-11', 'TRY', 1.0)")
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) "
              "VALUES (6, 3, 1, 777777.77, 777777.77)")
    c.commit()
    c.close()
    _kural(nakliyeli)
    d = nakliyeli.get("/api/orders/1").json()["nakliye"]      # yönetici her şeyi görür
    assert d["ayri_nakliye"]["tutar_try"] == 50.0 and [x["order_no"] for x in d["ayri_nakliye"]["kaynak"]] == ["UP-1"]
    assert [x["order_no"] for x in d["olasi"]["kaynak"]] == ["UP-2"]


def test_secilmeyen_nakliye_haric_teklifte_toplam_maliyet_bilinmiyor(nakliyeli, db_path):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE quotes SET yukleme_tipi = CASE id WHEN 1 THEN 'nakliye_dahil' ELSE 'nakliye_haric' END")
    c.commit()
    c.close()
    _kural(nakliyeli)
    s = {x["tedarikci"]: x for x in nakliyeli.get("/api/orders/1/teklif-karsilastirma").json()["sutunlar"]}
    sec, ucuz = s["Uyd Ted Bir"], s["Uyd Ted Iki"]
    assert sec["toplam_maliyet"] == 1000.0 and sec["nakliye_bedeli"] is None
    # seçilmeyen nakliye hariç teklifin bedeli bilinmez: toplam maliyet yok ama fiyat farkı KAYBOLMAZ
    assert ucuz["toplam_maliyet"] is None and ucuz["toplam_maliyet_notu"] == "nakliye hariç · bedeli bilinmiyor"
    assert ucuz["secilene_gore"] == -50.0 and ucuz["secilene_gore_toplam_maliyet"] is None


# ─── Denetim düzeltmeleri (DENETIM-VERI-GIRISI B1–B6 + şüpheler, KAPI 2026-10-04) ──────────────────────────────

SART = ("yukleme_tipi", "odeme_kosulu", "teslim_gunu", "gecerlilik_tarihi")


def _sart(q, ted):
    return tuple(q[ted][a] for a in SART)


def test_b1_birlestirmede_eslenmemis_ticari_sartlar_korunur(admin_client, db_path):
    IM.apply_mapping(_Bellek(TH, SATIRLAR), "quotes", TM, mode="merge")
    cekirdek = {k: v for k, v in TM.items() if k not in SART}
    # aynı gruplar ticari şart sütunları OLMADAN yeniden yüklenir (eski şablon / başka döküm) → mevcut değer KORUNUR
    IM.apply_mapping(_Bellek(TH[:6], [r[:6] for r in SATIRLAR]), "quotes", cekirdek, mode="merge")
    q = _teklifler(db_path)
    assert _sart(q, "Uyd Ted A") == ("nakliye_dahil", "30 GÜN", 14, "2026-02-15")
    assert _sart(q, "Uyd Ted B") == ("nakliye_haric", "PEŞİN", None, "2026-02-20")
    # sütun EŞLENMİŞ ama hücre boş: dosyadaki boş yazılır (T12F kuralı — eşlenmiş alan dosyanın değerini alır)
    IM.apply_mapping(_Bellek(TH, [r[:6] + [None] * 4 for r in SATIRLAR]), "quotes", TM, mode="merge")
    assert _sart(_teklifler(db_path), "Uyd Ted A") == (None, None, None, None)


def _teklif_ekle(db_path, satirlar, kalem=False):
    """satirlar: (id, tedarikçi, ürün, fiyat, yükleme tipi[, tarih, ödeme koşulu]) — T-1 talebine, firma 1."""
    from app.services.kimlik import numara_anahtari as na
    c = sqlite3.connect(db_path)
    if kalem:
        c.execute("INSERT INTO products(id, code, name) VALUES (4, 'US-1', 'Uyd Somun')")
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) "
                  "VALUES (1, 4, 10, 10.0, 100.0)")
    for r in satirlar:
        qid, sid, pid, fiyat, yt = r[:5]
        tarih = r[5] if len(r) > 5 else "2026-01-05"
        odeme = r[6] if len(r) > 6 else None
        c.execute("INSERT INTO quotes(id, internal_req_no, internal_req_key, supplier_id, company_id, product_id, price, "
                  "quantity, currency, quote_date, yukleme_tipi, odeme_kosulu) VALUES (?,?,?,?,1,?,?,10,'TRY',?,?,?)",
                  (qid, "T-1", na("T-1"), sid, pid, fiyat, tarih, yt, odeme))
    c.commit()
    c.close()


def _sutunlar(c):
    return {x["tedarikci"]: x for x in c.get("/api/orders/1/teklif-karsilastirma").json()["sutunlar"]}


def test_b2_karisik_ya_da_bos_yukleme_tipi_nakliye_dahil_sayilmaz(nakliyeli, db_path):
    _teklif_ekle(db_path, [(3, 2, 4, 9.0, None)], kalem=True)      # İki: vida nakliye dahil, somun yükleme tipi BOŞ
    ucuz = _sutunlar(nakliyeli)["Uyd Ted Iki"]
    assert ucuz["toplam_tl"] == 1040.0
    assert ucuz["toplam_maliyet"] is None and ucuz["toplam_maliyet_notu"] == "kalemlerin nakliye bilgisi farklı/eksik"
    assert ucuz["ticari_sartlar"]["yukleme_tipi"] is None and "yukleme_tipi" in ucuz["ticari_sart_karisik"]
    assert "yükleme tipi bilinmiyor" in ucuz["sart_farki"]


def test_b3_toplam_maliyet_farki_yalniz_ayni_kalem_kumesinde(nakliyeli, db_path):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE quotes SET yukleme_tipi = 'nakliye_dahil'")
    c.commit()
    c.close()
    _teklif_ekle(db_path, [(3, 1, 4, 10.0, "nakliye_dahil")], kalem=True)   # seçilen 2 kalem, rakip 1 kalem
    s = _sutunlar(nakliyeli)
    sec, ucuz = s["Uyd Ted Bir"], s["Uyd Ted Iki"]
    assert (sec["toplam_maliyet"], ucuz["toplam_maliyet"]) == (1100.0, 950.0)
    assert ucuz["secilene_gore"] == -50.0 and ucuz["secilene_gore_kalem"] == 1
    assert ucuz["secilene_gore_toplam_maliyet"] is None
    assert "kalem" in ucuz["secilene_gore_toplam_maliyet_notu"]


def test_b4_teklifteki_nakliye_kalemi_ayri_nakliyeyle_cift_sayilmaz(nakliyeli, db_path):
    _kural(nakliyeli)
    _teklif_ekle(db_path, [(3, 1, 2, 50.0, None)])          # seçilen tedarikçi siparişteki NAKLİYE kalemine de teklif
    s = _sutunlar(nakliyeli)
    sec, ucuz = s["Uyd Ted Bir"], s["Uyd Ted Iki"]
    assert sec["toplam_tl"] == 1050.0
    assert (sec["nakliye_bedeli"], sec["toplam_maliyet"]) == (50.0, 1050.0)          # 1130 DEĞİL
    assert sec["toplam_maliyet_notu"] == "nakliye bedeli teklifteki nakliye kaleminden"
    assert sec["ticari_sartlar"]["yukleme_tipi"] == "nakliye_haric"                  # nakliye kaleminin boşu karıştırmaz
    assert ucuz["secilene_gore"] == -50.0 and ucuz["secilene_gore_toplam_maliyet"] == -100.0


def test_b5_birim_fiyat_farki_kendi_esigini_kullanir():
    from app.services.analytics import icgoru as I
    # Tur 89: +%200 (×3) artık K=2 bandı dışı (birim/tutar uyumsuz) — küçük fiyat örneği bant içi +%50 (×1,5) ile sınanır
    bf = I.fatura_farki_ozeti([_k(0.004, 0.006), _k(0.5, 0.509), _k(0.5, 0.505)], 1.0)["birim_fiyat"]
    # küçük fiyatta oran doğru: +%50 ve +%1,8 fark · tam %1 sınır fark DEĞİL
    assert (bf["karsilastirilan"], bf["farkli"], bf["fazla_kalem"]) == (3, 2, 2)
    uy = I.fatura_farki_ozeti([_k(0.004, 0.012)], 1.0)["birim_fiyat"]       # eski +%200 örneği: ayrı sayılır, farka girmez
    assert (uy["karsilastirilan"], uy["farkli"], uy["supheli"]) == (0, 0, 1)
    assert I.fatura_farki_ozeti([_k(100.0, 100.3)], 0.2)["birim_fiyat"]["farkli"] == 1    # gizli %0,5 taban yok


def test_fatura_birim_tl_sinifi_kurla_kiyaslanir_supheli_ayri():
    from app.services.analytics import icgoru as I
    # Tur 47 E (KAPI fatura fiyat sınıfı): USD sipariş (kur 30), fatura birim fiyatı TL yazılmış (10 USD ≈ 301 TL) →
    # 'tl' sınıfı: fbr ÷ kur ile kıyaslanır (%0,33 < %1 eşik → fark yok). 10 USD → 10,5 USD 'ayni' sınıfı, %5 fark.
    # TL fiyat 10 → 200 (oran 20) 'supheli': karşılaştırılmaz, toplama girmez, ayrı sayılır.
    bf = I.fatura_farki_ozeti([_k(10.0, 301.0, cur="USD", kur=30.0), _k(10.0, 10.5, cur="USD", kur=30.0),
                               _k(10.0, 200.0)], 1.0)["birim_fiyat"]
    assert (bf["karsilastirilan"], bf["farkli"], bf["tl_sinifi"], bf["supheli"]) == (2, 1, 1, 1)
    assert bf["haric"] == {"supheli": 1}
    assert bf["fazla_try"] == 0.5 * 10 * 30.0          # yalnız 'ayni' kalemin farkı; şüpheli 1.900 TL toplama girmedi


def test_b6_goc_oncesi_yedekten_geri_donuste_extra_geri_kazanilir(admin_client, db_path):
    from app.services import backup as B
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'Z01', 'Uyd Firma');
        INSERT INTO suppliers(id, name) VALUES (1, 'Uyd Ted A');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id) VALUES (1, 'UP-1', 1, 1);
        INSERT INTO field_registry(key, label, entity, source) VALUES
            ('yukleme_tipi', 'Yükleme Tipi', 'quotes', 'serbest'),
            ('fatura_br_fiyat', 'Fatura Br.Fiyat', 'order_items', 'serbest');
    """)
    c.execute("INSERT INTO quotes(id, internal_req_no, company_id, supplier_id, price, currency, extra) "
              "VALUES (1, 'UT-1', 1, 1, 10.0, 'TRY', ?)",
              (json.dumps({"yukleme_tipi": "Nakliye Hariç"}, ensure_ascii=False),))
    c.execute("INSERT INTO order_items(id, order_id, unit_price, quantity, extra) VALUES (1, 1, 10.0, 2, ?)",
              (json.dumps({"fatura_br_fiyat": 10.4}),))
    c.commit()
    c.close()
    admin_client.post("/api/settings/backups")
    name = B.list_backups()[0]["name"]
    y = sqlite3.connect(B.resolve_backup(name))       # yedeği göç ÖNCESİ şemaya indir (yeni sütunlar yok)
    for t, ss in YENI.items():
        for s in ss:
            y.execute(f"ALTER TABLE {t} DROP COLUMN {s}")
    y.commit()
    y.close()
    r = admin_client.post(f"/api/settings/backups/{name}/restore")
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db_path)
    try:
        assert c.execute("SELECT yukleme_tipi, extra FROM quotes").fetchall() == [("nakliye_haric", None)]
        assert c.execute("SELECT invoice_unit_price, extra FROM order_items").fetchall() == [(10.4, None)]
    finally:
        c.close()


def test_kargo_karsi_odemeli_ayri_ve_odeme_kosulu_turkce_katlanir():
    from app.services.analytics import nakliye as N
    assert "kargo_karsi_odemeli" in IM.YUKLEME_TIPLERI
    assert N.sart_farki({"yukleme_tipi": "kargo_karsi_odemeli"}, {"yukleme_tipi": "kargo"}) == (
        "fark ticari şarttan olabilir: kargo karşı ödemeli (seçilen: kargo)")
    ayni = {"yukleme_tipi": "kargo", "teslim_gunu": 5}
    assert N.sart_farki({**ayni, "odeme_kosulu": "peşin"}, {**ayni, "odeme_kosulu": "PEŞİN"}) is None
    assert N.sart_farki({**ayni, "odeme_kosulu": "30 gün"}, {**ayni, "odeme_kosulu": "30 GÜN "}) is None


def test_esit_en_ucuz_fiyatta_karsilastirma_teklifi_en_yeni(nakliyeli, db_path):
    # İki tedarikçi aynı en ucuz fiyat: Iki (05.01, nakliye dahil) · Uc (08.01, kargo) → en YENİ tarihli (Uc) esas
    _teklif_ekle(db_path, [(3, 3, 1, 95.0, "kargo", "2026-01-08", "30 GÜN")])
    g = nakliyeli.get("/api/quotes/comparisons").json()["data"]
    key = next(x["key"] for x in g if x["internal_req_no"] == "T-1")
    gr = nakliyeli.get(f"/api/quotes/comparisons/{key}").json()["group"]
    assert gr["sart_farki"].startswith("fark ticari şarttan olabilir: kargo (seçilen: nakliye hariç)")


def test_pencere_nakliye_siparisi_tek_siparise_baglanir(nakliyeli, db_path):
    c = sqlite3.connect(db_path)
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) "
          "VALUES (?, ?, 1, 1, ?, 'TRY', 1.0)")
    c.execute(po, (7, "UP-7", "2026-01-16"))
    c.execute(po, (8, "UP-8", "2026-01-14"))
    for o in (7, 8):
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) "
                  "VALUES (?, 1, 1, 100.0, 100.0)", (o,))
    c.commit()
    c.close()
    _kural(nakliyeli)

    def an(o):
        return nakliyeli.get(f"/api/orders/{o}").json()["nakliye"]
    # UP-2 (15.01, yalnız nakliye): UP-1 5 gün, UP-7 ve UP-8 1 gün → eşitlikte sipariş no → yalnız UP-7 (OLASI bağ)
    a1 = an(1)
    assert a1["ayri_nakliye"]["tutar_try"] == 50.0 and [x["order_no"] for x in a1["ayri_nakliye"]["kaynak"]] == ["UP-1"]
    assert a1["olasi"] is None
    a7 = an(7)
    assert a7["ayri_nakliye"] == {"yok": "dahil olabilir, bilinmiyor"} and a7["durum"] == "olasi"
    assert a7["olasi"]["tutar_try"] == 30.0
    assert [(x["order_no"], x["bag"]) for x in a7["olasi"]["kaynak"]] == [("UP-2", "pencere")]
    a8 = an(8)
    assert a8["ayri_nakliye"] == {"yok": "dahil olabilir, bilinmiyor"} and a8["olasi"] is None
