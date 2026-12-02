"""Tur 7 t7a — ürün Fiyat geçmişi (M1+M2) ve kalem fiyat dağılımı (M7). Uydurma fixture; gerçek veri YOK.

Tohum (hepsi uydurma):
  Ürün 50 (U50), firma A, TRY — değişim zinciri:
    I1  01-10  100  ×10  Ted Bir  (talep T1; teklif 98 → en ucuz teklif katmanı)
    I2  01-20  102  ×5   Ted Bir  → +%2,0 TAM SINIR: nötr
    I3/I4 02-05 110×4 + 120×1     → aynı gün tek nokta 112 (miktar ağırlıklı), 102'ye +%9,80 kötü
    I5  03-01  5000 ×1            → 10× şüpheli (medyan ~105): ölçek dışı, ortalama/zincir dışı
    I6  05-01  105  ×3            → referans günü (03-01) şüpheli: zincirde yok (nisan boş ay)
    I7  06-01  103  ×2            → 105'e −%1,90 nötr (son alım; içgörü ile aynı değer)
    I8  06-15  104  ×1  evrak tipi GIZLI-TIP → kuralsız izleyicide SON alım (+%0,97 nötr); sütun kuralında görünmez
  Teklif: T1 talebinde 98 (Ted Iki) ve 101 — I1 talep bağıyla, diğerleri onaydan önceki teklif penceresiyle (365 gün)
  Ürün 50, firma A, EUR: I9 02-01 3,0 · I10 03-01 3,3  → AYRI seri
  Ürün 50, firma C, TRY: I11 04-01 108 (kardeş firma; kalem dağılımında)
  Ürün 50, firma B (gizli), TRY: I12 777777 — izleyiciye ASLA
  Ürün 51 firma A tek alım (I13) · ürün 52 firma A 2 alım teklifsiz (I14, I15) · ürün 53 firma A KG×2 + birim boş ×1
  Ürün 54 yalnız firma B (izleyici → 404) · ürün 55 firma C 2 alım (C'nin teklif dökümü yok)
  Ürün 56 firma A: I22 1 (10× şüpheli) → I23 100 (önceki TEMİZ alım yok) → I24 105 → I25 102
"""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.test_firma_yetki_detektor import _giris, _izleyici_ac, _kural_ver

A, B, C = 1, 2, 3


