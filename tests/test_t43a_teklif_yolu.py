"""Tur 43 T1 — TEK TEKLİF YOLU (ürün bazlı teklif analizinin sunucu temeli).

Aynı alım her ekranda AYNI aday setini ve AYNI kazananı gösterir: kalem içgörüsü ("Kazanan / en ucuz teklif"),
fiyat geçmişi teklif noktaları, ürün teklif geçmişi (yeni uç) ve tasarruf bulucu tek yoldan
(tasarruf.TeklifBaglayici: önceki teklif → talep → pencere; kazanan kimlik → VKN → fiyat parmak izi → ad → teklif
vermemiş; aday süzgeci tasarruf.aday_degerlendir). Teklif bandı TEK birim kuralıyla birim bazında. Ürün listesine
teklif alma oranı; savings / fiyat-gecmisi uçlarına bas/bit. Veriler uydurma."""
import io
import sqlite3
from datetime import date, timedelta

import openpyxl
import pytest

from app.services.analytics import icgoru as I

SIP = date(2025, 3, 10)


def _g(n):
    return (SIP - timedelta(days=n)).isoformat()


# Tedarikçiler: 4 = 1 ile aynı VKN (farklı kayıt) · 6 = VKN'siz, adı teklif verenlere benzemez (parmak izi senaryosu)
def _vkn():
    """Geçerli VKN; '0XXXXXXXXX' ve 'XXXXXXXXX' aynı kimlik (Excel baştaki sıfırı düşürür — kimlik.vkn_gecerli_mi)."""
    from app.services.kimlik import vkn_gecerli_mi
    return next(str(n) for n in range(100000001, 100100000) if vkn_gecerli_mi("0" + str(n)))


V = _vkn()
TEDARIKCI = [(1, "Alfa Ambalaj", "0" + V), (2, "Beta Plastik", None), (3, "Gama Kimya", None),
             (4, "ALFA AMB. SAN. TIC. A.S.", V), (5, "Delta Metal", None), (6, "Omega Lojistik", None)]

# Siparişler: (sipariş no, tedarikçi, [(ürün, birim, fiyat, talep no)])
SIPARIS = [("S-1", 1, [(1, "AD", 100.0, "T-1")]),                    # kimlik: kazanan 1, en ucuz 2 → sıra 2
           ("S-2", 4, [(2, "AD", 100.0, "T-2")]),                    # VKN: kazanan 4 ≡ 1 → sıra 2
           ("S-3", 6, [(3, "AD", 50.0, "T-3"), (4, "AD", 70.0, "T-3")]),   # parmak izi: 5 iki kalemde ±%0,5
           ("S-5", 1, [(5, "AD", 100.0, "T-S5")]),                   # önceki teklif: talepte teklif yok, 9 gün önce T-P5
           ("S-6", 1, [(6, "AD", 100.0, "T-6")]),                    # adaylar arası 10× yayılım → ölçek şüphesi
           ("S-7", 1, [(7, "AD", 11.0, "T-7")]),                     # teklif bandı: AD + KG teklif
           ("S-8A", 2, [(8, "AD", 40.0, "T-8")]),                    # T-8 talep bağı: 2 kazandı, 3 kaybetti
           ("S-8B", 1, [(8, "AD", 40.0, "T-S8")])]                   # aynı set S-8B'de önceki teklif referansı
# Teklifler: (talep, rfq, tedarikçi, ürün, fiyat, birim, para birimi, gün önce, ödeme koşulu)
TEKLIF = [("T-1", "R-1", 1, 1, 100.0, "AD", "TRY", 3, "30 GÜN"), ("T-1", "R-1", 2, 1, 90.0, "AD", "TRY", 3, "PEŞİN"),
          ("T-ESKI", "R-E", 3, 1, 80.0, "AD", "TRY", 800, None),     # hiçbir alıma bağlanmaz
          ("T-2", "R-2", 1, 2, 100.0, "AD", "TRY", 3, None), ("T-2", "R-2", 2, 2, 90.0, "AD", "TRY", 3, None),
          ("T-3", "R-3", 5, 3, 50.0, "AD", "TRY", 3, None), ("T-3", "R-3", 2, 3, 45.0, "AD", "TRY", 3, None),
          ("T-3", "R-3", 5, 4, 70.1, "AD", "TRY", 3, None), ("T-3", "R-3", 2, 4, 65.0, "AD", "TRY", 3, None),
          ("T-P5", "R-P5", 1, 5, 100.0, "AD", "TRY", 9, None), ("T-P5", "R-P5", 3, 5, 95.0, "AD", "TRY", 9, None),
          ("T-6", "R-6", 2, 6, 11.0, "AD", "TRY", 3, None), ("T-6", "R-6", 3, 6, 120.0, "AD", "TRY", 3, None),
          ("T-7", "R-7", 2, 7, 10.0, "AD", "TRY", 3, None), ("T-7", "R-7", 3, 7, 12.0, "AD", "TRY", 3, None),
          ("T-7", "R-7", 5, 7, 30.0, "KG", "TRY", 3, None),
          ("T-8", "R-8", 2, 8, 40.0, "AD", "TRY", 5, None), ("T-8", "R-8", 3, 8, 38.0, "AD", "TRY", 5, None)]


