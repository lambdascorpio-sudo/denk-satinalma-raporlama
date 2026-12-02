"""Tur 77 P6: liste satırları, detay uçları ve tablo süzgeci tesisi firma gibi taşır; `tesis` arama türü; üç denetim bulgusu;
kısıtlı kullanıcıda öbür tesis hiçbir yanıtta yok; teklif grubu önbelleği bayat etiket tutmaz."""
import io
import json
import sqlite3

import openpyxl
import pytest

from app import yetki_profili as YP
from app.database import get_db
from app.routers import quotes as Q
from app.services import tesis as T
from app.services.bulgular import _siparis_kimligi_ekle
from tests.test_firma_yetki_detektor import A, B, ortam  # noqa: F401 (ortam: fixture)
from tests.test_tesis_cekirdek_detektor import _tesis_ekle
from tests.test_tesis_yetki_cekirdek import A1, A2, B1, _kisitli, api  # noqa: F401 (api: fixture)


def _karisik(db_path):
    """A'nın bir siparişi iki tesisli: 100 ve 101. Dönen sipariş kimliği, iki kalemin kimliği."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO tesisler(id, company_id, tesis_kodu, tesis_anahtari) VALUES(101, ?, '02', '02')", (A,))
    oid, iid = c.execute("SELECT po.id, MIN(oi.id) FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id "
                         "WHERE po.company_id = ? GROUP BY po.id ORDER BY po.id LIMIT 1", (A,)).fetchone()
    sutunlar = [r[1] for r in c.execute("PRAGMA table_info(order_items)") if r[1] != "id"]
    c.execute(f"INSERT INTO order_items({','.join(sutunlar)}) SELECT {','.join(sutunlar)} FROM order_items WHERE id = ?", (iid,))
    yeni = c.execute("SELECT MAX(id) FROM order_items").fetchone()[0]
    c.execute("UPDATE order_items SET tesis_id = 101, amount_excl_tax = 7 WHERE id = ?", (yeni,))
    c.execute("UPDATE purchase_orders SET tesis_id = NULL, tesis_durumu = 'karisik' WHERE id = ?", (oid,))
    c.commit()
    c.close()
    return oid


def _kapat(db_path):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE settings SET value = 'kapali' WHERE key = 'tesis_boyutu'")
    c.commit()
    c.close()


def _talep(db_path):
    """A'da iki kalemli karışık talep: 100 ve 101. Süzgeç yalnız uyan kalemi bırakmalı."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT OR IGNORE INTO tesisler(id, company_id, tesis_kodu, tesis_anahtari) VALUES(101, ?, '02', '02')", (A,))
    rid = c.execute("INSERT INTO requisitions(company_id, req_no, req_key, tesis_durumu, tesis_kaynak) "
                    "VALUES(?, 'T-KAR', 'T-KAR', 'karisik', 'dosya')", (A,)).lastrowid
    c.executemany("INSERT INTO requisition_items(requisition_id, tesis_id) VALUES(?, ?)", ((rid, 100), (rid, 101)))
    c.commit()
    c.close()
    return rid


def test_siparis_satiri_tesis_karisik_atanmamis(ortam, db_path):  # noqa: F811
    admin, _ = ortam
    _tesis_ekle(db_path)
    oid = _karisik(db_path)
    satir = {r["id"]: r for r in admin.get("/api/orders/", params={"page_size": 500}).json()["data"]}
    assert satir[oid]["tesis_id"] is None and satir[oid]["tesis_durumu"] == "karisik" and satir[oid]["tesis"] == "Karışık"
    assert all(r["tesis"] is None for r in satir.values() if r["id"] != oid)       # başlık türetilmedi: atanmamış