def _seed(db_path):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'A1','Firma A'),(2,'B2','GIZLI-B-FIRMA'),(3,'C3','Firma C')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'Ted Bir'),(2,'Ted Iki'),(3,'GIZLI-B-TED')")
    x("INSERT INTO products(id, code, name) VALUES(50,'U50','Deneme film'),(51,'U51','Tek alim'),"
      "(52,'U52','Teklifsiz'),(53,'U53','Birimli'),(54,'GIZLI-B-URUN','Gizli'),(55,'U55','C urunu'),"
      "(56,'U56','Once supheli')")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
          "order_type, internal_req_no, source) VALUES(?,?,?,?,?,?,?,?,?,'SA')")
    oi = ("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, unit, "
          "delivery_status, invoice_status) VALUES(?,?,?,?,?,?,?,'OK','OK')")
    siparisler = [  # (po, firma, ted, tarih, pb, kur, tip, talep)
        (1, A, 1, '2025-01-10', 'TRY', 1.0, 'PO001', 'T1'), (2, A, 1, '2025-01-20', 'TRY', 1.0, 'PO001', None),
        (3, A, 2, '2025-02-05', 'TRY', 1.0, 'PO001', None), (5, A, 1, '2025-03-01', 'TRY', 1.0, 'PO001', None),
        (6, A, 2, '2025-05-01', 'TRY', 1.0, 'PO001', None), (7, A, 1, '2025-06-01', 'TRY', 1.0, 'PO001', None),
        (8, A, 1, '2025-06-15', 'TRY', 1.0, 'GIZLI-TIP', None), (9, A, 2, '2025-02-01', 'EUR', 35.0, 'PO001', None),
        (10, A, 2, '2025-03-01', 'EUR', 36.0, 'PO001', None), (11, C, 2, '2025-04-01', 'TRY', 1.0, 'PO001', None),
        (12, B, 3, '2025-04-01', 'TRY', 1.0, 'PO001', 'GIZLI-B-TALEP'), (13, A, 1, '2025-03-12', 'TRY', 1.0, 'PO001', None),
        (14, A, 1, '2025-02-10', 'TRY', 1.0, 'PO001', None), (15, A, 1, '2025-03-10', 'TRY', 1.0, 'PO001', None),
        (16, A, 1, '2025-02-11', 'TRY', 1.0, 'PO001', None), (17, A, 1, '2025-02-12', 'TRY', 1.0, 'PO001', None),
        (18, A, 1, '2025-02-13', 'TRY', 1.0, 'PO001', None), (19, B, 3, '2025-02-13', 'TRY', 1.0, 'PO001', None),
        (20, C, 2, '2025-02-13', 'TRY', 1.0, 'PO001', None), (21, C, 2, '2025-03-13', 'TRY', 1.0, 'PO001', None),
        (22, A, 1, '2025-08-01', 'TRY', 1.0, 'PO001', None), (23, A, 1, '2025-08-02', 'TRY', 1.0, 'PO001', None),
        (24, A, 1, '2025-08-03', 'TRY', 1.0, 'PO001', None), (25, A, 1, '2025-08-04', 'TRY', 1.0, 'PO001', None),
    ]
    for (i, f, t, d, pb, kur, tip, talep) in siparisler:
        x(po, (i, f'SIP-{i}', f, t, d, pb, kur, tip, talep))
    kalemler = [  # (id, po, ürün, miktar, fiyat, birim)
        (1, 1, 50, 10, 100, None), (2, 2, 50, 5, 102, None), (3, 3, 50, 4, 110, None), (4, 3, 50, 1, 120, None),
        (5, 5, 50, 1, 5000, None), (6, 6, 50, 3, 105, None), (7, 7, 50, 2, 103, None), (8, 8, 50, 1, 104, None),
        (9, 9, 50, 10, 3.0, None), (10, 10, 50, 10, 3.3, None), (11, 11, 50, 7, 108, None),
        (12, 12, 50, 1, 777777, None), (13, 13, 51, 2, 40, None), (14, 14, 52, 1, 10, None), (15, 15, 52, 1, 11, None),
        (16, 16, 53, 1, 20, 'KG'), (17, 17, 53, 1, 21, 'kg'), (18, 18, 53, 1, 19, None), (19, 19, 54, 1, 777777, None),
        (20, 20, 55, 1, 60, None), (21, 21, 55, 1, 61, None),
        (22, 22, 56, 1, 1, None), (23, 23, 56, 1, 100, None), (24, 24, 56, 1, 105, None), (25, 25, 56, 1, 102, None),
    ]
    for (i, p, u, q, f, b) in kalemler:
        x(oi, (i, p, u, q, f, f * q, b))
    x("INSERT INTO quotes(id, internal_req_no, supplier_id, company_id, product_id, price, currency, quote_date) "
      "VALUES(1,'T1',2,1,50,98,'TRY','2025-01-05'),(2,'T1',1,1,50,101,'TRY','2025-01-06'),"
      "(3,'GIZLI-B-TALEP',3,2,50,777777,'TRY','2025-03-30')")
    c.commit()
    c.close()


def _izleyici(admin, ad, firmalar, kurallar=None):
    uid = _izleyici_ac(admin, ad, firmalar)
    if kurallar:
        _kural_ver(admin, uid, kurallar)
    from app.main import app
    c = TestClient(app)
    _giris(c, ad, "Gecici-1234", "Izleyici-2026-Q")
    return c


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    return admin_client, _izleyici(admin_client, "iz_fg", [A, C])


def _fg(client, pid, kod=200):
    r = client.get(f"/api/products/{pid}/fiyat-gecmisi")
    assert r.status_code == kod, r.text
    return r.json()


def _seri(d, firma, pb):
    return next(s for s in d["seriler"] if s["firma_id"] == firma and s["para_birimi"] == pb)


def _gun(s, tarih):
    return next(g for g in s["degisim"] if g["tarih"] == tarih)


def _birimli_50(db_path):
    """Tur 42 TEK birim kuralı: birimsiz kalem teklifle kıyaslanmaz (unit_unknown). Teklif katmanını sınayan testler
    U50 kalemlerini ve tekliflerini AYNI birimde kurar; ortak _seed birimsiz kalır (test_birim_bilinmiyor_varsayilmaz
    U50'nin birimsiz serisini sınar)."""
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET unit='AD' WHERE product_id=50")
    c.execute("UPDATE quotes SET unit='AD' WHERE product_id=50")
    c.commit()
    c.close()


