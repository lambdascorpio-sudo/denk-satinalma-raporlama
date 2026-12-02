"""Tur 81-B (karar 2026-11-05): tedarikçinin kendi teklifi rakip sayılmaz.

Rakip = kazanan ya da sipariş tedarikçisinden FARKLI tedarikçi (kimlik, yoksa VKN). Fazla ödenen = max(0, seçilen − rakip
en ucuzu) × miktar; seçilen ≤ rakip en ucuzu ise 0 ve "en ucuz seçildi"; karşılaştırılabilir rakip yoksa null, 0 gösterilmez.
"En ucuz" sütunu, yayılım ve medyan tüm tekliflerin gerçek verisidir, değişmez. Tedarikçi kimliği hiç bilinmiyorsa eski
davranış. Beklenen sayılar elle hesaplı (koddan türetilmez); veri ve adlar uydurma."""
import io
import sqlite3

import openpyxl
import pytest

from app.services.analytics import icgoru as I
from app.services.analytics.tasarruf import rakip_teklifler

VKN_A, VKN_B = "1000000000", "2000000002"


def _vkn9():
    """Geçerli VKN; "0X" ve "X" aynı kimlik (Excel baştaki sıfırı düşürür). suppliers.vkn UNIQUE: aynı VKN'li iki kayıt yalnız böyle olur."""
    from app.services.kimlik import vkn_gecerli_mi
    return next(str(n) for n in range(100000001, 100100000) if vkn_gecerli_mi("0" + str(n)))


TEDARIKCI = {1: "Kestane Ambalaj", 2: "Poyraz Kimya", 3: "Zeytin Metal", 4: "Lacivert Lojistik", 5: "Kestane Ambalaj Sanayi"}
TEKLIF_TARIHI, SIPARIS_TARIHI = "2025-02-20", "2025-03-10"


def _g(teklifler, ted, fiyat, miktar, talep="T81", urun=10, pb="TRY"):
    """Bir teklif grubu + siparişi. teklifler: [(tedarikçi, fiyat)], [(tedarikçi, fiyat, para birimi)] ya da
    [(tedarikçi, fiyat, para birimi, birim)]."""
    return {"teklifler": teklifler, "ted": ted, "fiyat": fiyat, "miktar": miktar, "talep": talep, "urun": urun, "pb": pb}


def _kur(db_path, *gruplar, vkn=None):
    from app.database import anahtar_tamamla
    vkn = vkn or {}
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Uydurma Firma')")
    c.executemany("INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (?, ?, ?, ?)",
                  [(i, ad, vkn.get(i), f"T{i}") for i, ad in TEDARIKCI.items()])
    for oid, g in enumerate(gruplar, start=1):
        c.execute("INSERT OR IGNORE INTO products(id, code, name, unit) VALUES (?, ?, ?, 'AD')",
                  (g["urun"], f"U-{g['urun']}", f"Urun {g['urun']}"))
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, "
                  "currency, exchange_rate, source, internal_req_no) VALUES (?, ?, 1, ?, ?, ?, 'PO001', ?, 1.0, 'SA', ?)",
                  (oid, f"S-{oid}", g["ted"], SIPARIS_TARIHI, SIPARIS_TARIHI, g["pb"], g["talep"]))
        c.execute("INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, currency, "
                  "internal_req_no) VALUES (?, ?, ?, ?, 'AD', ?, ?, ?, ?)",
                  (oid, oid, g["urun"], g["miktar"], g["fiyat"], g["fiyat"] * g["miktar"], g["pb"], g["talep"]))
        for t in g["teklifler"]:
            c.execute("INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, "
                      "currency, quote_date) VALUES (?, ?, ?, 1, ?, ?, ?, ?, ?, ?)",
                      (f"R-{g['talep']}", g["talep"], t[0], g["urun"], t[1], g["miktar"], t[3] if len(t) > 3 else "AD",
                       t[2] if len(t) > 2 else g["pb"], TEKLIF_TARIHI))
    anahtar_tamamla(c)
    c.commit()
    c.close()
    I.onbellek_temizle()


def _grup(client, talep="T81"):
    r = client.get("/api/quotes/comparisons", params={"page_size": 500})
    assert r.status_code == 200, r.text
    return next(g for g in r.json()["data"] if g["internal_req_no"] == talep)


def _tasarruf(client, urun=10):
    r = client.get("/api/quotes/savings", params={"product_id": urun})
    assert r.status_code == 200, r.text
    return r.json()


def _bulgu_satirlari(client):
    v = client.get("/api/bulgular/").json()
    b = next(x for x in v["items"] if x["kural"] == "en-ucuz-teklif")
    return (b.get("kanit") or {}).get("satirlar") or []