def test_kalem_satiri_kendi_tesisini_tasir(ortam, db_path):  # noqa: F811
    admin, _ = ortam
    _tesis_ekle(db_path)
    _karisik(db_path)
    rows = admin.get("/api/orders/items", params={"limit": 500}).json()["data"]
    etiket = {r["tesis_id"]: r["tesis"] for r in rows if r["tesis_id"]}
    assert etiket[100].endswith("/ 01") and etiket[101].endswith("/ 02") and " / " in etiket[100]
    assert any(r["tesis"] is None for r in rows)


def test_bulgu2_suzgecli_satir_ozetle_tutar_suzgecsiz_birebir(ortam, db_path):  # noqa: F811
    admin, _ = ortam
    _tesis_ekle(db_path)
    oid = _karisik(db_path)
    tum = {r["id"]: r for r in admin.get("/api/orders/", params={"page_size": 500}).json()["data"]}
    j = admin.get("/api/orders/", params={"f": "tesis:101", "page_size": 500}).json()
    assert [r["id"] for r in j["data"]] == [oid]
    r = j["data"][0]
    assert r["item_count"] == 1 and r["item_count"] < tum[oid]["item_count"]
    assert r["total_excl_tax"] == 7
    assert abs(sum(x["total_try"] or 0 for x in j["data"]) - j["tablo_ozet"]["toplam_try"]) < 0.01
    assert j["basis"]["tesis_suzgeci"]
    assert "tesis_suzgeci" not in admin.get("/api/orders/").json()["basis"]


def test_bulgu1_talep_suzgeci_liste_excel_dayanak(ortam, db_path):  # noqa: F811
    admin, _ = ortam
    _tesis_ekle(db_path)
    rid = _talep(db_path)
    j = admin.get("/api/talepler/", params={"f": "tesis:101", "page_size": 500}).json()
    assert [(r["id"], r["tesis_id"]) for r in j["data"]] == [(rid, 101)]
    assert j["basis"]["tesis_suzgeci"]
    x = admin.get("/api/export/talepler.xlsx", params={"f": "tesis:101"})
    assert x.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(x.content), read_only=True)
    dayanak = [[h for h in s if h is not None] for s in wb["Dayanak"].iter_rows(values_only=True)]
    assert any(s and "Tesis" in str(s[0]) and "/ 02" in str(s[1]) for s in dayanak if len(s) > 1), dayanak
    assert admin.get("/api/talepler/", params={"page_size": 500}).json()["total"] > len(j["data"])


def test_bulgu3_bakiye_dayanagi(ortam, db_path):  # noqa: F811
    admin, _ = ortam
    _tesis_ekle(db_path)
    j = admin.get("/api/suppliers/", params={"f": "tesis:100"}).json()
    assert j["basis"]["tesis"] == "uygulanmaz (cari satırda tesis yok)"
    assert "tesis" not in admin.get("/api/suppliers/").json()["basis"]
    sid = j["data"][0]["id"]
    assert admin.get(f"/api/suppliers/{sid}", params={"f": "tesis:100"}).json()["basis"]["tesis"]


def test_tablo_suzgeci_ve_siralama_dort_tablo(ortam, db_path):  # noqa: F811
    admin, _ = ortam
    _tesis_ekle(db_path)
    _karisik(db_path)
    _talep(db_path)
    c = sqlite3.connect(db_path); c.execute("UPDATE quotes SET tesis_id = 100 WHERE company_id = ?", (A,)); c.commit(); c.close()
    for tablo in ("kalemler", "siparisler", "teklifler", "talepler"):
        kat = admin.get(f"/api/tablolar/{tablo}/sutunlar").json()
        s = next(x for x in kat["sutunlar"] if x["anahtar"] == "tesis")
        assert s["filtrelenir"] and s["siralanir"], tablo
    uc = {"kalemler": ("/api/orders/items", {"limit": 500}), "siparisler": ("/api/orders/", {"page_size": 500}),
          "teklifler": ("/api/quotes/comparisons", {"page_size": 500}), "talepler": ("/api/talepler/", {"page_size": 500})}
    for tablo, (yol, q) in uc.items():
        r = admin.get(yol, params={**q, "siralama": "tesis:asc"})
        assert r.status_code == 200, (tablo, r.text[:200])
    etiket = next(r["tesis"] for r in admin.get("/api/orders/items", params={"limit": 500}).json()["data"] if r["tesis"])
    r = admin.get("/api/orders/items", params={"limit": 500, "tf": f"tesis:in:{json.dumps([etiket])[1:-1].strip(chr(34))}"})
    assert r.status_code == 200, r.text[:200]
    assert r.json()["data"] and all(x["tesis"] == etiket for x in r.json()["data"])