def test_para_birimi_ayri_seri(ortam, db_path):
    _, iz = ortam
    _birimli_50(db_path)
    d = _fg(iz, 50)
    assert d["para_birimleri"] == ["EUR", "TL"]
    tr, eu = _seri(d, A, "TL"), _seri(d, A, "EUR")
    assert [a["fiyat"] for a in eu["alimlar"]] == [3.0, 3.3]
    assert all(a["fiyat"] > 50 for a in tr["alimlar"])            # EUR fiyatı TRY serisine karışmaz
    assert eu["ozet"]["agirlikli_ort"] == pytest.approx(3.15)       # kura çevrilmez
    # Tur 91-B (karar 2026-11-25): farklı para birimli teklif TL karşılığıyla kıyaslanır — TL teklif (kur 1) EUR kalemin
    # kuruyla EUR serisine de girer; eskiden "teklif_yok" diyordu (para birimi farklı diye)
    assert tr["teklif"]["durum"] == "var" and eu["teklif"]["durum"] == "var"
    assert _gun(eu, "2025-03-01")["pct"] == pytest.approx(10.0)


def test_10x_supheli_olcek_disinda(ortam):
    _, iz = ortam
    s = _seri(_fg(iz, 50), A, "TL")
    i5 = next(a for a in s["alimlar"] if a["kalem_id"] == 5)
    assert i5["sinif"] == "supheli" and i5["medyana_oran"] > 10
    assert s["ozet"]["supheli"] == 1 and s["ozet"]["olcekte"] == 7
    assert all(g["tarih"] != "2025-03-01" for g in s["gunler"])       # ölçeğe ve zincire girmez
    assert all(a["fiyat"] is None or a["fiyat"] < 1000 for a in s["aylik"])
    # ortalama şüphesiz: (100·10 + 102·5 + 110·4 + 120 + 105·3 + 103·2 + 104) / 26
    assert s["ozet"]["agirlikli_ort"] == pytest.approx((1000 + 510 + 440 + 120 + 315 + 206 + 104) / 26, abs=1e-4)
    # KAPI Tur 7: şüpheli 03-01 referans olmaz → 05-01 (105) bir önceki temiz güne (02-05, 112) kıyaslanır
    d6 = _gun(s, "2025-05-01")
    assert d6["durum"] == "hesaplandi" and d6["onceki_tarih"] == "2025-02-05"
    assert d6["pct"] == pytest.approx((105 / 112 - 1) * 100, abs=1e-4) and d6["ton"] == "iyi"
    row = next(i for i in iz.get("/api/icgoru/kalem/6").json()["items"] if i["key"] == "onceki_alim")
    assert row["value"] == pytest.approx(d6["pct"], abs=1e-4)                  # içgörü ile aynı


def test_ayni_gun_miktar_agirlikli_tek_nokta(ortam):
    _, iz = ortam
    s = _seri(_fg(iz, 50), A, "TL")
    g = next(g for g in s["gunler"] if g["tarih"] == "2025-02-05")
    assert g["ayni_gun"] == 2 and g["fiyat"] == pytest.approx(112.0) and sorted(g["kalemler"]) == [3, 4]
    assert sum(1 for x in s["gunler"] if x["tarih"] == "2025-02-05") == 1
    d = _gun(s, "2025-02-05")
    assert d["pct"] == pytest.approx((112 / 102 - 1) * 100, abs=1e-4) and d["ton"] == "kotu"


def test_notr_esik_sinir_dahil(ortam):
    _, iz = ortam
    s = _seri(_fg(iz, 50), A, "TL")
    d = _gun(s, "2025-01-20")
    assert d["pct"] == pytest.approx(2.0) and d["ton"] == "notr"
    son = _gun(s, "2025-06-01")
    assert son["ton"] == "notr" and son["pct"] == pytest.approx((103 / 105 - 1) * 100, abs=1e-4)
    assert _gun(s, "2025-01-10")["durum"] == "ilk_alim" and _gun(s, "2025-01-10")["pct"] is None


def test_icgoru_son_alim_ile_ayni_deger(ortam):
    _, iz = ortam
    s = _seri(_fg(iz, 50), A, "TL")
    for tarih, kid in (("2025-06-15", 8), ("2025-06-01", 7), ("2025-01-20", 2)):
        r = iz.get(f"/api/icgoru/kalem/{kid}")
        assert r.status_code == 200
        row = next(i for i in r.json()["items"] if i["key"] == "onceki_alim")
        assert _gun(s, tarih)["pct"] == pytest.approx(row["value"], abs=1e-4)
    assert s["ozet"]["son"]["pct"] == _gun(s, "2025-06-15")["pct"] == pytest.approx((104 / 103 - 1) * 100, abs=1e-4)


