"""
Tur 7 · TEK KAZANAN TANIMI + tedarikçi çekmecesi uçları (Teklifler M3, Fiyat endeksi M4, Zenginlik M5).

KAPI kararları: kazanan tanımı TEK — quotes.compute_comparisons (grup = firma + talep no + ürün) + quotes.tedarikci_sonucu;
tedarikçi Teklifler listesi, içgörü `teklif_kazanim` ve Portföy kazanımı AYNI sayıyı söyler. Oran = Kazandı ÷ (Kazandı +
Elendi + Bölündü); Belirsiz ve Siparişe bağlanamadı ayrı sayaç (paydada değil). Veri uydurma (gerçek ad/kod yok).

Tedarikçi 1'in (S1) grupları:
- G1  (F1, T1, ürün 10): S1 100 · S2 110 · S3 120; sipariş S1'e 100            → S1 Kazandı (kimlik)
- G2  (F1, T2, ürün 10): S1 105 · S2 95; sipariş S2'ye 95                      → S1 Elendi, fark +10,53, sıra 2
- G3  (F1, T3, ürün 11): S1 50 · S3 55 · S2 52; sipariş S1 ve S3'e bölündü      → S1 Bölündü · S2 Belirsiz (siparişte yok)
- G4  (F1, T4, ürün 10): S1 100 · S2 90; sipariş yok                           → S1 Siparişe bağlanamadı
- G5  (F1, T5, ürün 10): S1 200 · S3 220; sipariş teklif vermeyen S4'e 150      → S1 Belirsiz (kazanan bulunamadı)
- G6  (F1, T6, ürün 12): S1 10 EUR · S2 300 TL; sipariş S2'ye 300 TL           → S1 Elendi, fark YOK (para birimi farklı)
- G7  (F1, T7, ürün 10): S1 1500 · S2 100 · S3 100; sipariş S2'ye 100          → S1 Elendi, 10× şüpheli: fark/sıra YOK
- G8  (F2, T1, ürün 10): S1 500 · S2 400; F2 siparişi S2'ye 400                → S1 Elendi (F1'in T1 siparişi KARIŞMAZ)
- G9  (F1, T9, ürün 11): S1 40 · S2 45; sipariş S1'e 42                        → S1 Kazandı (sipariş tekliften %5 yüksek)
- G10 (F2, T9, ürün 11): S1 45; F2'de T9 siparişi yok (F1'de S1'e var)          → S1 Siparişe bağlanamadı (karışmaz)
S1 (yönetici): Kazandı 2 · Elendi 4 · Bölündü 1 · bağlanamadı 2 · Belirsiz 1 → 10 grup, payda 7, oran %28,57.
F1'e yetkili izleyici: G8, G10 görünmez → 8 grup, payda 6, oran %33,33.
"""
import math
import sqlite3

import pytest
from fastapi.testclient import TestClient
from tests.test_firma_yetki_detektor import _kural_ver  # Tur 35-A: eski PUT /veri-yetkisi yerine profil düzenlemesi