def _icgoru(iid=1):
    from app.database import get_db
    conn = get_db()
    try:
        return next(r for r in I.kalem(conn, iid)["items"] if r["key"] == "teklif")
    finally:
        conn.close()


def _excel(client):
    r = client.get("/api/export/quotes.xlsx")
    assert r.status_code == 200, r.text
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    satirlar = list(wb["Teklifler"].iter_rows(values_only=True))
    ac = {s[0]: s[1] for s in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True)} if "Açıklamalar" in wb.sheetnames else {}
    bas = [ac.get(h, h) for h in satirlar[0]]
    return dict(zip(bas, satirlar[1]))


# ─── Ekran senaryosu: kazananın kendi en ucuzu var, rakipler pahalı ──────────────────────────────────────────────
@pytest.fixture
def ekran(admin_client, db_path):
    _kur(db_path, _g([(1, 29.5), (1, 30.39), (1, 30.39), (2, 32.3), (3, 36)], 1, 30.39, 1000))
    return admin_client


def test_ekran_grup_fazla_odenen_sifir_en_ucuz_degismez(ekran):
    g = _grup(ekran)
    assert g["overpaid_status"] == "computed"
    assert g["overpaid"] == 0 and g["winner_is_cheapest"] is True
    assert g["rakip_en_ucuz"] == 32.3
    # gerçek teklif verisi değişmez: En ucuz kazananın kendi 29,5'i; medyan tedarikçi başına (29,5 · 32,3 · 36) = 32,3
    assert g["min_price"] == 29.5 and g["median_price"] == 32.3 and g["max_price"] == 36
    assert g["spread_pct"] == 22.03 and g["supplier_count"] == 3     # (36 − 29,5) / 29,5 = %22,03
    assert g["winner"]["quote_price"] == 30.39
    d = ekran.get(f"/api/quotes/comparisons/{g['key']}").json()
    assert d["group"]["overpaid"] == 0 and d["group"]["rakip_en_ucuz"] == 32.3
    assert [q["price"] for q in d["quotes"] if q["is_lowest"]] == [29.5]


def test_ekran_tasarruf_kalemi_sifir_kiyas_rakipten(ekran):
    ts = _tasarruf(ekran)
    k = ts["items"][0]
    assert k["saving"] == 0 and k["min_quote_price"] == 32.3 and k["min_quote_supplier_id"] == 2
    assert k["actual_amount"] == 30390 and k["cheapest_amount"] == 32300     # 30,39 × 1000 · 32,3 × 1000
    assert k["candidate_quotes"] == 5 and k["median_quote_price"] == 30.39   # tüm adaylar: 29,5 · 30,39 · 30,39 · 32,3 · 36
    assert ts["basis"]["already_at_or_below_min"] == 1 and ts["basis"]["rakipsiz_kalem"] == 0
    assert ts["data"][0]["saving"] == 0 and ts["data"][0]["min_quote_price"] == 32.3


def test_ekran_bulgu_satiri_yok(ekran):
    assert _bulgu_satirlari(ekran) == []


def test_ekran_kalem_icgorusu_rakip_metni(ekran):
    t = _icgoru()
    assert t["status"] == "hesaplandi" and t["tone"] == "iyi" and t["impact_try"] is None
    assert "Rakiplerin en ucuzundan" in t["sentence"] and "32,3" in t["sentence"]
    assert t["basis"]["en_ucuz_fiyat"] == 29.5 and t["basis"]["rakip_en_ucuz"] == 32.3


def test_ekran_excel_rakip_sutunu(ekran):
    s = _excel(ekran)
    assert s["Rakip En Düşük"] == 32.3 and s["Fazla Ödenen"] == 0


# ─── Rakip gerçekten ucuz: fark rakibe göre, kendi ucuz teklifine göre değil ──────────────────────────────────────
@pytest.fixture
def rakip_ucuz(admin_client, db_path):
    _kur(db_path, _g([(1, 9), (1, 12), (2, 10)], 1, 12, 5))
    return admin_client


def test_rakip_ucuz_fazla_odenen_rakibe_gore(rakip_ucuz):
    g = _grup(rakip_ucuz)
    # (12 − 10) × 5 = 10; eski kural (12 − 9) × 5 = 15 derdi
    assert g["overpaid_status"] == "computed" and g["overpaid"] == 10.0
    assert g["winner_is_cheapest"] is False and g["rakip_en_ucuz"] == 10 and g["min_price"] == 9


def test_rakip_ucuz_tasarruf_ve_bulgu(rakip_ucuz):
    k = _tasarruf(rakip_ucuz)["items"][0]
    assert k["saving"] == 10.0 and k["min_quote_price"] == 10 and k["min_quote_supplier_id"] == 2
    s = _bulgu_satirlari(rakip_ucuz)
    assert len(s) == 1 and s[0]["tutar_try"] == 10.0
    assert "→ rakip en ucuz" in s[0]["deger"] and "10" in s[0]["deger"]