def test_kapi_kapali_sutun_yok_alan_bos(ortam, db_path):  # noqa: F811
    admin, _ = ortam
    _tesis_ekle(db_path)
    _kapat(db_path)
    for tablo in ("kalemler", "siparisler", "teklifler", "talepler"):
        kat = admin.get(f"/api/tablolar/{tablo}/sutunlar").json()
        assert "tesis" not in {x["anahtar"] for x in kat["sutunlar"]}, tablo
    for yol, q in (("/api/orders/", {"page_size": 500}), ("/api/orders/items", {"limit": 500})):
        rows = admin.get(yol, params=q).json()["data"]
        assert rows and all(r["tesis_id"] is None and r["tesis"] is None for r in rows), yol


# ── Detay uçları, arama, kısıtlı kullanıcı ──────────────────────────────────────────────────────────────────────────────
# Tesis kodu ayırt edilebilir: `02` tarih içinde de geçer, sızıntı taraması yanlış yakalardı.
GIZLI = ("KODA2GIZLI", "ADA2GIZLI", "KODB1GIZLI", "ADB1GIZLI")
A1_ETIKET = "A01 / 01 - TESISA1ADI"
A2_ETIKET = "A01 / KODA2GIZLI - ADA2GIZLI"
B1_ETIKET = "B02 / KODB1GIZLI - ADB1GIZLI"


def _tohum(db_path):
    """Çekirdek tohumu üstüne: ürün 1'in A serisi A1 + A2 + boş; A1'de tek tesisli sipariş 6; T-KAR iki tesisli teklif grubu."""
    c = sqlite3.connect(db_path)
    for tid, kod, ad in ((A2, "KODA2GIZLI", "ADA2GIZLI"), (B1, "KODB1GIZLI", "ADB1GIZLI")):
        c.execute("UPDATE tesisler SET tesis_kodu = ?, tesis_anahtari = ?, aciklama = ? WHERE id = ?", (kod, kod, ad, tid))
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_type, currency, "
              "exchange_rate, source) VALUES(6, 'UYD-6', ?, 1, '2025-03-01', 'PO001', 'TRY', 1.0, 'SA')", (A,))
    for sid, tesis, fiyat in ((6, A1, 12), (2, A2, 11), (3, None, 13)):
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
                  "tesis_id) VALUES(?, 1, 1, 'AD', ?, ?, ?, ?)", (sid, fiyat, fiyat, fiyat, tesis))
    T.basliklari_turet(c, [2, 3, 6])
    c.execute("UPDATE purchase_orders SET buyer = 'ALICI ORTAK' WHERE id IN (1, 2, 6)")
    c.execute("UPDATE order_items SET promised_date = '2020-01-15'")     # gecikmiş kuyruğu dolu olsun
    for ted, tesis, fiyat in ((1, A1, 10), (2, A2, 9)):
        c.execute("INSERT INTO quotes(rfq_no, internal_req_no, internal_req_key, supplier_id, company_id, product_id, price, "
                  "quantity, currency, quote_date, tesis_id) VALUES('RFQ-KAR', 'T-KAR', 'TKAR', ?, ?, 1, ?, 1, 'TRY', "
                  "'2025-02-01', ?)", (ted, A, fiyat, tesis))
    c.commit()
    c.close()


def _degerler(x, ad):
    if isinstance(x, dict):
        for k, v in x.items():
            if k == ad:
                yield v
            yield from _degerler(v, ad)
    elif isinstance(x, list):
        for v in x:
            yield from _degerler(v, ad)