@pytest.fixture
def kur(client, db_path):
    from app.database import anahtar_tamamla
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Firma A')")
    c.executemany("INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (?, ?, ?, ?)",
                  [(i, ad, v, f"T{i}") for i, ad, v in TEDARIKCI])
    for u in range(1, 9):
        c.execute("INSERT INTO products(id, code, name, unit) VALUES (?, ?, ?, 'AD')", (u, f"U-{u}", f"Urun {u}"))
    oid = 100
    for no, ted, kalemler in SIPARIS:
        oid += 1
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, "
                  "order_type, currency, exchange_rate, source) VALUES (?, ?, 1, ?, ?, ?, 'PO001', 'TRY', 1.0, 'SA')",
                  (oid, no, ted, SIP.isoformat(), SIP.isoformat()))
        for urun, birim, fiyat, talep in kalemler:
            c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, "
                      "currency, internal_req_no) VALUES (?, ?, 2, ?, ?, ?, 'TRY', ?)",
                      (oid, urun, birim, fiyat, fiyat * 2, talep))
    for talep, rfq, ted, urun, fiyat, birim, pb, gun, odeme in TEKLIF:
        c.execute("INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, "
                  "unit, currency, quote_date, odeme_kosulu) VALUES (?, ?, ?, 1, ?, ?, 5, ?, ?, ?, ?)",
                  (rfq, talep, ted, urun, fiyat, birim, pb, _g(gun), odeme))
    anahtar_tamamla(c)
    c.commit()
    c.close()
    I.onbellek_temizle()
    return db_path


def _conn():
    from app.database import get_db
    return get_db()


def _kalemler(db_path):
    c = sqlite3.connect(db_path)
    try:
        return {r[1]: r[0] for r in c.execute("SELECT oi.id, oi.product_id FROM order_items oi")}
    finally:
        c.close()


def _icgoru_teklif(item_id):
    conn = _conn()
    try:
        return next(r for r in I.kalem(conn, item_id)["items"] if r["key"] == "teklif")
    finally:
        conn.close()


def _tasarruf(**kw):
    from app.services.analytics.tasarruf import tasarruf
    conn = _conn()
    try:
        return tasarruf(conn, None, None, **kw)
    finally:
        conn.close()


# ─── 1. TEK TEKLİF YOLU: içgörü = tasarruf = fiyat geçmişi ───────────────────────────────────────────────────────────

BEKLENEN = {1: ("tedarikci", 2), 2: ("vkn", 2), 3: ("parmak_izi", 2), 4: ("parmak_izi", 2), 5: ("tedarikci", 2)}


@pytest.mark.parametrize("urun", sorted(BEKLENEN))
def test_icgoru_kazanani_ve_aday_seti_tasarrufla_ayni(kur, urun):
    item = _kalemler(kur)[urun]
    t = next(x for x in _tasarruf()["items"] if x["item_id"] == item)
    r = _icgoru_teklif(item)
    eslesme, sira = BEKLENEN[urun]
    assert r["status"] == "hesaplandi", r
    if eslesme == "parmak_izi":         # parmak izi siparişin aynı talepteki İKİ kalemi üzerinde → yüksek güven
        assert t["secilen_guven"] == "yuksek"
    assert t["secilen_eslesme"] == eslesme
    assert r["basis"]["kazanan_eslesme"] == t["secilen_eslesme"]
    assert r["basis"]["secilen_sira"] == sira
    assert r["basis"]["en_ucuz_teklif_id"] == t["min_quote_id"]
    assert r["basis"]["records"] == t["candidate_quotes"]