def test_aylik_bos_ay_kesik(ortam):
    _, iz = ortam
    s = _seri(_fg(iz, 50), A, "TL")
    ay = {a["ay"]: a for a in s["aylik"]}
    assert ay["2025-04"]["fiyat"] is None and ay["2025-04"]["alim"] == 0     # veri yok, 0 değil
    assert ay["2025-03"]["fiyat"] is None                                  # yalnız şüpheli alım vardı
    assert ay["2025-01"]["fiyat"] == pytest.approx((1000 + 510) / 15, abs=1e-4)


def test_teklif_katmani_ve_haller(ortam, db_path):
    _, iz = ortam
    # Denetim siparis-kimlik B2 (2026-10-04): yalnız pencere eşleşmesi "olası teklif" — teklif katmanına girmez.
    # Katman burada talep bağıyla sınanır (eskiden I2–I8 T1 tekliflerine pencereyle bağlanıyordu).
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET internal_req_no='T1', internal_req_key='T1' WHERE id IN (2, 3, 5, 6, 7, 8)")
    c.commit()
    c.close()
    _birimli_50(db_path)
    s = _seri(_fg(iz, 50), A, "TL")
    n = s["teklif"]["noktalar"]
    assert [(p["kalem_id"], p["fiyat"]) for p in n] == [(i, 98) for i in (1, 2, 3, 4, 6, 7, 8)]   # şüpheli I5 yok
    assert n[0]["pct"] == pytest.approx((100 / 98 - 1) * 100, abs=1e-4)
    assert _fg(iz, 52)["seriler"][0]["teklif"]["durum"] == "teklif_yok"
    c55 = _fg(iz, 55)["seriler"][0]
    assert c55["firma_id"] == C and c55["teklif"]["durum"] == "dokum_yok"   # teklif dökümü yok ≠ teklif yok
    tek = _fg(iz, 51)["seriler"][0]
    assert tek["grafik"] is False and tek["ozet"]["alim"] == 1 and tek["ozet"]["son"]["pct"] is None


def test_birim_bilinmiyor_varsayilmaz(ortam):
    _, iz = ortam
    d = _fg(iz, 53)
    assert len(d["seriler"]) == 1
    s = d["seriler"][0]
    assert s["birim"] == "KG" and s["ozet"]["alim"] == 2 and s["ozet"]["birimsiz_haric"] == 1
    assert d["basis"]["haric"]["birimsiz"] == 1
    assert _fg(iz, 50)["seriler"][0]["birim_bilinmiyor"] is True


def test_firma_yetkisi_sizmaz(ortam):
    admin, iz = ortam
    d = _fg(iz, 50)
    metin = str(d)
    assert "777777" not in metin and "GIZLI-B" not in metin
    assert {s["firma_id"] for s in d["seriler"]} == {A, C}
    yok = iz.get("/api/products/999999/fiyat-gecmisi")
    gizli = iz.get("/api/products/54/fiyat-gecmisi")
    assert gizli.status_code == yok.status_code == 404 and gizli.json() == yok.json()
    assert any(s["firma_id"] == B for s in _fg(admin, 50)["seriler"])       # yönetici görür


def test_sutun_kurali_sizmaz_teklif_kapsam_disi(kapali_tablolar, admin_client, db_path):
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    _seed(db_path)
    iz = _izleyici(admin_client, "iz_kural_fg", [A, C], [{"field": "evrak_tipi", "values": ["PO001"]}])
    s = _seri(_fg(iz, 50), A, "TL")
    assert all(a["kalem_id"] != 8 for a in s["alimlar"])                     # GIZLI-TIP kalem yok
    assert s["teklif"]["durum"] == "kapsam_disi" and s["teklif"]["noktalar"] == []