def test_rakip_ucuz_kalem_icgorusu(rakip_ucuz):
    t = _icgoru()
    assert t["tone"] == "dikkat" and t["impact_try"] == 10.0 and t["impact_label"] == "rakip en ucuza göre"
    assert t["value"] == 20.0                        # 12 / 10 − 1
    assert t["basis"]["en_ucuz_fiyat"] == 9 and t["basis"]["rakip_en_ucuz"] == 10


# ─── Karşılaştırılabilir rakip yok: null, 0 değil ──────────────────────────────────────────────────────────────
def test_tek_tedarikci_cok_teklif_rekabet_yok(admin_client, db_path):
    _kur(db_path, _g([(1, 10), (1, 12)], 1, 12, 2))
    g = _grup(admin_client)
    assert g["overpaid_status"] == "no_competition" and g["overpaid"] is None
    assert g["rakip_en_ucuz"] is None and g["winner_is_cheapest"] is None and g["min_price"] == 10
    ts = _tasarruf(admin_client)
    k = ts["items"][0]
    assert k["saving"] is None and k["min_quote_price"] is None and k["min_quote_id"] is None
    assert k["cheapest_amount"] is None and k["actual_amount"] == 24
    assert ts["basis"]["rakipsiz_kalem"] == 1 and ts["basis"]["already_at_or_below_min"] == 0
    assert ts["data"][0]["min_quote_price"] is None and ts["data"][0]["cheapest_amount"] is None
    t = _icgoru()
    assert t["status"] == "hesaplanamaz" and "rakip" in t["reason"]
    assert _bulgu_satirlari(admin_client) == []
    s = _excel(admin_client)
    assert s["Rakip En Düşük"] is None and s["Fazla Ödenen"] is None


def test_rakip_suzgecle_duser_sifir_gosterilmez(admin_client, db_path):
    # ted2 başka para biriminde (kur çevrilmez), ted3 fiyatı 0 (yer tutucu): ikisi de karşılaştırılamaz
    _kur(db_path, _g([(1, 20, "TL"), (2, 15, "USD"), (3, 0, "TL")], 1, 20, 4, pb="TL"))
    g = _grup(admin_client)
    assert g["overpaid_status"] == "no_competition" and g["overpaid"] is None and g["rakip_en_ucuz"] is None
    ts = _tasarruf(admin_client)
    assert ts["items"][0]["min_quote_price"] is None and ts["basis"]["rakipsiz_kalem"] == 1
    assert _icgoru()["status"] == "hesaplanamaz"


# ─── Aynı VKN, farklı kimlik = aynı tedarikçi ──────────────────────────────────────────────────────────────────
def test_ayni_vkn_farkli_kimlik_rakip_degil(admin_client, db_path):
    v = _vkn9()
    _kur(db_path, _g([(1, 50), (4, 40)], 1, 50, 3), vkn={1: "0" + v, 4: v})
    g = _grup(admin_client)
    assert g["overpaid_status"] == "no_competition" and g["overpaid"] is None and g["rakip_en_ucuz"] is None
    assert g["supplier_count"] == 2 and g["spread_pct"] == 25 and g["min_price"] == 40      # (50 − 40) / 40; değişmez
    ts = _tasarruf(admin_client)
    assert ts["items"][0]["saving"] is None and ts["items"][0]["min_quote_price"] is None and ts["basis"]["rakipsiz_kalem"] == 1
    assert _icgoru()["status"] == "hesaplanamaz"


def test_ayni_vkn_gercek_rakip_varsa_ona_gore(admin_client, db_path):
    v = _vkn9()
    _kur(db_path, _g([(1, 50), (4, 40), (2, 45)], 1, 50, 3), vkn={1: "0" + v, 4: v, 2: VKN_B})
    g = _grup(admin_client)
    # (50 − 45) × 3 = 15; 40 kazananın aynı VKN'li kaydı, rakip değil
    assert g["overpaid"] == 15 and g["rakip_en_ucuz"] == 45 and g["min_price"] == 40
    k = _tasarruf(admin_client)["items"][0]
    assert k["saving"] == 15 and k["min_quote_supplier_id"] == 2
    t = _icgoru()
    assert t["basis"]["rakip_en_ucuz"] == 45 and t["impact_try"] == 15


# ─── 10× kuralı rakibe göre ────────────────────────────────────────────────────────────────────────────────────
def test_kendi_teklifi_olcek_supheli_yapmaz(admin_client, db_path):
    _kur(db_path, _g([(1, 1), (1, 15), (2, 16)], 1, 15, 1))
    g = _grup(admin_client)
    assert g["overpaid_status"] == "computed" and g["overpaid"] == 0 and g["rakip_en_ucuz"] == 16