def _kalem(db_path, siparis):
    c = sqlite3.connect(db_path)
    try:
        return c.execute("SELECT id FROM order_items WHERE order_id = ? AND product_id = 1", (siparis,)).fetchone()[0]
    finally:
        c.close()


def _kisi(c):
    return c.get("/api/ekip/ozet", params={"rol": "satinalmaci"}).json()["kisiler"][0]["kisi_id"]


def _grup_tkar(c):
    return next(g for g in c.get("/api/quotes/comparisons", params={"page_size": 500}).json()["data"]
                if g["internal_req_no"] == "T-KAR")


def _detay_uclari(c, db_path):
    """Bu görevde tesis alanı eklenen uçlar."""
    return [("/api/talepler/1", {}), ("/api/talepler/4", {}), ("/api/analytics/product/1", {}),
            ("/api/analytics/product/1/siparisler", {}), ("/api/products/1/teklifler", {}),
            ("/api/products/1/fiyat-gecmisi", {}), (f"/api/icgoru/kalem/{_kalem(db_path, 6)}/fiyat-dagilimi", {}),
            (f"/api/icgoru/firma/{A}/profil", {}), (f"/api/ekip/kisi/{_kisi(c)}", {"rol": "satinalmaci"}),
            ("/api/bulgular/", {}), ("/api/suppliers/1", {}), ("/api/ara", {"q": "UYD"})]


def test_detay_uclari_tesis_tasir(api, db_path):  # noqa: F811
    _tohum(db_path)
    talep = api.get("/api/talepler/4").json()["talep"]
    assert (talep["tesis_id"], talep["tesis_durumu"], talep["tesis"]) == (None, "karisik", "Karışık")
    talep = api.get("/api/talepler/1").json()["talep"]
    assert (talep["tesis_id"], talep["tesis_durumu"], talep["tesis"]) == (A1, "tek", A1_ETIKET)

    beklenen = {1: A1_ETIKET, 6: A1_ETIKET, 2: A2_ETIKET, 3: None, 5: B1_ETIKET}
    satirlar = api.get("/api/analytics/product/1/siparisler").json()["data"]
    assert {s["id"]: s["tesis"] for s in satirlar} == beklenen
    assert {s["id"]: s["tesis"] for s in api.get("/api/analytics/product/1").json()["recent_orders"]} == beklenen

    teklif = api.get("/api/products/1/teklifler").json()["data"]
    assert {s["tesis"] for s in teklif if s["rfq_no"] == "RFQ-KAR"} == {A1_ETIKET, A2_ETIKET}

    seriler = {s["firma_id"]: s for s in api.get("/api/products/1/fiyat-gecmisi").json()["seriler"]}
    assert [(t["tesis"], t["alim"]) for t in seriler[A]["tesisler"]] == [
        (A1_ETIKET, 2), (A2_ETIKET, 1), (T.ATANMAMIS_ETIKET, 1)]
    assert sum(t["alim"] for t in seriler[A]["tesisler"]) == seriler[A]["ozet"]["alim"]
    assert [(t["tesis_id"], t["alim"]) for t in seriler[B]["tesisler"]] == [(B1, 1)]

    noktalar = api.get(f"/api/icgoru/kalem/{_kalem(db_path, 6)}/fiyat-dagilimi").json()["noktalar"]
    assert noktalar and next(n for n in noktalar if n["kalem_id"] == _kalem(db_path, 6))["tesis"] == A1_ETIKET

    profil = api.get(f"/api/icgoru/firma/{A}/profil").json()
    assert {t["tesis"] for t in profil["tesisler"]} == {A1_ETIKET, A2_ETIKET, T.ATANMAMIS_ETIKET}
    assert sum(t["kalem"] for t in profil["tesisler"]) == profil["harcama"]["kalem"]

    isler = api.get(f"/api/ekip/kisi/{_kisi(api)}", params={"rol": "satinalmaci"}).json()["isler"]["satirlar"]
    assert {s["no"]: s["tesis"] for s in isler} == {"UYD-1": "Karışık", "UYD-2": A2_ETIKET, "UYD-6": A1_ETIKET}