def test_kalem_dagilimi(ortam):
    _, iz = ortam
    r = iz.get("/api/icgoru/kalem/6/fiyat-dagilimi")
    assert r.status_code == 200, r.text
    d = r.json()
    fiyatlar = sorted(p["fiyat"] for p in d["noktalar"])
    # A'nın TRY alımları (şüpheli 5000 hariç, gizli tip dahil — izleyicide kural yok) + C 108; B yok
    assert fiyatlar == [100, 102, 103, 104, 105, 108, 110, 120]
    assert d["durum"] == "hesaplandi" and d["n"] == 8 and d["sira"] == 5
    assert d["medyan"] == pytest.approx(104.5) and d["q1"] <= d["medyan"] <= d["q3"]
    assert d["medyana_gore_pct"] == pytest.approx((105 / 104.5 - 1) * 100, abs=1e-4)
    assert d["diger_para_birimleri"] == [{"para_birimi": "EUR", "alim": 2}] and d["basis"]["supheli"] == 1
    assert "777777" not in str(d)
    # içgörü _k_anomali ile aynı grup ve medyan
    row = next(i for i in iz.get("/api/icgoru/kalem/6").json()["items"] if i["key"] == "anomali")
    assert row["basis"]["medyan"] == pytest.approx(d["medyan"])
    assert iz.get("/api/icgoru/kalem/5/fiyat-dagilimi").json()["durum"] == "supheli"
    assert iz.get("/api/icgoru/kalem/13/fiyat-dagilimi").json()["durum"] == "tek_alim"
    assert iz.get("/api/icgoru/kalem/12/fiyat-dagilimi").status_code == 404


# ── KAPI Tur 7 kararı 1: 10× şüpheli alım önceki alım REFERANSI olmaz (tek kaynak icgoru.onceki_alim) ──────────
def test_onceki_temiz_alim_yok(ortam):
    admin, _ = ortam
    s = _satirlar_liste(admin)
    assert s[23]["son_alim_durum"] == "supheli" and "önceki temiz alım yok" in s[23]["son_alim_neden"]
    assert s[23]["son_alima_gore_pct"] is None                                    # 0 DEĞİL
    assert s[24]["son_alim_durum"] == "hesaplandi" and s[24]["son_alim"]["birim_fiyat"] == 100
    seri = _fg(admin, 56)["seriler"][0]
    assert _gun(seri, "2025-08-02")["durum"] == "supheli" and _gun(seri, "2025-08-02")["pct"] is None


def _satirlar_liste(client):
    r = client.get("/api/orders/items", params={"limit": 500})
    assert r.status_code == 200, r.text
    return {x["item_id"]: x for x in r.json()["data"]}


def test_dort_yer_esit_ve_grafik(ortam):
    """Liste son alım · kalem içgörüsü · Fiyat ekranı · Bulgular + ürün değişim grafiği AYNI sayıyı verir."""
    admin, _ = ortam
    s = _satirlar_liste(admin)
    hes = {i: r for i, r in s.items() if r["son_alim_durum"] == "hesaplandi"}
    assert 6 in hes and 24 in hes                                                # şüpheliyi atlayanlar dahil
    for i, r in hes.items():
        row = next(x for x in admin.get(f"/api/icgoru/kalem/{i}").json()["items"] if x["key"] == "onceki_alim")
        assert row["value"] == pytest.approx(r["son_alima_gore_pct"], abs=1e-3), i
    pahali = [r for r in hes.values() if r["son_alim_sapma_durumu"] in ("yukari", "sapan")]
    f = admin.get("/api/analiz/fiyat", params={"year": 2025}).json()["onceki_alim"]
    b = next(x for x in admin.get("/api/bulgular/", params={"year": 2025}).json()["items"] if x["kural"] == "son-alim-pahali")
    assert f["kalem"] == len(pahali) == b["sayi"] and b["tutar_try"] == f["etki_try"]
    seri = _seri(_fg(admin, 50), A, "TL")
    for g in seri["degisim"]:
        if g["pct"] is not None and g["ayni_gun"] == 1:
            assert g["pct"] == pytest.approx(s[g["kalem_id"]]["son_alima_gore_pct"], abs=1e-3)