def test_rakip_10x_uzak_olcek_supheli(admin_client, db_path):
    _kur(db_path, _g([(1, 15), (2, 200)], 1, 15, 1))
    g = _grup(admin_client)
    assert g["overpaid_status"] == "scale_suspect" and g["overpaid"] is None


# ─── Tek tanım: rakip_teklifler ───────────────────────────────────────────────────────────────────────────────
def test_birim_tedarikci_bilinmiyorsa_tum_liste():
    liste = [{"supplier_id": 1, "supplier_vkn": None, "price": 5}, {"supplier_id": 2, "supplier_vkn": VKN_A, "price": 6}]
    assert rakip_teklifler(liste, (None,), ()) == liste
    assert rakip_teklifler(liste, (None, None), (None, "")) == liste


def test_birim_dokuz_haneli_vkn_on_haneliyle_ayni():
    v = _vkn9()
    liste = [{"supplier_id": 1, "supplier_vkn": "0" + v}, {"supplier_id": 2, "supplier_vkn": v},
             {"supplier_id": 3, "supplier_vkn": None}]
    assert [q["supplier_id"] for q in rakip_teklifler(liste, (1,), ())] == [3]
    assert [q["supplier_id"] for q in rakip_teklifler(liste, (None,), (v,))] == [3]


def test_kimlik_yoksa_eski_davranis(admin_client, db_path):
    _kur(db_path, _g([(1, 9), (2, 12)], None, 12, 2))
    k = _tasarruf(admin_client)["items"][0]
    assert k["saving"] == 6 and k["min_quote_price"] == 9     # (12 − 9) × 2


# ─── Teklifler ile tasarruf ucu aynı yönde ─────────────────────────────────────────────────────────────────────
def test_fazla_odenen_ile_tasarruf_ayni_gruplarda(admin_client, db_path):
    _kur(db_path,
         _g([(1, 9), (1, 12), (2, 10)], 1, 12, 5, talep="T-A", urun=10),                 # rakip ucuz: 10
         _g([(1, 29.5), (1, 30.39), (2, 32.3)], 1, 30.39, 100, talep="T-B", urun=11),    # kendi ucuz: 0
         _g([(1, 10), (1, 12)], 1, 12, 2, talep="T-C", urun=12),                         # rakipsiz: null / 0
         _g([(1, 10), (2, 12)], 1, 10, 3, talep="T-D", urun=13),                         # en ucuz seçilmiş: 0
         _g([(1, 7), (2, 5)], 1, 7, 4, talep="T-E", urun=14))                            # rakip ucuz: 8
    gr = admin_client.get("/api/quotes/comparisons", params={"page_size": 500}).json()["data"]
    fazla = {g["product_id"]: g["overpaid"] for g in gr if (g["overpaid"] or 0) > 0}
    satir = admin_client.get("/api/quotes/savings", params={"limit": 500}).json()["data"]
    tasarruf = {r["product_id"]: r["saving"] for r in satir if (r["saving"] or 0) > 0}
    assert fazla == tasarruf == {10: 10.0, 14: 8.0}
    assert {g["product_id"]: g["overpaid_status"] for g in gr if g["overpaid"] is None} == {12: "no_competition"}


# ─── Tur 81 denetim paketi: hüküm başına ekran kanıtı ─────────────────────────────────────────────
def _siparis_teklif(order_id=1):
    from app.database import get_db
    conn = get_db()
    try:
        return next(r for r in I.siparis(conn, order_id)["items"] if r["key"] == "teklif")
    finally:
        conn.close()


def _ek_kalem(db_path, order_id, urun, fiyat, miktar, teklifler, talep="T81"):
    """Aynı siparişe ikinci kalem (çok kalemli sipariş içgörüsü için)."""
    from app.database import anahtar_tamamla
    c = sqlite3.connect(db_path)
    c.execute("INSERT OR IGNORE INTO products(id, code, name, unit) VALUES (?, ?, ?, 'AD')", (urun, f"U-{urun}", f"Urun {urun}"))
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, currency, "
              "internal_req_no) VALUES (?, ?, ?, 'AD', ?, ?, 'TRY', ?)", (order_id, urun, miktar, fiyat, fiyat * miktar, talep))
    for ted, f in teklifler:
        c.execute("INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, "
                  "currency, quote_date) VALUES (?, ?, ?, 1, ?, ?, ?, 'AD', 'TRY', ?)",
                  (f"R-{talep}", talep, ted, urun, f, miktar, TEKLIF_TARIHI))
    anahtar_tamamla(c)
    c.commit()
    c.close()
    I.onbellek_temizle()