def test_onceki_teklif_icgoruye_de_girer(kur):
    """Önceki teklif referansı (Tur 42 L1) tasarrufta hesaba giriyordu, içgörü 'olası teklif' diyordu → artık aynı."""
    item = _kalemler(kur)[5]
    t = next(x for x in _tasarruf()["items"] if x["item_id"] == item)
    assert t["link"] == "onceki"
    r = _icgoru_teklif(item)
    assert r["status"] == "hesaplandi"
    assert "Önceki teklif" in r["basis"]["text"]
    assert r["basis"]["bag"] == "onceki"


def test_aday_yayilimi_10x_iki_ekranda_da_disarida(kur):
    item = _kalemler(kur)[6]
    ts = _tasarruf()
    assert all(x["item_id"] != item for x in ts["items"])
    assert ts["kalem_nedeni"][item] == "scale_suspect"
    assert _icgoru_teklif(item)["status"] == "hesaplanamaz"


def test_teklif_sinifi_degismez_onceki_olasi_kalir(kur):
    """Teklif SINIFI (Süreç ve uyum) önceki teklif kuralından etkilenmez: teklifli = yalnız talep bağı."""
    conn = _conn()
    try:
        V = I._veri(conn)
        k = V.by_id[_kalemler(kur)[5]]
        assert I.kalem_teklif_durumu(I._teklifler(conn, 1), k) == "olasi"
        k1 = V.by_id[_kalemler(kur)[1]]
        assert I.kalem_teklif_durumu(I._teklifler(conn, 1), k1) == "teklifli"
    finally:
        conn.close()


def test_fiyat_gecmisi_teklif_noktasi_ayni_kazanan(kur):
    from app.services.analytics.fiyat_gecmisi import urun_fiyat_gecmisi
    for urun in (2, 3, 5):
        conn = _conn()
        try:
            fg = urun_fiyat_gecmisi(conn, urun)
        finally:
            conn.close()
        n = fg["seriler"][0]["teklif"]["noktalar"]
        assert len(n) == 1, (urun, fg["seriler"][0]["teklif"])
        r = _icgoru_teklif(_kalemler(kur)[urun])
        assert n[0]["kazanan_eslesme"] == r["basis"]["kazanan_eslesme"]
        assert n[0]["secilen_sira"] == r["basis"]["secilen_sira"]
        assert n[0]["fiyat"] == r["basis"]["en_ucuz_fiyat"]


# ─── 2. Teklif bandı birim bazında ──────────────────────────────────────────────────────────────────────────────────

def test_teklif_bandi_birim_karistirmaz(kur):
    conn = _conn()
    try:
        r = next(x for x in I.urun(conn, 7)["items"] if x["key"] == "teklif_bandi")
    finally:
        conn.close()
    assert r["status"] == "hesaplandi"
    assert (r["basis"]["en_dusuk"], r["basis"]["en_yuksek"]) == (10.0, 12.0)
    assert r["basis"]["birim"] == "AD"
    assert "KG" in r["basis"]["text"]


# ─── 3. Ürün teklif geçmişi ucu ─────────────────────────────────────────────────────────────────────────────────────

def _teklifler(client, urun, **p):
    r = client.get(f"/api/products/{urun}/teklifler", params=p)
    assert r.status_code == 200, r.text
    return r.json()


def test_urun_teklif_gecmisi_durumlari(kur, admin_client):
    d = _teklifler(admin_client, 1)
    durum = {(x["tedarikci_id"], x["talep_no"]): x for x in d["data"]}
    assert durum[(1, "T-1")]["durum"] == "kazandi"
    assert durum[(2, "T-1")]["durum"] == "kaybetti"
    assert durum[(3, "T-ESKI")]["durum"] == "baglanamadi"       # alıma bağlanmamış teklif de listede
    assert durum[(1, "T-1")]["vade_gun"] == 30 and durum[(2, "T-1")]["vade_gun"] == 0
    assert durum[(2, "T-1")]["birim"] == "AD" and durum[(2, "T-1")]["para_birimi"] == "TL"
    assert durum[(2, "T-1")]["miktar"] == 5
    d5 = _teklifler(admin_client, 5)
    assert {x["durum"] for x in d5["data"]} == {"onceki_referans"}
    d2 = _teklifler(admin_client, 2)
    assert {x["tedarikci_id"]: x["durum"] for x in d2["data"]} == {1: "kazandi", 2: "kaybetti"}   # VKN ile kazanan
    d8 = _teklifler(admin_client, 8)    # talep bağı (kazandı/kaybetti) önceki teklif referansından ÖNCE gelir
    assert {x["tedarikci_id"]: x["durum"] for x in d8["data"]} == {2: "kazandi", 3: "kaybetti"}
    d3 = _teklifler(admin_client, 3)
    assert {x["tedarikci_id"]: x["durum"] for x in d3["data"]} == {5: "kazandi", 2: "kaybetti"}   # parmak izi