# ══ KAPI Tur 7 t7a DENETİM DÜZELTMESİ (B1–B4 + kalem dağılımı tonu). Ayrı uydurma tohum; yukarıdaki tohuma dokunmaz. ══
#  Ürün 60 (denetçinin −%40 örneği): C'de 5× fiyat 1 · A'da 02-01 fiyat 15 (grupta 10× şüpheli) · A'da 03-01 İKİ alım 9+9
#  Ürün 61: A'da yalnız 01-01 fiyat 1 ve 02-01 fiyat 20 → grupta 2 pozitif değer, oran >10× → İKİSİ de BELİRSİZ
#  Ürün 63 (dağılım ucu): A'da 10 · 20 · 20 · 30 · 50 (iki 20 = sıra eşitliği; kimlik küçük olan önde)
#  Ürün 64 (ucuz anomali): A'da 100 ×4 · 20 (medyanın 1/3'ünün altında → anomali; 10× içinde → temiz)
def _seed_duz(db_path):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'A1','Firma A'),(3,'C3','Firma C')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'Ted Bir')")
    x("INSERT INTO products(id, code, name) VALUES(60,'U60','Deneme alti'),(61,'U61','Deneme belirsiz'),"
      "(63,'U63','Deneme dagilim'),(64,'U64','Deneme ucuz')")
    kalemler = [  # (id, firma, tarih, ürün, fiyat)
        (101, C, '2025-01-01', 60, 1), (102, C, '2025-01-02', 60, 1), (103, C, '2025-01-03', 60, 1),
        (104, C, '2025-01-04', 60, 1), (105, C, '2025-01-05', 60, 1), (106, A, '2025-02-01', 60, 15),
        (107, A, '2025-03-01', 60, 9), (108, A, '2025-03-01', 60, 9),
        (111, A, '2025-01-01', 61, 1), (112, A, '2025-02-01', 61, 20),
        (131, A, '2025-01-01', 63, 10), (132, A, '2025-01-02', 63, 20), (133, A, '2025-01-03', 63, 20),
        (134, A, '2025-01-04', 63, 30), (135, A, '2025-01-05', 63, 50),
        (141, A, '2025-01-01', 64, 100), (142, A, '2025-01-02', 64, 100), (143, A, '2025-01-03', 64, 100),
        (144, A, '2025-01-04', 64, 100), (145, A, '2025-01-05', 64, 20),
    ]
    for (i, f, d, u, p) in kalemler:
        x("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
          "order_type, source) VALUES(?,?,?,1,?,'TRY',1.0,'PO001','SA')", (i, f'SIP-{i}', f, d))
        x("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, unit, "
          "delivery_status, invoice_status) VALUES(?,?,?,1,?,?,NULL,'OK','OK')", (i, i, u, p, p))
    c.commit()
    c.close()


@pytest.fixture
def duz(admin_client, db_path):
    _seed_duz(db_path)
    return admin_client


def _oa(client, kid):
    r = client.get(f"/api/icgoru/kalem/{kid}")
    assert r.status_code == 200, r.text
    return next(i for i in r.json()["items"] if i["key"] == "onceki_alim")


def _dag(client, kid):
    r = client.get(f"/api/icgoru/kalem/{kid}/fiyat-dagilimi")
    assert r.status_code == 200, r.text
    return r.json()


def test_b1_ayni_gun_coklu_alim_supheli_referans_yuzde_uretmez(duz):
    """B1: aynı gün çoklu alım + önceki alımların HEPSİ 10× şüpheli → grafik de içgörü de "önceki temiz alım yok",
    yüzde YOK (eskiden grafik şüpheli 15'i referans alıp −%40 üretiyordu)."""
    s = _fg(duz, 60)
    a = _seri(s, A, "TL")
    assert [x["sinif"] for x in a["alimlar"] if x["kalem_id"] == 106] == ["supheli"]
    g = _gun(a, "2025-03-01")
    assert g["ayni_gun"] == 2 and g["fiyat"] == pytest.approx(9.0)
    assert g["durum"] == "supheli" and "önceki temiz alım yok" in g["neden"]
    assert g["pct"] is None and g["ton"] is None
    assert a["ozet"]["son"]["pct"] is None and a["ozet"]["son"]["durum"] == "supheli"
    # grafik = içgörü (tek kaynak): aynı durum, aynı neden, yüzde yok
    liste = _satirlar_liste(duz)
    for kid in (107, 108):
        row = _oa(duz, kid)
        assert row["status"] == "hesaplanamaz" and row["reason"] == g["neden"] and row["value"] is None
        assert liste[kid]["son_alim_durum"] == "supheli" and liste[kid]["son_alima_gore_pct"] is None
        assert "önceki temiz alım yok" in liste[kid]["son_alim_neden"]