# Hüküm 1: kazanan kaydı kimlikle bulunamayınca olası kazanan (ad benzerliği, %1 fiyat) rakip sayılmaz; dört ekran aynı sayı
@pytest.mark.parametrize("teklifler,ted", [
    ([(5, 29.5), (5, 31.0), (2, 32.3)], 1),         # S4: "Kestane Ambalaj Sanayi" = kazananın adı benzer kaydı
    ([(1, 29.5), (1, 30.39), (2, 32.3)], None),     # S5: siparişte tedarikçi yok, 30,39 sipariş fiyatına %1 içinde
    ([(1, 29.5), (1, 30.6), (2, 32.3)], 3),         # S6: kazanan teklif vermemiş, 30,6 sipariş fiyatına %1 içinde
], ids=["ad_benzer", "tedarikci_yok_fiyat", "teklif_vermemis_fiyat"])
def test_h1_olasi_kazanan_rakip_sayilmaz(admin_client, db_path, teklifler, ted):
    _kur(db_path, _g(teklifler, ted, 30.4, 1000))
    g = _grup(admin_client)
    assert g["overpaid"] == 0 and g["rakip_en_ucuz"] == 32.3 and g["min_price"] == 29.5
    k = _tasarruf(admin_client)["items"][0]
    assert k["saving"] == 0 and k["min_quote_price"] == 32.3 and k["min_quote_supplier_id"] == 2
    assert _bulgu_satirlari(admin_client) == []
    assert _icgoru()["basis"]["rakip_en_ucuz"] == 32.3


def test_h1_dort_ekran_ayni_sayi(admin_client, db_path):
    """(30,4 − 30) × 1000 = 400: Teklifler fazla ödenen = tasarruf = bulgu tutarı = kalem içgörüsü etkisi."""
    _kur(db_path, _g([(5, 29.5), (5, 31.0), (2, 30.0)], 1, 30.4, 1000))
    g = _grup(admin_client)
    assert g["overpaid"] == 400.0 and g["rakip_en_ucuz"] == 30.0
    assert _tasarruf(admin_client)["items"][0]["saving"] == 400.0
    s = _bulgu_satirlari(admin_client)
    assert len(s) == 1 and s[0]["tutar_try"] == 400.0
    assert _icgoru()["impact_try"] == 400.0


# Hüküm 2: kazanan belirlenemeyen grupta, %1 içindeki teklifler kazanan tarafı; RAKİP KALMIYORSA kıyas yok: null, Excel boş
@pytest.mark.parametrize("teklifler,fiyat,durum", [
    ([(1, 100), (2, 100.5)], 100, "winner_ambiguous"),
])
def test_h2_kazanan_belirsiz_rakip_null_excel_bos(admin_client, db_path, teklifler, fiyat, durum):
    _kur(db_path, _g(teklifler, 3, fiyat, 10))
    g = _grup(admin_client)
    assert g["overpaid_status"] == durum and g["rakip_en_ucuz"] is None and g["overpaid"] is None
    assert _excel(admin_client)["Rakip En Düşük"] is None


# Tur 81-Z: kazanan teklif vermemiş, %1 içinde teklif yok → tüm teklifler rakip; Teklifler = Tasarruf (55 − 50) × 10 = 50
def test_h2_kazanan_teklif_vermemis_rakip_kiyasi(admin_client, db_path):
    _kur(db_path, _g([(1, 50), (2, 60)], 3, 55, 10))
    g = _grup(admin_client)
    assert g["overpaid_status"] == "computed" and g["rakip_en_ucuz"] == 50 and g["overpaid"] == 50.0
    assert _excel(admin_client)["Rakip En Düşük"] == 50
    assert _tasarruf(admin_client)["items"][0]["saving"] == 50.0



# Hüküm 3: rakipsiz kalemde saving None; toplamlar None atlar, süzgeç/sıralama çökmez, 0 yazılmaz
@pytest.fixture
def rakipsizli(admin_client, db_path):
    _kur(db_path,
         _g([(1, 10), (2, 8)], 1, 10, 5, talep="T-A", urun=10),       # rakipli: (10 − 8) × 5 = 10
         _g([(1, 10), (1, 12)], 1, 12, 2, talep="T-B", urun=10),      # aynı ürün rakipsiz talep: toplama girmez
         _g([(1, 7), (1, 9)], 1, 9, 3, talep="T-C", urun=11))         # ürünün tamamı rakipsiz
    return admin_client