F1, F2 = 1, 2


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _seed(db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'01','Firma Bir'),(2,'02','Firma Iki')")
    c.execute("INSERT INTO suppliers(id, name, vkn) VALUES(1,'Ted Bir',NULL),(2,'Ted Iki','2000000002'),(3,'Ted Uc',NULL),"
              "(4,'Ted Dort','4000000004'),(5,'Ted Bes',NULL)")
    c.execute("INSERT INTO product_categories(id, name, parent_id) VALUES(1,'Kok Kategori',NULL),(2,'Alt',1)")
    c.execute("INSERT INTO products(id, code, name, category_id) VALUES(10,'U-10','Vida',2),(11,'U-11','Somun',2),"
              "(12,'U-12','Pul',1)")

    def q(company, req, product, sup, price, cur="TL", date="2026-02-01"):
        c.execute("INSERT INTO quotes(company_id, internal_req_no, product_id, supplier_id, price, quantity, currency, "
                  "quote_date) VALUES(?,?,?,?,?,1,?,?)", (company, req, product, sup, price, cur, date))

    oid = [0]

    def order(company, req, sup, product, price, cur="TL", date="2026-02-10", qty=1):
        oid[0] += 1
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
                  "exchange_rate, internal_req_no, order_type) VALUES(?,?,?,?,?,?,1.0,?,'PO001')",
                  (oid[0], f"S{oid[0]}", company, sup, date, cur, req))
        c.execute("INSERT INTO order_items(order_id, product_id, unit_price, quantity, amount_excl_tax) "
                  "VALUES(?,?,?,?,?)", (oid[0], product, price, qty, price * qty))

    q(F1, "T1", 10, 1, 100); q(F1, "T1", 10, 2, 110); q(F1, "T1", 10, 3, 120); order(F1, "T1", 1, 10, 100)
    q(F1, "T2", 10, 1, 105); q(F1, "T2", 10, 2, 95); order(F1, "T2", 2, 10, 95)
    q(F1, "T3", 11, 1, 50); q(F1, "T3", 11, 3, 55); q(F1, "T3", 11, 2, 52)
    order(F1, "T3", 1, 11, 50); order(F1, "T3", 3, 11, 55)
    q(F1, "T4", 10, 1, 100); q(F1, "T4", 10, 2, 90)
    q(F1, "T5", 10, 1, 200); q(F1, "T5", 10, 3, 220); order(F1, "T5", 4, 10, 150)
    q(F1, "T6", 12, 1, 10, "EUR"); q(F1, "T6", 12, 2, 300); order(F1, "T6", 2, 12, 300)
    q(F1, "T7", 10, 1, 1500); q(F1, "T7", 10, 2, 100); q(F1, "T7", 10, 3, 100); order(F1, "T7", 2, 10, 100)
    q(F2, "T1", 10, 1, 500); q(F2, "T1", 10, 2, 400); order(F2, "T1", 2, 10, 400)
    q(F1, "T9", 11, 1, 40); q(F1, "T9", 11, 2, 45); order(F1, "T9", 1, 11, 42)
    q(F2, "T9", 11, 1, 45)
    order(F2, None, 1, 10, 120)                                   # kardeş firma: F2, S1'den ürün 10'u 120'ye aldı
    c.commit()
    c.close()


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    assert admin_client.put("/api/settings/analiz_kazanim_min_talep", json={"value": "1"}).status_code == 200
    return admin_client