def test_tedarikci_kirilimi_toplami_tutar_cari_tesissiz(api, db_path):  # noqa: F811
    _tohum(db_path)
    j = api.get("/api/suppliers/1").json()
    satir = {f["company_id"]: f for f in j["company_breakdown"]}
    assert {t["tesis"] for t in satir[A]["tesis_kirilimi"]} == {A1_ETIKET, A2_ETIKET, T.ATANMAMIS_ETIKET}
    assert [t["tesis_id"] for t in satir[B]["tesis_kirilimi"]] == [B1]
    for f in j["company_breakdown"]:
        assert sum(t["total_spend"] for t in f["tesis_kirilimi"]) == pytest.approx(f["total_spend"])
    assert sum(t["total_spend"] for t in j["tesis_breakdown"]) == pytest.approx(j["total_spend"])
    assert {t["company_id"] for t in j["tesis_breakdown"]} == {A, B}
    assert "tesis_kirilimi_kurali" in j["basis"]
    assert j["cari_satirlari"] and all(c["tesis_id"] is None and c["tesis"] is None for c in j["cari_satirlari"])


def test_bulgu_kaniti_siparis_satiri_tesis_tasir(api, db_path):  # noqa: F811
    _tohum(db_path)
    satirlar = [{"cekmece": {"kind": "siparis", "id": i}} for i in (1, 2, 3)]
    conn = get_db()
    try:
        _siparis_kimligi_ekle(conn, [{"kanit": {"satirlar": satirlar}}])
    finally:
        conn.close()
    assert [(s["firma_kodu"], s["tesis_id"], s["tesis"]) for s in satirlar] == [
        ("A01", None, "Karışık"), ("A01", A2, A2_ETIKET), ("A01", None, None)]


def test_kapi_kapali_detay_uclari_ek_alan_bos(api, db_path):  # noqa: F811
    _tohum(db_path)
    _kapat(db_path)
    for yol, q in _detay_uclari(api, db_path):
        r = api.get(yol, params=q)
        assert r.status_code == 200, (yol, r.text[:200])
        j = r.json()
        for ad in ("tesis_id", "tesis", "tesis_durumu"):
            assert all(v is None for v in _degerler(j, ad)), (yol, ad)
        for ad in ("tesisler", "tesis_breakdown", "tesis_kirilimi"):
            assert all(v == [] for v in _degerler(j, ad)), (yol, ad)
    assert api.get("/api/suppliers/1").json()["tesis_breakdown"] == []