def test_h3_urun_toplami_rakipsiz_kalemi_atlar(rakipsizli):
    r = rakipsizli.get("/api/quotes/savings", params={"limit": 500}).json()
    satir = {x["product_id"]: x for x in r["data"]}
    assert satir[10]["saving"] == 10.0 and satir[11]["saving"] is None
    assert [x["product_id"] for x in r["data"]] == [10, 11]          # None sonda
    assert r["basis"]["rakipsiz_kalem"] == 2


def test_h3_suzgec_siralama_cokmez(rakipsizli):
    r = rakipsizli.get("/api/quotes/savings", params=[("limit", 500), ("tf", "saving:gt:0")])
    assert r.status_code == 200, r.text
    assert [x["product_id"] for x in r.json()["data"]] == [10]
    for yon in ("desc", "asc"):
        r = rakipsizli.get("/api/quotes/savings", params={"limit": 500, "siralama": f"saving:{yon}"})
        assert r.status_code == 200, r.text
        assert [x["product_id"] for x in r.json()["data"]] == [10, 11]    # None iki yönde de sonda


def test_h3_diger_uclar_cokmez_sifir_yazmaz(rakipsizli):
    for yol, q in (("/api/export/savings.xlsx", None), ("/api/bulgular/", None), ("/api/products/", None),
                   ("/api/karsilastir/urun", {"id": [10, 11]})):
        r = rakipsizli.get(yol, params=q)
        assert r.status_code == 200, f"{yol}: {r.text[:300]}"
    k = rakipsizli.get("/api/karsilastir/urun", params={"id": [10, 11]}).json()
    assert "rakip teklifi yok" in str(k)
    wb = openpyxl.load_workbook(io.BytesIO(rakipsizli.get("/api/export/savings.xlsx").content))
    satirlar = list(wb.worksheets[0].iter_rows(values_only=True))
    tasarruf = next(i for i, b in enumerate(satirlar[0]) if b and "asarruf" in str(b))
    assert sorted((s[tasarruf] for s in satirlar[1:]), key=lambda v: v is None) == [10, None]


# Hüküm 5: tedarikçisi boş teklif hiçbir durumda rakip değildir
def test_h5_tedarikcisiz_teklif_rakip_degil(admin_client, db_path):
    _kur(db_path, _g([(1, 30.39), (2, 32.3), (None, 28.0)], 1, 30.4, 1000))
    g = _grup(admin_client)
    assert g["overpaid"] == 0 and g["rakip_en_ucuz"] == 32.3
    k = _tasarruf(admin_client)["items"][0]
    assert k["saving"] == 0 and k["min_quote_price"] == 32.3


def test_h5_birim_kimlik_bilinmezken_de_tedarikcisiz_atilir():
    liste = [{"supplier_id": None, "supplier_vkn": None, "price": 5}, {"supplier_id": 2, "supplier_vkn": None, "price": 6}]
    assert [q["supplier_id"] for q in rakip_teklifler(liste, (None,), ())] == [2]


# Hüküm 6: sipariş içgörüsü üç dal
def test_h6_siparis_hepsi_rakipsiz_hesaplanamaz(admin_client, db_path):
    _kur(db_path, _g([(1, 10), (1, 12)], 1, 12, 2))
    t = _siparis_teklif()
    assert t["status"] == "hesaplanamaz" and "rakip" in t["reason"]
    assert t.get("impact_try") is None


def test_h6_siparis_kismi_rakipsiz_sayi_metinde(admin_client, db_path):
    _kur(db_path, _g([(1, 12), (2, 10)], 1, 12, 5))                 # rakipli: (12 − 10) × 5 = 10
    _ek_kalem(db_path, 1, 11, 7, 1, [(1, 7)])                       # rakipsiz kalem
    t = _siparis_teklif()
    assert t["tone"] == "dikkat" and t["impact_try"] == 10.0
    assert "1 kalemde rakip teklifi yok" in t["sentence"]


def test_h6_siparis_sira_bir_en_ucuz_secilmedi_demez(admin_client, db_path):
    _kur(db_path, _g([(1, 29.5), (1, 31.0), (2, 30.0)], 1, 31, 100))
    t = _siparis_teklif()
    assert t["tone"] == "dikkat" and t["impact_try"] == 100.0        # (31 − 30) × 100
    assert "en ucuz teklif seçilmedi" not in t["sentence"] and "rakiplerden ucuz" in t["sentence"]


# Hüküm 7: farklı birimli teklif rakip değil; birimi boş teklifte eski davranış sürer (KAPI K4)
def test_h7_farkli_birim_rakip_degil(admin_client, db_path):
    _kur(db_path, _g([(1, 30.39), (2, 20.0, "TRY", "KG")], 1, 30.4, 10))
    g = _grup(admin_client)
    assert g["overpaid_status"] == "no_competition" and g["overpaid"] is None
    assert g["rakip_en_ucuz"] is None and g["min_price"] == 20
    assert _tasarruf(admin_client)["items"][0]["saving"] is None