def test_b3_10x_grubu_tum_gorunur_firmalar(duz):
    """B3: 10× grubu ürün + pb + birim, TÜM görünür firmalar. Firma içi grupta (A: 15, 9, 9) 15 temiz görünür ve 03-01
    −%40 hesaplanırdı; tüm firmalarla (C'nin 5× 1'i) medyan 1 → 15 şüpheli, referans olmaz."""
    a = _seri(_fg(duz, 60), A, "TL")
    i106 = next(x for x in a["alimlar"] if x["kalem_id"] == 106)
    assert i106["sinif"] == "supheli" and i106["medyana_oran"] == pytest.approx(15.0)
    assert a["ozet"]["supheli"] == 1 and a["ozet"]["olcekte"] == 2
    row = _oa(duz, 107)
    assert row["value"] is None and "önceki temiz alım yok" in row["reason"]


def test_b2_belirsiz_alim_referans_olmaz(duz):
    """B2: 10× BELİRSİZ alım (az örnek, oran >10×) de referans olmaz: "önceki temiz alım yok" — kalemin kendi
    fiyatıyla 10× kıyası ("birim/kayıt şüphesi") DEĞİL. Belirsiz referans kabul edilseydi neden değişirdi."""
    s = _seri(_fg(duz, 61), A, "TL")
    assert {x["kalem_id"]: x["sinif"] for x in s["alimlar"]} == {111: "belirsiz", 112: "belirsiz"}
    satir = _satirlar_liste(duz)[112]
    assert satir["son_alim_durum"] == "supheli" and satir["son_alima_gore_pct"] is None
    assert "önceki temiz alım yok" in satir["son_alim_neden"] and "birim/kayıt şüphesi" not in satir["son_alim_neden"]
    row = _oa(duz, 112)
    assert row["value"] is None and "önceki temiz alım yok" in (row["reason"] or "")


def test_b4_dagilim_sira_esitlik_ceyrek_ust_yuzde(duz):
    """B4: sıra eşitliği kimlikle kırılır (küçük kimlik önde); çeyrekler `inclusive` yöntemi; üst yüzde
    = (n − sıra + 1) / n × 100 (en ucuz %100, en pahalı 1/n)."""
    d132, d133 = _dag(duz, 132), _dag(duz, 133)
    assert (d132["sira"], d133["sira"]) == (2, 3)                         # eşit fiyat: kimlik sırası
    assert (d132["ust_yuzde"], d133["ust_yuzde"]) == (80.0, 60.0)
    assert d132["daha_pahali"] == d133["daha_pahali"] == 2                 # eşit fiyat "daha pahalı" sayılmaz
    assert d132["medyan"] == 20 and d132["q1"] == pytest.approx(20.0) and d132["q3"] == pytest.approx(30.0)
    en_ucuz, en_pahali = _dag(duz, 131), _dag(duz, 135)
    assert (en_ucuz["sira"], en_ucuz["ust_yuzde"]) == (1, 100.0)
    assert (en_pahali["sira"], en_pahali["ust_yuzde"]) == (5, 20.0) and en_pahali["en_pahali"] is None


def test_dagilim_tonu_tek_bant_ucuz_anomali_iyi(duz):
    """Kalem dağılımı tonu: ±%2 sınır dahil nötr, üstü kötü, altı iyi (son_alim_tonu). Medyanın ALTINDAKİ anomali
    (ucuz) KIRMIZI DEĞİL: "iyi". Medyana eşit: %0, nötr."""
    ucuz = _dag(duz, 145)
    assert ucuz["anomali"] is True and ucuz["medyana_gore_pct"] == pytest.approx(-80.0) and ucuz["ton"] == "iyi"
    esit = _dag(duz, 141)
    assert esit["medyana_gore_pct"] == 0 and esit["ton"] == "notr" and esit["anomali"] is False
    assert _dag(duz, 135)["ton"] == "kotu" and _dag(duz, 131)["ton"] == "iyi" and _dag(duz, 132)["ton"] == "notr"