def test_kisitli_kullanici_obur_tesis_hicbir_yanitta_yok(api, db_path):  # noqa: F811
    _tohum(db_path)
    iz = _kisitli(api, "izle_p6", [A], tesisler=[A1], tesis_firmalari=[],
                  ekranlar=sorted(set(YP.TUM_ANAHTARLAR) - {"ayarlar", "iceri_aktar", "tanimlar"}))[0]
    grup = _grup_tkar(iz)
    uclar = [("/api/orders/", {"page_size": 500}), ("/api/orders/items", {"limit": 500}), ("/api/talepler/", {"page_size": 500}),
             ("/api/quotes/comparisons", {"page_size": 500}), (f"/api/quotes/comparisons/{grup['key']}", {}),
             ("/api/suppliers/1/teklifler", {}), ("/api/acik-siparisler/liste", {"kuyruk": "gecikmis"}),
             ("/api/ara", {"q": "UYD, RFQ, TEDORTAK, URUN, 01"})] + _detay_uclari(iz, db_path)
    for yol, q in uclar:
        r = iz.get(yol, params=q)
        assert r.status_code == 200, (yol, r.text[:200])
        for isaret in GIZLI:
            assert isaret not in r.text, (yol, isaret)
        assert set(_degerler(r.json(), "tesis_id")) <= {A1, None}, yol
    # boş yanıt "sızıntı yok" sayılmasın: uçlar A1'i gerçekten döndürür
    for yol in ("/api/orders/items", "/api/talepler/1", "/api/quotes/comparisons", f"/api/quotes/comparisons/{grup['key']}",
                "/api/analytics/product/1", "/api/analytics/product/1/siparisler", "/api/products/1/teklifler",
                "/api/products/1/fiyat-gecmisi", f"/api/icgoru/kalem/{_kalem(db_path, 6)}/fiyat-dagilimi",
                f"/api/icgoru/firma/{A}/profil", "/api/suppliers/1"):
        assert A1_ETIKET in iz.get(yol).text, yol
    assert iz.get("/api/acik-siparisler/liste", params={"kuyruk": "gecikmis"}).json()["satirlar"]
    assert A1_ETIKET in iz.get("/api/ara", params={"q": "UYD-6"}).text
    isler = iz.get(f"/api/ekip/kisi/{_kisi(iz)}", params={"rol": "satinalmaci"}).json()["isler"]["satirlar"]
    assert {s["no"]: s["tesis"] for s in isler}["UYD-6"] == A1_ETIKET
    # kısıtlı seride ve firma kökünde yalnız kendi tesisi; atanmamış kalem kapsam dışı olduğundan kova da yok
    seri = iz.get("/api/products/1/fiyat-gecmisi").json()["seriler"]
    assert [[(t["tesis"], t["alim"]) for t in s["tesisler"]] for s in seri] == [[(A1_ETIKET, 2)]]
    assert [t["tesis_id"] for t in iz.get(f"/api/icgoru/firma/{A}/profil").json()["tesisler"]] == [A1]


def test_karisik_teklif_grubu_kisitliya_kendi_etiketi(api, db_path):  # noqa: F811
    _tohum(db_path)
    g = _grup_tkar(api)
    assert (g["tesis_id"], g["tesis_durumu"], g["tesis"]) == (None, "karisik", "Karışık")
    a1 = _kisitli(api, "izle_k1", [A], tesisler=[A1], tesis_firmalari=[])[0]
    a2 = _kisitli(api, "izle_k2", [A], tesisler=[A2], tesis_firmalari=[])[0]
    g = _grup_tkar(a1)        # başlık görünen tekliflerden kurulur: kısıtlıda tek tesise iner, öbür tesis ima edilmez
    assert (g["tesis_id"], g["tesis_durumu"], g["tesis"]) == (A1, "tek", A1_ETIKET)
    g = _grup_tkar(a2)
    assert (g["tesis_id"], g["tesis_durumu"], g["tesis"]) == (A2, "tek", A2_ETIKET)


def test_teklif_grubu_onbellegi_bayat_etiket_tutmaz(api, db_path, monkeypatch):  # noqa: F811
    _tohum(db_path)
    kur = Q._karsilastirmalar
    sayac = []
    monkeypatch.setattr(Q, "_karsilastirmalar", lambda *a, **k: (sayac.append(1), kur(*a, **k))[1])
    iz = _kisitli(api, "izle_o1", [A], tesisler=[A1], tesis_firmalari=[])[0]
    assert _grup_tkar(api)["tesis"] == "Karışık"
    once = len(sayac)
    assert once and _grup_tkar(api)["tesis"] == "Karışık" and len(sayac) == once       # ikinci istek önbellekten
    assert _grup_tkar(iz)["tesis"] == A1_ETIKET and _grup_tkar(api)["tesis"] == "Karışık"    # kapsam anahtarda: birbirine sızmaz
    c = sqlite3.connect(db_path)
    c.execute("UPDATE tesisler SET aciklama = 'YENIAD' WHERE id = ?", (A1,))     # ad değişimi önbelleği düşürür
    c.commit()
    c.close()
    assert _grup_tkar(iz)["tesis"] == "A01 / 01 - YENIAD"
    _kapat(db_path)
    for k in (api, iz):
        g = _grup_tkar(k)
        assert (g["tesis_id"], g["tesis_durumu"], g["tesis"]) == (None, None, None)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE settings SET value = 'acik' WHERE key = 'tesis_boyutu'")
    c.commit()
    c.close()
    assert _grup_tkar(api)["tesis"] == "Karışık" and _grup_tkar(iz)["tesis"] == "A01 / 01 - YENIAD"