def test_h7_birimi_bos_teklif_grupta_rakip_kalir(admin_client, db_path):
    _kur(db_path, _g([(1, 30.39), (2, 20.0, "TRY", "")], 1, 30.4, 10))
    assert _grup(admin_client)["rakip_en_ucuz"] == 20.0


# Hüküm 9: gerçekleşen tasarruf yalnız rakipli kalemden; kazanan bilinmiyorsa eski en az 2 aday kuralı (KAPI K6)
def _gerceklesen():
    from app.database import get_db
    from app.routers import analiz_ekranlari as AE
    conn = get_db()
    try:
        return AE.gerceklesen_tasarruf(conn, None, None)
    finally:
        conn.close()


def test_h9_kazanan_biliniyorsa_rakip_sarti(admin_client, db_path):
    _kur(db_path,
         _g([(1, 10), (1, 12)], 1, 12, 2),                          # iki teklif de kendisinin: dışarıda
         _g([(2, 110)], 3, 100, 2, talep="T2", urun=11))            # kazanan teklif vermemiş, tek rakip: (110 − 100) × 2 = 20
    t = _gerceklesen()
    assert t["try"]["kalem"] == 1 and t["try"]["tutar"] == 20.0 and t["rakipsiz_kalem"] == 1
    assert "1 kalemde rakip teklifi yok" in t["kural"]


def test_h9_kazanan_bilinmiyorsa_iki_aday_kurali_surer(admin_client, db_path):
    _kur(db_path,
         _g([(2, 110)], None, 100, 2, talep="T3", urun=12),         # tek aday: dışarıda, rakipsiz sayılmaz (rakibi var)
         _g([(1, 100), (1, 101)], None, 100, 2, talep="T4", urun=13))     # iki aday: medyan 100,5 → 0,5 × 2 = 1
    t = _gerceklesen()
    assert t["try"]["kalem"] == 1 and t["try"]["tutar"] == 1.0 and t["rakipsiz_kalem"] == 0


# Hüküm 10: fiyat geçmişi farkı rakibe göre; `fiyat` tüm tekliflerin gerçek en ucuzu kalır
def _nokta(client):
    r = client.get("/api/products/10/fiyat-gecmisi")
    assert r.status_code == 200, r.text
    return r.json()["seriler"][0]["teklif"]["noktalar"][0]


def test_h10_fiyat_gecmisi_rakibe_gore(admin_client, db_path):
    _kur(db_path, _g([(1, 98), (1, 100), (2, 105)], 1, 100, 2))
    n = _nokta(admin_client)
    assert n["fiyat"] == 98 and n["rakip_fiyat"] == 105
    assert n["pct"] == pytest.approx((100 / 105 - 1) * 100, abs=0.01)


def test_h10_rakipsiz_pct_yok(admin_client, db_path):
    _kur(db_path, _g([(1, 98), (1, 100)], 1, 100, 2))
    n = _nokta(admin_client)
    assert n["fiyat"] == 98 and n["rakip_fiyat"] is None and n["pct"] is None


# Tur 81-Z: kazanan kimlik/VKN ile belirlenemeyince Teklifler de tasarruf.rakip_teklifler tek tanımıyla rakip kurar:
# sipariş fiyatına %1 içindeki teklif veren kazanan tarafı, kalanlar rakip; Teklifler = Tasarruf. Rakip yoksa null.
def _teklifler_tasarruf(client):
    g = _grup(client)
    ts = _tasarruf(client)
    assert len(ts["items"]) == 1
    return g, ts["items"][0]


def test_s12_belirsiz_fiyat_kazanani_teklifler_tasarruf_ayni(admin_client, db_path):
    # kazanan 3 teklif vermemiş; 1 (30,39) ve 2 (30,45) sipariş fiyatı 30,40'ın %1 içinde → kazanan tarafı; 5 (25) rakip
    _kur(db_path, _g([(1, 30.39), (2, 30.45), (5, 25.0)], 3, 30.4, 1000))
    g, k = _teklifler_tasarruf(admin_client)
    assert k["saving"] == 5400.0                                      # (30,40 − 25) × 1000
    assert g["rakip_en_ucuz"] == 25.0 and g["overpaid"] == 5400.0
    assert g["overpaid_status"] == "computed" and g["winner_is_cheapest"] is False
    assert g["min_price"] == 25.0