def test_kilit_katalog_anahtarlari_katalogda_var():
    """B6 (M12 kilit): web'de KatalogKilidi'ne verilen her sütun anahtarı (sutun="…" ve Nakit eşlemesi) analiz_katalogu.json
    `sutunlar`ında VAR — ölü anahtar kaynak satırını sessizce söndürür. (ERP adı olmayan sütunda kaynak satırı çizilmez;
    bu uydurulmaz, ayrı konu.)"""
    import json
    import re
    from pathlib import Path
    kok = Path(__file__).resolve().parents[1]
    kat = json.loads((kok / "app/services/analiz_katalogu.json").read_text(encoding="utf-8"))
    anahtarlar = {c["key"] for c in kat["sutunlar"]}
    kullanilan = set()
    for f in (kok / "web/src").rglob("*.tsx"):
        if "test" in f.parts:
            continue
        t = f.read_text(encoding="utf-8")
        kullanilan |= set(re.findall(r'<KatalogKilidi[^>]*?\ssutun="([^"]+)"', t))
        m = re.search(r"NAKIT_KILIT_SUTUNU[^=]*=\s*\{([^}]*)\}", t)
        if m:
            kullanilan |= set(re.findall(r":\s*'([^']+)'", m.group(1)))
    assert {"teklif", "talep_dokumu", "gercek_odeme_tarihi", "tedarikci_bakiye"} <= kullanilan   # tarayıcı çalışıyor
    assert kullanilan - anahtarlar == set()


def _iptal_urun(db_path, pid, satirlar):
    """satirlar: (para birimi, fiyat, durum) — her biri ayrı sipariş, A firması, ayrı gün."""
    con = sqlite3.connect(db_path)
    sid = con.execute("SELECT MIN(id) FROM suppliers").fetchone()[0]
    con.execute("INSERT INTO products(id, code, name, unit) VALUES (?, ?, 'Iptal Urun', 'AD')", (pid, f"IP-{pid}"))
    ids = []
    for i, (pb, fiyat, durum) in enumerate(satirlar, 1):
        oid = pid * 100 + i
        con.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type,"
                    " currency, exchange_rate, source) VALUES (?, ?, ?, ?, ?, ?, 'PO001', ?, ?, 'SA')",
                    (oid, f"IP-{oid}", A, sid, f"2025-01-{i:02d}", f"2025-01-{i:02d}", pb, 1.0 if pb == "TL" else 30.0))
        ids.append(con.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax,"
                               " line_status) VALUES (?, ?, 1, 'AD', ?, ?, ?)", (oid, pid, fiyat, fiyat, durum)).lastrowid)
    con.commit()
    con.close()
    return ids


def test_iptal_normal_fiyat_dagilimda_supheli_yazmaz(ortam, db_path):
    c, _ = ortam
    ids = _iptal_urun(db_path, 7701, [("TL", 100.0, None), ("TL", 110.0, None), ("TL", 120.0, None), ("TL", 105.0, "iptal")])
    y = c.get(f"/api/items/{ids[3]}/fiyat-dagilimi")
    if y.status_code == 404:
        from app.services.analytics import fiyat_gecmisi as F
        con = sqlite3.connect(db_path)
        con.row_factory = sqlite3.Row
        y = F.kalem_fiyat_dagilimi(con, ids[3])
        con.close()
    else:
        y = y.json()
    assert y["durum"] == "iptal" and "şüpheli" not in y["neden"] and "belirsiz" not in y["neden"]
    assert all(n["kalem_id"] != ids[3] for n in y["noktalar"])
    b = y["basis"]
    assert (b["alim"], b["olcekte"], b["supheli"], b["belirsiz"], b["iptal"]) == (4, 3, 0, 0, 1)


def test_seri_sirasi_gercek_alimla_iptal_sayaci_denklemi(ortam, db_path):
    c, _ = ortam
    _iptal_urun(db_path, 7702, [("USD", 10.0, "iptal"), ("USD", 11.0, "iptal"), ("USD", 12.0, "iptal"),
                                ("TL", 300.0, None), ("TL", 310.0, None)])
    d = _fg(c, 7702)
    assert [s["para_birimi"] for s in d["seriler"]] == ["TL", "USD"]
    oz = _seri(d, A, "USD")["ozet"]
    assert (oz["alim"], oz["olcekte"], oz["iptal"]) == (3, 0, 3)
    _iptal_urun(db_path, 7703, [("TL", 100.0, None), ("TL", 110.0, None), ("TL", 105.0, "iptal"), ("TL", 120.0, None),
                                ("TL", 115.0, None)])
    s = _seri(_fg(c, 7703), A, "TL")
    oz = s["ozet"]
    assert (oz["alim"], oz["olcekte"], oz["supheli"], oz["belirsiz"], oz["iptal"]) == (5, 4, 0, 0, 1)
    satir = next(a for a in s["son_alimlar"] if a["line_status"] == "iptal")
    assert satir["pct"] is None and satir["durum"] == "iptal" and "iptal" in satir["neden"]