def _izleyici(admin, ad, firmalar, kurallar=None):
    from app.main import app
    r = admin.post("/api/auth/users", json={"username": ad, "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == ad)
    _firma_ver(admin, uid, firmalar, tum=False)
    if kurallar:
        _kural_ver(admin, uid, kurallar)
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": ad, "password": "Gecici-1234"}).status_code == 200
    assert c.post("/api/auth/change-password",
                  json={"old_password": "Gecici-1234", "new_password": "Izleyici-T7-2026"}).status_code == 200
    return c


def _get(c, yol, **q):
    r = c.get(yol, params=q)
    assert r.status_code == 200, r.text
    return r.json()


def _satirlar(c, sid=1, **q):
    return {r["key"]: r for r in _get(c, f"/api/suppliers/{sid}/teklifler", page_size=500, **q)["data"]}


def _k(company, req, product):
    return f"{company}_{req}_{product}"


def _icgoru_kazanim(c, sid):
    d = _get(c, f"/api/icgoru/tedarikci/{sid}")
    return next(r for r in d["items"] if r["key"] == "teklif_kazanim")


# ═══ Tek tanım: sonuçlar ═══════════════════════════════════════════════════════════════════════════════════════════

def test_sonuc_turleri_ve_oran_paydasi(ortam):
    d = _get(ortam, "/api/suppliers/1/teklifler")
    assert d["sayac"] == {"tumu": 10, "kazandi": 2, "elendi": 4, "bolundu": 1, "baglanamadi": 2, "belirsiz": 1}
    kz = d["ozet"]["kazanim"]
    # Oran paydası: Kazandı + Elendi + Bölündü (7) — Belirsiz ve bağlanamadı (3) paydada DEĞİL
    assert (kz["payda"], kz["sonucu_bilinmeyen"], kz["oran_pct"]) == (7, 3, round(2 / 7 * 100, 2))
    s = _satirlar(ortam)
    beklenen = {_k(1, "T1", 10): "kazandi", _k(1, "T2", 10): "elendi", _k(1, "T3", 11): "bolundu",
                _k(1, "T4", 10): "baglanamadi", _k(1, "T5", 10): "belirsiz", _k(1, "T6", 12): "elendi",
                _k(1, "T7", 10): "elendi", _k(2, "T1", 10): "elendi", _k(1, "T9", 11): "kazandi",
                _k(2, "T9", 11): "baglanamadi"}
    assert {k: r["sonuc"] for k, r in s.items()} == beklenen


def test_elendi_neden_iddia_etmez_fark_ve_sira(ortam):
    s = _satirlar(ortam)
    g2 = s[_k(1, "T2", 10)]
    assert (g2["fiyat"], g2["kazanan_fiyat"], g2["fark_pct"], g2["sira"], g2["rakip"]) == (105, 95, 10.53, 2, 1)
    assert all(r["elenme_nedeni"] == "bilinmiyor" for r in s.values() if r["sonuc"] == "elendi")
    assert all(r["elenme_nedeni"] is None for r in s.values() if r["sonuc"] != "elendi")
    d = _get(ortam, "/api/suppliers/1/teklifler")
    assert d["elenme_nedeni"]["durum"] == "kilitli" and d["elenme_nedeni"]["anahtar"] == "teklif_durumu"
    assert "pahal" not in str(d).lower()
    g1 = s[_k(1, "T1", 10)]
    assert (g1["fark_pct"], g1["sira"], g1["rakip"], g1["eslesme"]) == (0.0, 1, 2, "supplier")


def test_bolunmus_siparis(ortam):
    s1 = _satirlar(ortam)[_k(1, "T3", 11)]
    assert s1["sonuc"] == "bolundu" and s1["kazanan_fiyat"] is None and s1["fark_pct"] is None
    s3 = _satirlar(ortam, sid=3)[_k(1, "T3", 11)]
    assert s3["sonuc"] == "bolundu"
    s2 = _satirlar(ortam, sid=2)[_k(1, "T3", 11)]        # bölünmüş siparişte yok → kimlik kesin değil
    assert s2["sonuc"] == "belirsiz" and s2["sonuc_neden"] == "split_not_in_order"


def test_siparise_baglanamadi_ve_belirsiz_ayri_sayac(ortam):
    s = _satirlar(ortam)
    g4 = s[_k(1, "T4", 10)]
    assert g4["sonuc"] == "baglanamadi" and g4["kazanan_fiyat"] is None and g4["fark_neden"] == "kazanan_yok"
    g5 = s[_k(1, "T5", 10)]
    assert g5["sonuc"] == "belirsiz" and g5["sonuc_neden"] == "winner_not_quoted"
    # sonucu bilinmeyen grup kayıp sayılmaz: yalnız sayaçta
    k = _icgoru_kazanim(ortam, 1)
    assert "Sonucu bilinmeyen 3 grup" in k["sentence"]


def test_para_birimi_ayri_fark_hesaplanmaz(ortam):
    g6 = _satirlar(ortam)[_k(1, "T6", 12)]
    assert (g6["para_birimi"], g6["kazanan_para_birimi"]) == ("EUR", "TL")
    assert g6["fark_pct"] is None and g6["fark_neden"] == "para_birimi_farkli" and g6["sira"] is None
    d = _get(ortam, "/api/suppliers/1/teklifler")
    assert d["basis"]["para_birimi_grup"] == {"TL": 9, "EUR": 1}


def test_onx_supheli_teklif_farka_ve_siraya_girmez(ortam):
    g7 = _satirlar(ortam)[_k(1, "T7", 10)]
    assert g7["suphe"] == "supheli" and g7["fark_pct"] is None and g7["fark_neden"] == "suphe_10x" and g7["sira"] is None
    z = _get(ortam, "/api/suppliers/1/zenginlik")["elenme_farki"]
    assert z["hesaplanmayan"] == {"para_birimi_farkli": 1, "suphe_10x": 1}


def test_firma_basina_talep_no_serisi_baska_firma_karismaz(ortam):
    s = _satirlar(ortam)
    assert s[_k(2, "T1", 10)]["sonuc"] == "elendi" and s[_k(2, "T1", 10)]["kazanan_fiyat"] == 400
    assert s[_k(2, "T9", 11)]["sonuc"] == "baglanamadi"          # F1'in T9 siparişi (S1'e) F2 teklifine BAĞLANMAZ


# ═══ Tek tanım: üç tüketici aynı sayı ═════════════════════════════════════════════════════════════════════════════

def _uc_tuketici(c, sids=(1, 2, 3, 5)):
    port = {r["supplier_id"]: r for r in _get(c, "/api/analiz/portfoy")["kazanim"]["satirlar"]}
    out = {}
    for sid in sids:
        t = _get(c, f"/api/suppliers/{sid}/teklifler")
        kz = t["ozet"]["kazanim"]
        ic = _icgoru_kazanim(c, sid)
        out[sid] = (kz, ic, port.get(sid))
    return out


def test_uc_tuketici_ayni_sayi(ortam):
    for sid, (kz, ic, p) in _uc_tuketici(ortam).items():
        if not kz["tumu"]:
            assert p is None and ic["status"] == "hesaplanamaz"
            continue
        assert (p["talep"], p["kazanilan"], p["oran_pct"]) == (kz["payda"], kz["kazandi"], kz["oran_pct"]), sid
        assert (p["grup"], p["elendi"], p["bolundu"], p["belirsiz"], p["baglanamadi"]) == (
            kz["tumu"], kz["elendi"], kz["bolundu"], kz["belirsiz"], kz["baglanamadi"]), sid
        assert ic["basis"]["sayac"] == {k: v for k, v in kz.items() if k != "kural"}, sid
        if kz["payda"]:
            assert ic["value"] == kz["oran_pct"] and ic["basis"]["records"] == kz["payda"], sid
    kz, ic, p = _uc_tuketici(ortam)[1]
    assert kz["oran_pct"] == 28.57 and p["oran_pct"] == 28.57 and ic["value"] == 28.57


def test_uc_tuketici_firma_yetkisiyle_ayni_sayi(ortam):
    iz = _izleyici(ortam, "izl_f1", [F1])
    for sid, (kz, ic, p) in _uc_tuketici(iz, (1, 2, 3)).items():
        if kz["tumu"]:
            assert (p["talep"], p["kazanilan"]) == (kz["payda"], kz["kazandi"]) and ic["basis"]["sayac"]["tumu"] == kz["tumu"]
    kz = _uc_tuketici(iz, (1,))[1][0]
    assert (kz["tumu"], kz["kazandi"], kz["elendi"], kz["payda"], kz["oran_pct"]) == (8, 2, 3, 6, 33.33)
    assert all(not k.startswith("2_") for k in _satirlar(iz))
    assert iz.get("/api/suppliers/1/teklifler", params={"company_id": F2}).status_code == 403


# ═══ Liste: süzgeç, sıralama, sayfalama (sunucuda) ════════════════════════════════════════════════════════════════

def test_liste_sonuc_suzgeci_sayaci_degistirmez(ortam):
    d = _get(ortam, "/api/suppliers/1/teklifler", sonuc="elendi")
    assert d["total"] == 4 and {r["sonuc"] for r in d["data"]} == {"elendi"}
    assert d["sayac"]["tumu"] == 10 and d["ozet"]["kazanim"]["oran_pct"] == 28.57
    assert ortam.get("/api/suppliers/1/teklifler", params={"sonuc": "pahali"}).status_code == 400


def test_liste_siralama_ve_sayfalama(ortam):
    d = _get(ortam, "/api/suppliers/1/teklifler", sort_by="fark", sort_dir="desc", page_size=3)
    assert [r["fark_pct"] for r in d["data"]] == [25.0, 10.53, 0.0] and d["total"] == 10
    d2 = _get(ortam, "/api/suppliers/1/teklifler", sort_by="fark", sort_dir="asc", page=4, page_size=3)
    assert [r["fark_pct"] for r in d2["data"]] == [None]            # boş değer yönden bağımsız sonda
    d3 = _get(ortam, "/api/suppliers/1/teklifler", sort_by="bilinmeyen")
    assert d3["basis"]["sort_by"] == "tarih"


def test_kimlik_kismi_uyarisi(ortam):
    k = _get(ortam, "/api/suppliers/1/teklifler")["kimlik"]
    assert k["vkn_var"] is False and k["eslesme"] == "ad" and k["vkn_siz_grup"] == 10 and k["kismi"] is True
    assert k["kimlik_belirsiz"] == 1 and k["kilit"]["anahtar"] == "teklif_vkn_no"
    k2 = _get(ortam, "/api/suppliers/2/teklifler")["kimlik"]
    assert k2["vkn_var"] is True and k2["vkn_siz_grup"] == 0


def test_yetkisiz_ve_olmayan_tedarikci_ayni_404(ortam):
    iz = _izleyici(ortam, "izl_f2", [F2])
    for yol in ("teklifler", "fiyat-endeksi", "zenginlik"):
        a = iz.get(f"/api/suppliers/3/{yol}")         # S3 yalnız F1'de
        b = iz.get(f"/api/suppliers/999999/{yol}")
        assert a.status_code == b.status_code == 404 and a.json() == b.json()


# ═══ Kapsam dışı (sütun kuralı): teklif yokluğu 0 diye iddia edilmez ═══════════════════════════════════════════════

def test_sutun_kurali_altinda_teklif_kapsam_disi(kapali_tablolar, ortam):
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    iz = _izleyici(ortam, "izl_kural", [F1], [{"field": "evrak_tipi", "values": ["PO001"]}])
    d = _get(iz, "/api/suppliers/1/teklifler")
    assert d["total"] is None and d["sayac"] is None and d["ozet"] is None and d["kapsam_disi"]["tur"] == "teklif"
    z = _get(iz, "/api/suppliers/1/zenginlik")
    assert z["elenme_farki"]["durum"] == z["sadakat"]["durum"] == "kapsam_disi"
    assert z["cuzdan_payi"]["durum"] == "hesaplandi"                  # sipariş dayanaklı blok kuraldan etkilenmez
    k = _icgoru_kazanim(iz, 1)
    assert k["status"] == "hesaplanamaz" and k["reason"].startswith("veri yetkiniz teklif")
    p = _get(iz, "/api/analiz/portfoy")["kazanim"]
    assert p["satirlar"] is None and p["kapsam_disi"]["tur"] == "teklif"


# ═══ M5 zenginlik ═════════════════════════════════════════════════════════════════════════════════════════════════

def test_zenginlik_elenme_dagilimi_sadakat_kardes_cuzdan(ortam):
    z = _get(ortam, "/api/suppliers/1/zenginlik")
    e = z["elenme_farki"]
    assert e["elenen_grup"] == 4 and e["hesaplanan"] == 2
    assert {k["aralik"]: k["grup"] for k in e["kovalar"]} == {"≤ %2": 0, "%2–5": 0, "%5–10": 0, "%10–20": 1, "> %20": 1}
    assert e["medyan_pct"] == pytest.approx((10.53 + 25.0) / 2, abs=0.01)
    s = z["sadakat"]
    assert (s["kazanilan_grup"], s["olculen"], s["teklif_fiyatiyla"], s["teklif_ustu"]) == (2, 2, 1, 1)
    assert s["sapanlar"][0]["fark_pct"] == 5.0
    kd = z["kardes"]
    assert kd["durum"] == "hesaplandi" and kd["satirlar"][0]["fark_pct"] == 20.0
    c = z["cuzdan_payi"]
    assert c["durum"] == "hesaplandi" and c["satirlar"][0]["grup"] == "Kok Kategori"
    # S1: 100 + 50 + 42 + 120 = 312 · diğerleri: 95 + 55 + 150 + 300 + 100 + 400 = 1100
    assert c["satirlar"][0]["pay_pct"] == round(312 / 1412 * 100, 2) and c["satirlar"][0]["alternatif_tedarikci"] == 3
    assert z["kilitli"][0]["anahtar"] == "teklif_durumu"


def test_zenginlik_teklifsiz_tedarikci_sifir_yazmaz(ortam):
    z = _get(ortam, "/api/suppliers/4/zenginlik")                    # S4: siparişi var, teklifi yok
    assert z["elenme_farki"]["durum"] == "hesaplanamaz" and "medyan_pct" not in z["elenme_farki"]
    t = _get(ortam, "/api/suppliers/4/teklifler")
    assert t["sayac"]["tumu"] == 0 and t["ozet"]["kazanim"]["oran_pct"] is None      # %0 yazılmaz


# ═══ M4 sepet endeksi ═════════════════════════════════════════════════════════════════════════════════════════════

def _kalem(ay, fiyat, tl):
    return {"approval_date": f"2026-{ay:02d}-10", "donem_tarihi": f"2026-{ay:02d}-10", "unit_price": fiyat,
            "quantity": 1, "tl": tl}   # T24A: kalem dönem tarihini taşır


def test_sepet_endeksi_tutar_agirlikli_zincir_bosluk_koprulenmez():
    from app.routers.analiz_ekranlari import sepet_endeksi
    aylar = ["2026-01", "2026-02", "2026-03", "2026-04"]
    temiz = {
        ("A", "TL", None): [_kalem(1, 100, 1000), _kalem(2, 110, 1100), _kalem(3, 110, 1100), _kalem(4, 121, 1210)],
        ("B", "TL", None): [_kalem(1, 10, 100), _kalem(2, 10, 100), _kalem(3, 10, 100), _kalem(4, 10, 100)],
        ("C", "TL", None): [_kalem(1, 50, 500), _kalem(2, 50, 500), _kalem(4, 50, 500)],          # Mart'ta yok → Mart 2 çift
        ("D", "TL", None): [_kalem(1, 1, 10), _kalem(2, 100, 1000)],                             # 10×'u aşan ay oranı hariç
    }
    e = sepet_endeksi(temiz, aylar)
    w = (1000 + 1100) / 2
    subat = 100 * math.exp(w * math.log(1.1) / (w + 100 + 500))
    assert e["degerler"][0] == 100.0 and e["degerler"][1] == pytest.approx(subat, abs=1e-3)
    assert e["cift"][1] == 3 and e["suphe_disi_oran"] == 1
    assert e["degerler"][2] is None and e["cift"][2] == 2                          # en az 3 çift; köprü yok
    w2 = (1100 + 1210) / 2                                                         # Nisan Şubat'a bağlanır
    assert e["degerler"][3] == pytest.approx(subat * math.exp(w2 * math.log(1.1) / (w2 + 100 + 500)), abs=1e-3)
    assert e["en_buyuk_katki"][1]["product_id"] == "A"
    assert e["durum"] == "hesaplandi" and e["hesaplanan_ay"] == 2


def test_sepet_endeksi_cift_yetersiz_cizilmez():
    from app.routers.analiz_ekranlari import sepet_endeksi
    e = sepet_endeksi({("A", "TL", None): [_kalem(1, 10, 10), _kalem(2, 12, 12)], ("B", "TL", None): [_kalem(1, 5, 5), _kalem(2, 5, 5)]},
                      ["2026-01", "2026-02"])
    assert e["durum"] == "yetersiz" and e["son"] is None and e["degisim_pct"] is None
    assert e["urun_degisimleri"][0]["degisim_pct"] == 20.0


def test_fiyat_endeksi_ucu(ortam):
    e = _get(ortam, "/api/suppliers/1/fiyat-endeksi")
    assert e["aylar"] == ["2026-02"] and e["tedarikci"]["durum"] == "yetersiz" and e["grup"]["degerler"] == [100.0]
    assert e["basis"]["min_cift"] == 3