def test_s15_vkn_farkli_kazanan_teklif_vermemis_teklifler_tasarruf_ayni(admin_client, db_path):
    # kazanan 1 teklif vermemiş; adı benzeyen 5'in VKN'si farklı → rakip; en ucuz rakip 29,5
    _kur(db_path, _g([(5, 29.5), (2, 32.3)], 1, 30.4, 1000), vkn={1: "1234567808", 5: "1234567816"})
    g, k = _teklifler_tasarruf(admin_client)
    assert k["saving"] == 900.0                                       # (30,40 − 29,50) × 1000
    assert g["rakip_en_ucuz"] == 29.5 and g["overpaid"] == 900.0
    assert g["overpaid_status"] == "computed"


def test_kazanan_belirsiz_rakip_kalmazsa_veri_yok(admin_client, db_path):
    # iki teklif de sipariş fiyatının %1 içinde → ikisi de kazanan tarafı; rakip yok → null, 0 değil
    _kur(db_path, _g([(1, 30.39), (2, 30.45)], 3, 30.4, 1000))
    g = _grup(admin_client)
    assert g["rakip_en_ucuz"] is None and g["overpaid"] is None
    assert g["overpaid_status"] == "winner_ambiguous" and g["winner_is_cheapest"] is None


def _kur_cok(db_path, siparisler, teklifler, talep="T81", urun=10):
    """siparisler: [(tedarikçi, [(birim fiyat, miktar), ...], para birimi, talep no)] — bir siparişte çok kalem kurulabilir;
    teklifler: [(tedarikçi, fiyat, para birimi)]. Uydurma veri."""
    from app.database import anahtar_tamamla
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Uydurma Firma')")
    c.executemany("INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (?, ?, ?, ?)",
                  [(i, ad, None, f"T{i}") for i, ad in TEDARIKCI.items()])
    c.execute("INSERT INTO products(id, code, name, unit) VALUES (?, ?, ?, 'AD')", (urun, f"U-{urun}", f"Urun {urun}"))
    iid = 0
    for oid, (ted, kalemler, pb, s_talep) in enumerate(siparisler, start=1):
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, "
                  "currency, exchange_rate, source, internal_req_no) VALUES (?, ?, 1, ?, ?, ?, 'PO001', ?, 1.0, 'SA', ?)",
                  (oid, f"S-{oid}", ted, SIPARIS_TARIHI, SIPARIS_TARIHI, pb, s_talep))
        for fiyat, miktar in kalemler:
            iid += 1
            c.execute("INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, currency, "
                      "internal_req_no) VALUES (?, ?, ?, ?, 'AD', ?, ?, ?, ?)",
                      (iid, oid, urun, miktar, fiyat, fiyat * miktar, pb, s_talep))
    for ted, fiyat, pb in teklifler:
        c.execute("INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, "
                  "currency, quote_date) VALUES (?, ?, ?, 1, ?, ?, ?, 'AD', ?, ?)",
                  (f"R-{talep}", talep, ted, urun, fiyat, 10, pb, TEKLIF_TARIHI))
    anahtar_tamamla(c)
    c.commit()
    c.close()
    I.onbellek_temizle()


@pytest.mark.parametrize("kalemler, teklifler", [
    ([(100, 10), (70, 10)], [(2, 87, "TRY"), (4, 95, "TRY")]),     # S8: ortalama 85 → sahte "en ucuz, fark 0" olmamalı
    ([(100, 10), (80, 10)], [(1, 95, "TRY"), (2, 85, "TRY")]),     # S7: ortalama 90
])
def test_cok_kalem_kazanansiz_kiyas_yok(admin_client, db_path, kalemler, teklifler):
    # kazanan 3 teklif vermemiş, talep çok kalemli: ağırlıklı ortalama kalem fiyatı değildir → kıyas yok (null, 0 değil)
    _kur_cok(db_path, [(3, kalemler, "TRY", "T81")], teklifler)
    g = _grup(admin_client)
    assert g["overpaid"] is None and g["rakip_en_ucuz"] is None and g["winner_is_cheapest"] is None
    assert g["overpaid_status"] in ("winner_not_quoted", "winner_ambiguous")


def test_kazanansiz_tek_teklifci_rekabetli(admin_client, db_path):
    # S5: sipariş 3'e 55 × 10, tek teklif 1'den 50 → gerçek kıyas; "tek tedarikçi" süzgecine düşmez
    _kur_cok(db_path, [(3, [(55, 10)], "TRY", "T81")], [(1, 50, "TRY")])
    g = _grup(admin_client)
    assert g["overpaid_status"] == "computed" and g["overpaid"] == 50.0 and g["competition"] is True
    for durum, var in (("rekabet_yok", False), ("fark_var", True)):
        r = admin_client.get("/api/quotes/comparisons", params={"page_size": 500, "status": durum})
        assert r.status_code == 200, r.text
        assert any(x["internal_req_no"] == "T81" for x in r.json()["data"]) is var, durum