def test_urun_teklif_gecmisi_tarih_araligi_ve_excel(kur, admin_client):
    d = _teklifler(admin_client, 1, bas=_g(10), bit=_g(0))
    assert {x["talep_no"] for x in d["data"]} == {"T-1"}
    assert d["basis"]["period"] == {"bas": _g(10), "bit": _g(0)}
    r = admin_client.get("/api/export/products/1/teklifler.xlsx")
    assert r.status_code == 200
    ws = openpyxl.load_workbook(io.BytesIO(r.content))["Teklifler"]
    satirlar = [[c.value for c in row] for row in ws.iter_rows(min_row=2)]
    liste = _teklifler(admin_client, 1)["data"]
    assert len(satirlar) == len(liste) == 3                         # Excel = liste ucu (aynı hesap, aynı sıra)
    assert [x[6] for x in satirlar] == [x["talep_no"] for x in liste]
    assert [x[10] for x in satirlar] == [x["durum_adi"] for x in liste]
    assert "Kazandı" in {x[10] for x in satirlar} and "T-ESKI" in {x[6] for x in satirlar}


def test_urun_teklif_gecmisi_gorunmeyen_urun_404(kur, admin_client):
    assert admin_client.get("/api/products/999999/teklifler").status_code == 404


# ─── 4. Teklif alma oranı ───────────────────────────────────────────────────────────────────────────────────────────

def test_urun_listesi_teklif_alma_orani(kur, admin_client):
    d = admin_client.get("/api/products/", params={"page_size": 100}).json()
    s = {x["product_id"]: x for x in d["data"]}
    assert s[1]["teklif_alma_orani"] == 100.0 and s[1]["teklif_kalem"] == 1
    assert s[5]["teklif_kalem"] == 0 and s[5]["teklif_onceki_kalem"] == 1 and s[5]["teklif_olasi_kalem"] == 0
    assert s[5]["teklif_alma_orani"] == 0.0
    assert "teklif_alma_kurali" in d["basis"]
    from app.database import get_db
    from app.services import tablo_filtre as TF
    conn = get_db()
    try:
        assert "teklif_alma_orani" in TF.katalog_sozluk(conn, "urunler", False)
    finally:
        conn.close()
    f = admin_client.get("/api/products/", params={"tf": "teklif_alma_orani:gt:50"}).json()
    assert {x["product_id"] for x in f["data"]} >= {1}
    assert 5 not in {x["product_id"] for x in f["data"]}


# ─── 5. savings / fiyat-gecmisi bas-bit ─────────────────────────────────────────────────────────────────────────────

def test_savings_ve_fiyat_gecmisi_tarih_araligi(kur, admin_client):
    tum = admin_client.get("/api/quotes/savings").json()
    ayni = admin_client.get("/api/quotes/savings", params={"bas": "2025-01-01", "bit": "2025-12-31"}).json()
    bos = admin_client.get("/api/quotes/savings", params={"bas": "2026-01-01", "bit": "2026-12-31"}).json()
    assert tum["data"] == ayni["data"] and tum["total"] > 0
    assert bos["total"] == 0
    fg = admin_client.get("/api/products/1/fiyat-gecmisi").json()
    fga = admin_client.get("/api/products/1/fiyat-gecmisi", params={"bas": "2025-01-01", "bit": "2025-12-31"}).json()
    fgb = admin_client.get("/api/products/1/fiyat-gecmisi", params={"bas": "2026-01-01", "bit": "2026-12-31"}).json()
    assert fg["seriler"] == fga["seriler"] and fg["seriler"]
    assert fgb["seriler"] == [] and fgb["basis"]["period"] == {"bas": "2026-01-01", "bit": "2026-12-31"}
    assert admin_client.get("/api/quotes/savings", params={"bas": "2025-13-01", "bit": "2025-12-31"}).status_code in (400, 422)


# ─── S43 (KAPI kararı 6 + şüpheler) ─────────────────────────────────────────────────────────────────────────────────

def _profilli(admin, ad, firmalar=None, kurallar=(), ekranlar=None):
    from tests.test_t32a_yetki_profilleri import VERI_TUM, _istemci, _kullanici, _profil
    pid = _profil(admin, f"P {ad}", firmalar, kurallar, ekranlar=VERI_TUM if ekranlar is None else ekranlar)
    _kullanici(admin, ad, pid)
    return _istemci(ad)