def _tesis_sonuclari(c, q):
    r = c.get("/api/ara", params={"q": q, "tur": "tesis", "limit": 50})
    assert r.status_code == 200, r.text[:200]
    return [s for g in r.json()["gruplar"] for s in g["sonuclar"]]


def test_tesis_arama_turu_firma_kodlu_yetkili_kapili(api, db_path):  # noqa: F811
    # Çıplak kod iki firmanın tesisini iki ayrı satır getirir (tohumda A1 ve B1 kodu `01`)
    ilk = _tesis_sonuclari(api, "01")[:2]
    assert sorted(s["baslik"] for s in ilk) == ["A01 / 01 - TESISA1ADI", "B02 / 01 - TESISB1ADI"]
    assert {s["tesis_id"] for s in ilk} == {A1, B1} and {s["hedef"]["cekmece"]["id"] for s in ilk} == {A1, B1}
    assert all(s["hedef"]["cekmece"]["kind"] == "tesis" and s["tesis"] == s["baslik"] for s in ilk)
    assert [s["tesis_id"] for s in _tesis_sonuclari(api, "tesis: TESISA2ADI")] == [A2]
    assert api.get("/api/ara", params={"q": "tesis: TESISA2ADI"}).json()["gruplar"][0]["tur"] == "tesis"

    a1 = _kisitli(api, "izle_a1p", [A], tesisler=[A1], tesis_firmalari=[])[0]
    assert [s["tesis_id"] for s in _tesis_sonuclari(a1, "01")] == [A1]
    assert _tesis_sonuclari(a1, "TESISA2ADI") == [] and _tesis_sonuclari(a1, "TESISB1ADI") == []
    gruplar = a1.get("/api/ara", params={"q": "TESISA2ADI"}).json()["gruplar"]
    assert "TESISA2ADI" not in json.dumps(gruplar)
    # Dizin önbelleği kapsama bağlı: yöneticinin az önce kurduğu dizin kısıtlıya dönmedi, kısıtlınınki de yöneticiye dönmez
    assert A2 in {s["tesis_id"] for s in _tesis_sonuclari(api, "01")}
    b1 = _kisitli(api, "izle_b1p", [B], tesisler=[B1], tesis_firmalari=[])[0]
    assert [s["tesis_id"] for s in _tesis_sonuclari(b1, "01")] == [B1]

    siparis = lambda c, no: next(s for g in c.get("/api/ara", params={"q": no, "tur": "siparis"}).json()["gruplar"]
                                 for s in g["sonuclar"] if s["baslik"] == no)
    s = siparis(api, "UYD-1")
    assert (s["firma_kodu"], s["tesis_id"], s["tesis_durumu"], s["tesis"]) == ("A01", None, "karisik", "Karışık")
    assert siparis(api, "UYD-2")["tesis_id"] == A2 and siparis(a1, "UYD-1")["tesis"] == "Karışık"

    _kapat(db_path)
    assert _tesis_sonuclari(api, "01") == []
    j = api.get("/api/ara", params={"q": "tes"}).json()
    assert "tesis" not in {e["tur"] for e in j["etiketler"]} | {o["tur"] for o in j["oneriler"]} | {g["tur"] for g in j["gruplar"]}
    assert siparis(api, "UYD-2")["tesis"] is None and siparis(api, "UYD-2")["tesis_id"] is None