def test_s43_sutun_kurali_teklifi_gizliyorsa_gecmis_ve_oran_kapsam_disi(kapali_tablolar, kur, admin_client):
    """M7 / M11: sütun kuralı teklifleri gizliyorsa ürün teklif geçmişi açık `kapsam_disi` + boş liste; ürün listesinde
    teklif alma alanlarının HİÇBİRİ dolu değil ("bağlanamaz 1" gibi sayım da yok)."""
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    iz = _profilli(admin_client, "s43kural", [1], [{"field": "evrak_tipi", "values": ["PO001"]}])
    d = iz.get("/api/products/1/teklifler")
    assert d.status_code == 200, d.text
    assert d.json()["data"] == [] and d.json()["kapsam_disi"]["tur"] == "teklif"
    s = {x["product_id"]: x for x in iz.get("/api/products/", params={"page_size": 100}).json()["data"]}
    assert 1 in s                                                                     # ürün görünüyor
    for k in ("teklif_alma_orani", "teklif_kalem", "teklif_onceki_kalem", "teklif_olasi_kalem",
              "teklif_teklifsiz_kalem", "teklif_baglanamaz_kalem"):
        assert s[1][k] is None, (k, s[1][k])


def test_s43_teklif_alma_paydasi_baglanamayani_saymaz(kur, admin_client):
    """M8: teklif dökümü olmayan firmadaki kalem bağlanamaz — paydaya girmez (oran 50 değil 100)."""
    k = sqlite3.connect(kur)
    k.execute("INSERT INTO companies(id, code, name) VALUES (2, 'B01', 'Firma B')")
    k.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, "
              "currency, exchange_rate, source) VALUES (900, 'S-B', 2, 1, ?, ?, 'PO001', 'TRY', 1.0, 'SA')",
              (SIP.isoformat(), SIP.isoformat()))
    k.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, currency) "
              "VALUES (900, 1, 2, 'AD', 100.0, 200.0, 'TRY')")
    k.commit()
    k.close()
    I.onbellek_temizle()
    s = {x["product_id"]: x for x in admin_client.get("/api/products/", params={"page_size": 100}).json()["data"]}
    assert s[1]["teklif_baglanamaz_kalem"] == 1 and s[1]["teklif_kalem"] == 1
    assert s[1]["teklif_alma_orani"] == 100.0


def test_s43_urun_teklif_gecmisi_teklifler_ekran_izni_ister(kur, admin_client):
    """Şüphe (KAPI): ürün teklif geçmişi ve Excel'i "Teklifler" ekran izni ister (raporlardaki teklif sütunlarıyla aynı);
    izinsiz kullanıcı 403 — çekmece ekranı (Ürünler) yetmez."""
    from app import yetki_profili as YP
    ekranlar = [e for e in YP.VERI_EKRANLARI if e != "teklifler"] + ["export.excel"]
    iz = _profilli(admin_client, "s43tekliz", None, ekranlar=ekranlar)
    assert iz.get("/api/products/1/teklifler").status_code == 403
    assert iz.get("/api/export/products/1/teklifler.xlsx").status_code == 403
    ok = _profilli(admin_client, "s43teklif", None, ekranlar=["teklifler", "export.excel"])
    assert ok.get("/api/products/1/teklifler").status_code == 200
    assert ok.get("/api/export/products/1/teklifler.xlsx").status_code == 200


def test_s43_urun_teklif_excel_secimde_suzgecsiz_ve_pesin(kur, admin_client):
    """Şüphe (KAPI): Excel liste ucuyla aynı — seçim varken firma süzgeci düşer (secimde_suzgecsiz); vade 0 = "Peşin"."""
    p = {"company_id": 2, "secim": "tedarikci:1"}
    liste = _teklifler(admin_client, 1, **p)["data"]
    r = admin_client.get("/api/export/products/1/teklifler.xlsx", params=p)
    assert r.status_code == 200, r.text
    satirlar = [[c.value for c in row] for row in openpyxl.load_workbook(io.BytesIO(r.content))["Teklifler"].iter_rows(
        min_row=2) if row[0].value is not None]
    assert len(liste) == 3 and len(satirlar) == len(liste)
    vade = {(x[1], x[6]): x[8] for x in satirlar}
    assert vade[("Beta Plastik", "T-1")] == "Peşin" and vade[("Alfa Ambalaj", "T-1")] == 30
