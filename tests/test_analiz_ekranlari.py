"""Tur 5 E2a — Analizler: /api/analiz/{fiyat,portfoy,nakit} + D açığı (tedarikçi listesi ve teklif karşılaştırması
süzgeci). Uydurma fixture; gerçek veri YOK.

Firmalar: 1 A · 2 B (GIZLI — izleyici görmez) · 3 C (izleyici görür).
Tedarikçiler: 1 X · 2 Y · 3 Z · 4 GIZLI-B-TED. Ürünler: 1 P1 (kategori 11 → kök 10) · 2 P2 (kategori 10) · 3 P3 (kategorisiz).

  Sip  Firma Ted Onay        Vade(pm)  Şekil(pt)    Para/kur  Tip    Kalem: ürün miktar fiyat tutar teslim/fatura stok
  PO1  A  X  2025-01-10  30 GÜN    HAVALE       TRY       PO001  I1 P1 10 100  1000 OK/OK  01-15   (talep T1)
  PO2  A  X  2025-02-10  30 GÜN    HAVALE       TRY       PO001  I2 P1 10 110  1100 OK/Hiç 02-15   (faturasız)
  PO3  A  Y  2025-03-10  PEŞİN     KREDİ KARTI  TRY       PO001  I3 P1 10 120  1200 Hiç/OK —       (faturalı teslimsiz)
  PO4  C  Z  2025-03-12  60 GÜN    HAVALE       TRY       PO001  I4 P1 10  90   900 OK/OK  03-14
  PO5  A  X  2025-03-15  30 GÜN    HAVALE       EUR/1,0   PO001  I5 P2  5  12    60 OK/OK  03-16   (KUR YOK)
  PO6  A  X  2025-01-20  30 GÜN    HAVALE       EUR/30    PO001  I6 P2  5  10    50 OK/OK  01-25   (TL 1500)
  PO7  B  GB 2025-02-01  PEŞİN     HAVALE       TRY       PO001  I7 P1  1 777777.77 …   OK/OK  02-02   (B — sızmamalı; admin'de 10× şüphe)
  PO9  A  Z  2025-03-05  45 GÜN    HAVALE       TRY       PO009  I9 P3  2  50   100 OK/Hiç —       (faturasız, stok tarihi yok)
Teklifler: A/T1 → X 100, Y 105 (PO1 T1 X'e verildi → X kazandı) · A/T2 → Y 50 (siparişi yok) · B/TB → X 1, GB 2 (gizli).
Veri tarihi (izleyici): 2025-03-15. Dönem 2025-01-10 → 2025-03-15 = 65 gün (2 ay).
"""
import json
import math
import sqlite3

import pytest
from fastapi.testclient import TestClient

A, B, C = 1, 2, 3
X, Y, Z, GB = 1, 2, 3, 4


from tests import excel_yardim as EY
from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _seed(db_path):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'A1','Firma A'),(2,'B2','GIZLI-B-FIRMA'),(3,'C3','Firma C')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'Ted X'),(2,'Ted Y'),(3,'Ted Z'),(4,'GIZLI-B-TED')")
    x("INSERT INTO product_categories(id, name, parent_id) VALUES(10,'Kok Grup',NULL),(11,'Alt Grup',10)")
    x("INSERT INTO products(id, code, name, category_id) VALUES(1,'P1','Urun 1',11),(2,'P2','Urun 2',10),"
      "(3,'P3','Urun 3',NULL)")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, payment_terms, "
          "payment_method, currency, exchange_rate, order_type, internal_req_no, source) VALUES(?,?,?,?,?,?,?,?,?,?,?,'SA')")
    for r in [
        (1, 'PO1', A, X, '2025-01-10', '30 GÜN', 'HAVALE', 'TRY', 1.0, 'PO001', 'T1'),
        (2, 'PO2', A, X, '2025-02-10', '30 GÜN', 'HAVALE', 'TRY', 1.0, 'PO001', None),
        (3, 'PO3', A, Y, '2025-03-10', 'PEŞİN', 'KREDİ KARTI', 'TRY', 1.0, 'PO001', None),
        (4, 'PO4', C, Z, '2025-03-12', '60 GÜN', 'HAVALE', 'TRY', 1.0, 'PO001', None),
        (5, 'PO5', A, X, '2025-03-15', '30 GÜN', 'HAVALE', 'EUR', 1.0, 'PO001', None),
        (6, 'PO6', A, X, '2025-01-20', '30 GÜN', 'HAVALE', 'EUR', 30.0, 'PO001', None),
        (7, 'B-SIPARIS-9999', B, GB, '2025-02-01', 'PEŞİN', 'HAVALE', 'TRY', 1.0, 'PO001', 'TB'),
        (9, 'PO9', A, Z, '2025-03-05', '45 GÜN', 'HAVALE', 'TRY', 1.0, 'PO009', None),
    ]:
        x(po, r)
    it = ("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status, "
          "invoice_status, stock_entry_date) VALUES(?,?,?,?,?,?,?,?,?)")
    for r in [
        (1, 1, 1, 10, 100, 1000, 'OK', 'OK', '2025-01-15'),
        (2, 2, 1, 10, 110, 1100, 'OK', 'Hiç', '2025-02-15'),
        (3, 3, 1, 10, 120, 1200, 'Hiç', 'OK', None),
        (4, 4, 1, 10, 90, 900, 'OK', 'OK', '2025-03-14'),
        (5, 5, 2, 5, 12, 60, 'OK', 'OK', '2025-03-16'),
        (6, 6, 2, 5, 10, 50, 'OK', 'OK', '2025-01-25'),
        (7, 7, 1, 1, 777777.77, 777777.77, 'OK', 'OK', '2025-02-02'),
        (9, 9, 3, 2, 50, 100, 'OK', 'Hiç', None),
    ]:
        x(it, r)
    q = ("INSERT INTO quotes(internal_req_no, supplier_id, company_id, product_id, price, currency, quote_date) "
         "VALUES(?,?,?,?,?,?,?)")
    for r in [('T1', X, A, 1, 100, 'TRY', '2025-01-05'), ('T1', Y, A, 1, 105, 'TRY', '2025-01-06'),
              ('T2', Y, A, 1, 50, 'TRY', '2025-02-01'),
              ('TB', X, B, 1, 1, 'TRY', '2025-01-20'), ('TB', GB, B, 1, 2, 'TRY', '2025-01-21')]:
        x(q, r)
    c.commit()
    c.close()


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    return admin_client


@pytest.fixture
def izleyici(ortam):
    """A + C'ye yetkili izleyici (B görmez)."""
    from app.main import app
    ortam.post("/api/auth/users", json={"username": "izl", "password": "Gecici-1234", "role": "viewer"})
    uid = next(u["id"] for u in ortam.get("/api/auth/users").json() if u["username"] == "izl")
    _firma_ver(ortam, uid, [A, C], tum=False)
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": "izl", "password": "Gecici-1234"}).status_code == 200
    assert c.post("/api/auth/change-password",
                  json={"old_password": "Gecici-1234", "new_password": "Izleyici-Sifre-9"}).status_code == 200
    return c


def _get(c, yol, **q):
    r = c.get(yol, params=q)
    assert r.status_code == 200, r.text
    return r.json()


def _ayar(c, key, value):
    assert c.put(f"/api/settings/{key}", json={"value": str(value)}).status_code == 200


# ═══ FİYAT ═══════════════════════════════════════════════════════════════════════════════════

def test_fiyat_onceki_alim_kur_yok_haric(izleyici):
    f = _get(izleyici, "/api/analiz/fiyat")
    oa = f["onceki_alim"]
    # I2 (+%10) ve I3 (+%9,1) TL; I5 EUR +%20 ama kur yok → pahalı sayılır, TL etkisine GİRMEZ
    assert oa["kalem"] == 3
    assert oa["etki_try"] == pytest.approx((110 - 100) * 10 + (120 - 110) * 10)
    assert oa["kur_yok"] == 1
    assert oa["karsilastirilan"] == 3


def test_fiyat_konsolidasyon_ve_kardes(izleyici):
    f = _get(izleyici, "/api/analiz/fiyat")
    k = f["konsolidasyon"]
    # P1: X ort 105, Y 120, Z 90 (en ucuz) → X: (100−90)+(110−90), Y: (120−90) × 10
    assert k["toplam_try"] == pytest.approx(10 * 10 + 20 * 10 + 30 * 10)
    assert k["kalem"] == 3 and k["satirlar"][0]["product_id"] == 1
    kd = f["kardes"]
    # A ort 110, C ort 90 → A her kalem (110−90)×10; grup ortalaması 105 → (110−105)×10
    assert kd["etki_ucuza_try"] == pytest.approx(3 * 20 * 10)
    assert kd["etki_ortalamaya_try"] == pytest.approx(3 * 5 * 10)
    r = kd["satirlar"][0]
    assert (r["pahali_firma"], r["ucuz_firma"]) == ("Firma A", "Firma C")
    assert r["fark_pct"] == pytest.approx((110 / 90 - 1) * 100, abs=0.01)


def test_fiyat_endeks_zincir_ve_kopuk(izleyici):
    f = _get(izleyici, "/api/analiz/fiyat")
    e = {s["currency"]: s for s in f["endeks"]["seriler"]}
    assert f["endeks"]["aylar"] == ["2025-01", "2025-02", "2025-03"]
    # P1 TL: Oca 100 · Şub 110 · Mar (120 ve 90, miktar eşit) 105
    assert e["TL"]["degerler"] == [100.0, pytest.approx(110.0), pytest.approx(105.0)]
    assert e["TL"]["degisim_pct"] == pytest.approx(5.0)
    # P2 EUR Şubat'ta alınmadı → zincir kopar; değişim null (0 değil)
    assert e["EUR"]["degerler"] == [100.0, None, None]
    assert e["EUR"]["zincir_koptu"] is True and e["EUR"]["degisim_pct"] is None and e["EUR"]["son"] is None
    isi = f["isi_haritasi"]["satirlar"]
    assert isi[0]["product_id"] == 1 and isi[0]["degisim_pct"] == [0.0, pytest.approx(10.0), pytest.approx(5.0)]


def test_fiyat_suphe_admin_gorur_izleyiciye_sizmaz(ortam, izleyici):
    a = _get(ortam, "/api/analiz/fiyat")
    assert a["suphe"]["kalem"] == 1 and a["suphe"]["liste"][0]["item_id"] == 7
    # şüpheli kalem endeks ve fırsatı bozmaz (10× hariç): admin'de de TL endeksi 105
    assert {s["currency"]: s for s in a["endeks"]["seriler"]}["TL"]["degerler"][2] == pytest.approx(105.0)
    metin = json.dumps(_get(izleyici, "/api/analiz/fiyat"), ensure_ascii=False)
    assert "777777" not in metin and "GIZLI" not in metin


def test_fiyat_suzgec_uygulanir(izleyici):
    c = _get(izleyici, "/api/analiz/fiyat", company_id=C)
    assert c["onceki_alim"]["kalem"] == 0 and c["konsolidasyon"]["toplam_try"] is None
    assert c["basis"]["kalem"] == 1
    f = _get(izleyici, "/api/analiz/fiyat", f="evrak_tipi:PO009")
    assert f["basis"]["kalem"] == 1 and f["onceki_alim"]["kalem"] == 0
    assert f["basis"]["alan_suzgeci"] == {"süzgeç: Sipariş tipi": "PO009"}


def test_fiyat_veri_yok_null(izleyici):
    f = _get(izleyici, "/api/analiz/fiyat", year=2024)
    assert f["endeks"]["seriler"] == [] and f["isi_haritasi"]["satirlar"] == []
    assert f["onceki_alim"]["etki_try"] is None and f["konsolidasyon"]["toplam_try"] is None
    assert f["kardes"]["etki_ucuza_try"] is None
    assert f["basis"]["donem"]["ay"] is None and f["basis"]["karsilastirma"]["onceki_yil_verisi"] is False


def test_fiyat_x6_kural_ve_x1(izleyici):
    b = _get(izleyici, "/api/analiz/fiyat")["basis"]
    assert b["karsilastirma_kurali"] == "aynı dönem, aynı ürün kodu, aynı para birimi"
    assert b["donem"]["ay"] == 2 and b["donem"]["metin"].startswith("dönem (2 ay)")
    assert b["karsilastirma"]["onceki_yil_verisi"] is False


# ═══ PORTFÖY ═════════════════════════════════════════════════════════════════════════════════

def _seg(c, **q):
    return {r["segment"]: r for r in _get(c, "/api/analiz/portfoy", **q)["segmentler"]["satirlar"]}


def test_portfoy_segment_onceki_kumulatif_ve_tek_kaynak_ayardan(ortam, izleyici):
    k = _seg(izleyici)
    # X 3600 (%62,1; öncesi %0 → stratejik) · Y 1200 (öncesi %62,1 → önemli) · Z 1000 (öncesi %82,8 → işlemsel)
    assert [(s, k[s]["tedarikci"]) for s in ("strategic", "important", "transactional", "routine")] == [
        ("strategic", 1), ("important", 1), ("transactional", 1), ("routine", 0)]
    assert k["strategic"]["harcama_try"] == pytest.approx(1000 + 1100 + 1500)
    assert k["strategic"]["pay_pct"] == pytest.approx(3600 / 5800 * 100, abs=0.01)
    assert k["routine"]["pay_pct"] == 0.0 and k["strategic"]["tek_kaynakli"] == 0
    _ayar(ortam, "analiz_tek_kaynak_esik_tl", 0)      # X5: eşik Ayarlar'dan → P2 (yalnız X) tek kaynak
    assert _seg(izleyici)["strategic"]["tek_kaynakli"] == 1


def test_segment_tek_baskin_tedarikci_stratejik(ortam, izleyici):
    # tek tedarikçili kapsam (C: yalnız Z) → payı %100 olan tedarikçi STRATEJİK (eski kural: rutin)
    k = _seg(izleyici, company_id=C)
    assert k["strategic"]["tedarikci"] == 1 and k["strategic"]["pay_pct"] == 100.0 and k["routine"]["tedarikci"] == 0
    # yönetici: GB (777.777,77 TL, payı ~%99,3) tek başına baskın → stratejik; kalanı öncesi ≥%95 → rutin
    a = _seg(ortam)
    assert (a["strategic"]["tedarikci"], a["routine"]["tedarikci"]) == (1, 3)
    assert _get(ortam, "/api/suppliers/", sekme="stratejik")["data"][0]["id"] == GB


@pytest.mark.parametrize("q", [{}, {"company_id": C}, {"company_id": A}, {"f": "evrak_tipi:PO009"}, {"year": 2024}])
def test_stratejik_tek_kaynak_uc_yer_esit(ortam, izleyici, q):
    """KAPI B2: Portföy, Tedarikçiler "stratejik" sekmesi ve /analytics/supplier-segments AYNI sayıyı verir."""
    for c in (izleyici, ortam):
        portfoy = _seg(c, **q)["strategic"]["tedarikci"]
        sekme = _get(c, "/api/suppliers/", sekme="stratejik", **q)["total"]
        segs = sum(1 for r in _get(c, "/api/analytics/supplier-segments", **q) if r["segment"] == "strategic")
        assert portfoy == sekme == segs
    assert _seg(izleyici)["strategic"]["tedarikci"] == 1


def test_portfoy_hhi(ortam, izleyici):
    h = _get(izleyici, "/api/analiz/portfoy")["hhi"]
    r = h["satirlar"][0]
    pay = [3600 / 5700, 1200 / 5700, 900 / 5700]
    assert r["grup"] == "Kok Grup" and r["hhi"] == round(sum((p * 100) ** 2 for p in pay))
    assert r["yogun"] is True and h["esik"] == 2500 and h["kategorisiz_kalem"] == 1
    _ayar(ortam, "analiz_hhi_yogun_esik", 5000)
    assert _get(izleyici, "/api/analiz/portfoy")["hhi"]["satirlar"][0]["yogun"] is False


def test_portfoy_kazanim_firma_yetkisi(ortam, izleyici):
    _ayar(ortam, "analiz_kazanim_min_talep", 1)
    z = {r["supplier_id"]: r for r in _get(izleyici, "/api/analiz/portfoy")["kazanim"]["satirlar"]}
    assert (z[X]["talep"], z[X]["kazanilan"], z[X]["oran_pct"]) == (1, 1, 100.0)   # B'nin TB talebi görünmez
    # Tur 7 tek tanım: Y'nin T2 teklifi siparişe bağlanamadı → oran paydasında DEĞİL (talep = payda), ayrı sayaç
    assert (z[Y]["talep"], z[Y]["kazanilan"], z[Y]["grup"], z[Y]["baglanamadi"]) == (1, 0, 2, 1) and z[Y]["esik_ustu"] is False
    a = {r["supplier_id"]: r for r in _get(ortam, "/api/analiz/portfoy")["kazanim"]["satirlar"]}
    assert (a[X]["talep"], a[X]["kazanilan"]) == (2, 1)
    # alan süzgeci: yalnız süzgece uyan siparişe bağlı talep sayılır (PO009'un talebi yok → kimse)
    assert _get(izleyici, "/api/analiz/portfoy", f="evrak_tipi:PO009")["kazanim"]["satirlar"] == []


def test_portfoy_artis_kuyruk_ortak(izleyici):
    p = _get(izleyici, "/api/analiz/portfoy")
    ar = p["artis"]
    h1 = ((110 / 100) ** (30.4375 / 31) - 1) * 100          # P1: 10.01 → 10.02
    h2 = ((12 / 10) ** (30.4375 / 54) - 1) * 100            # P2 (EUR): 20.01 → 15.03
    assert ar["satirlar"][0]["supplier_id"] == X
    assert ar["satirlar"][0]["aylik_pct"] == pytest.approx((h1 + h2) / 2, abs=0.001)
    ku = p["kuyruk"]
    # baş = stratejik + önemli (X, Y) · kuyruk = işlemsel + rutin (Z)
    assert (ku["bas_tedarikci"], ku["kuyruk_tedarikci"]) == (2, 1)
    assert ku["kuyruk_harcama_try"] == pytest.approx(900 + 100) and ku["kur_yok"] == 1
    o = p["ortak"]
    assert o["tedarikci"] == 1 and o["satirlar"][0]["supplier_id"] == Z
    assert [f["company"] for f in o["satirlar"][0]["firmalar"]] == ["Firma C", "Firma A"]


def test_portfoy_sizmaz_ve_veri_yok(izleyici):
    metin = json.dumps(_get(izleyici, "/api/analiz/portfoy"), ensure_ascii=False)
    assert "777777" not in metin and "GIZLI" not in metin
    b = _get(izleyici, "/api/analiz/portfoy", year=2024)
    assert b["ozet"]["genel_toplam_try"] is None and b["kuyruk"]["bas_pay_pct"] is None
    assert all(k["pay_pct"] is None for k in b["segmentler"]["satirlar"]) and b["hhi"]["satirlar"] == []


# ═══ NAKİT ═══════════════════════════════════════════════════════════════════════════════════

def test_nakit_doviz_kur_yok_haric(izleyici):
    d = {r["currency"]: r for r in _get(izleyici, "/api/analiz/nakit")["doviz"]["satirlar"]}
    assert d["EUR"]["tutar"] == pytest.approx(110)            # kendi para biriminde tüm kalemler
    assert d["EUR"]["tutar_try"] == pytest.approx(1500)       # kur yok kalem TL'ye girmez (60 × 1,0 DEĞİL)
    assert d["EUR"]["kur_yok"] == 1
    assert d["TL"]["tutar_try"] == pytest.approx(4300)
    assert d["EUR"]["pay_pct"] == pytest.approx(1500 / 5800 * 100, abs=0.01)
    # manşet döviz payı: payında yalnız döviz (TL girmez), paydası kur çevrimli toplam; kur yok hariç
    dv = _get(izleyici, "/api/analiz/nakit")["doviz"]
    assert dv["doviz_pay_pct"] == pytest.approx(1500 / 5800 * 100, abs=0.01) and dv["kur_yok"] == 1


def test_nakit_pesin_kart(izleyici):
    pk = _get(izleyici, "/api/analiz/nakit")["pesin_kart"]
    a = next(r for r in pk["satirlar"] if r["company_id"] == A)
    assert a["pesin_pct"] == pytest.approx(1200 / 4900 * 100, abs=0.01)
    assert a["kart_pct"] == pytest.approx(1200 / 4900 * 100, abs=0.01)
    assert pk["grup_pesin_pct"] == pytest.approx(1200 / 5800 * 100, abs=0.01)
    assert pk["kur_yok"] == 1


def test_nakit_vade_isletme_sermayesi(izleyici):
    v = _get(izleyici, "/api/analiz/nakit")["vade"]
    # Z: A 45 gün, C 60 gün → A'nın Z harcaması 100 / 65 gün × 15 gün
    assert v["tedarikci"] == 1 and v["farkli_vadeli"] == 1
    assert v["etki_try"] == pytest.approx(100 / 65 * 15, abs=0.01)
    assert v["ortalama_ek_gun"] == pytest.approx(15.0)
    assert [(n["company"], n["gun"]) for n in v["satirlar"][0]["noktalar"]] == [("Firma A", 45), ("Firma C", 60)]


def test_nakit_yaslandirma_ve_faturali_teslimsiz(izleyici):
    n = _get(izleyici, "/api/analiz/nakit")
    y = n["yaslandirma"]
    kova = {k["kova"]: k for k in y["kovalar"]}
    assert y["reference_date"] == "2025-03-15"
    assert (kova["0-30"]["kalem"], kova["0-30"]["tutar_try"]) == (1, 1100)      # I2: 28 gün
    assert kova["180+"]["tutar_try"] == 0.0                                       # gerçek sıfır
    assert y["tarih_yok"]["kalem"] == 1 and y["tarih_yok"]["tutar_try"] == 100   # I9 stok tarihi yok
    ft = n["faturali_teslimsiz"]
    assert (ft["kalem"], ft["tutar_try"], ft["pesin"]["kalem"]) == (1, 1200, 1)
    assert [k["key"] for k in n["kilitli"]] == ["odeme_tarihi", "cari_bakiye"]


def test_nakit_suzgec_sizmaz_veri_yok(izleyici, ortam):
    metin = json.dumps(_get(izleyici, "/api/analiz/nakit"), ensure_ascii=False)
    assert "777777" not in metin and "GIZLI" not in metin
    c = _get(izleyici, "/api/analiz/nakit", company_id=C)
    assert [r["currency"] for r in c["doviz"]["satirlar"]] == ["TL"] and c["doviz"]["satirlar"][0]["tutar_try"] == 900
    f = _get(izleyici, "/api/analiz/nakit", f="evrak_tipi:PO009")
    assert f["doviz"]["satirlar"][0]["tutar_try"] == 100
    b = _get(izleyici, "/api/analiz/nakit", year=2024)
    assert b["yaslandirma"]["toplam_try"] is None and b["faturali_teslimsiz"]["tutar_try"] is None
    assert b["pesin_kart"]["grup_pesin_pct"] is None and b["vade"]["etki_try"] is None
    assert b["doviz"]["doviz_pay_pct"] is None
    # izinsiz firma → 403 (açık ret)
    assert izleyici.get("/api/analiz/nakit", params={"company_id": B}).status_code == 403


# ═══ D AÇIĞI — tedarikçi listesi + teklif karşılaştırması süzgeci ═══════════════════════════

def _ted(c, **q):
    return {r["id"]: r for r in _get(c, "/api/suppliers/", page_size=100, **q)["data"]}


def test_tedarikci_listesi_suzgec(ortam):
    tum = _ted(ortam)
    assert set(tum) == {X, Y, Z, GB} and tum[Z]["total_spend"] == pytest.approx(1000)
    c = _get(ortam, "/api/suppliers/", company_id=C, page_size=100)
    assert c["total"] == 1 and c["data"][0]["id"] == Z
    assert c["data"][0]["total_spend"] == pytest.approx(900) and c["data"][0]["order_count"] == 1
    assert c["basis"]["suzgec"]["uygulandi"] is True
    assert c["data"][0]["spend_share_pct"] == pytest.approx(100.0)
    f = _ted(ortam, f="evrak_tipi:PO009")
    assert set(f) == {Z} and f[Z]["total_spend"] == pytest.approx(100)
    assert _get(ortam, "/api/suppliers/", year=2024)["total"] == 0
    assert _get(ortam, "/api/suppliers/")["basis"]["suzgec"]["uygulandi"] is False


def test_tedarikci_listesi_sekme_suzgecli(ortam):
    _ayar(ortam, "analiz_tek_kaynak_esik_tl", 0)
    # süzgeçsiz: P2 yalnız X'ten 2 siparişle → X tek kaynaklı; C süzgecinde P1'in tek siparişi var → kimse
    assert [r["id"] for r in _get(ortam, "/api/suppliers/", sekme="tek_kaynakli")["data"]] == [X]
    assert _get(ortam, "/api/suppliers/", sekme="tek_kaynakli", company_id=C)["total"] == 0
    # risk sayacı da süzgeç kapsamında (A: X'in P2'si tek kaynak)
    assert _ted(ortam, company_id=A)[X]["risk"]["single_source_products"] == 1


def test_teklif_karsilastirma_alan_suzgeci(ortam):
    t = _get(ortam, "/api/quotes/comparisons", company_id=A)
    assert t["total"] == 2 and t["basis"]["alan_suzgeci"]["uygulandi"] is False
    f = _get(ortam, "/api/quotes/comparisons", company_id=A, f="evrak_tipi:PO001")
    assert f["total"] == 1 and f["data"][0]["internal_req_no"] == "T1"
    assert f["basis"]["alan_suzgeci"] == {"uygulandi": True, "suzgec": {"süzgeç: Sipariş tipi": "PO001"},
                                          "dusen_grup": 1, "kural": f["basis"]["alan_suzgeci"]["kural"]}
    s = _get(ortam, "/api/quotes/summary", company_id=A, f="evrak_tipi:PO001")
    assert s["total_groups"] == 1
    # tek grup ayrıntısı alan süzgecinden bağımsız (çekmece)
    key = next(g["key"] for g in t["data"] if g["internal_req_no"] == "T2")
    assert ortam.get(f"/api/quotes/comparisons/{key}", params={"f": "evrak_tipi:PO001"}).status_code == 200


def test_tedarikci_listesi_faturasiz_sayaci_suzgecli(ortam):
    # Z: I9 (A, teslim OK, fatura Hiç) faturasız · I4 (C) faturalı → C süzgecinde Z'nin faturasız sayacı 0
    assert _ted(ortam)[Z]["risk"]["delivered_uninvoiced_items"] == 1
    assert _ted(ortam, company_id=C)[Z]["risk"]["delivered_uninvoiced_items"] == 0
    assert _ted(ortam, company_id=A)[Z]["risk"]["delivered_uninvoiced_items"] == 1
    assert _ted(ortam, f="evrak_tipi:PO001")[X]["risk"]["delivered_uninvoiced_items"] == 1   # I2
    assert _ted(ortam, company_id=C).get(X) is None


def _ekle(db_path, siparisler, kalemler):
    c = sqlite3.connect(db_path)
    c.executemany("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, payment_terms, "
                  "payment_method, currency, exchange_rate, order_type, internal_req_no, source) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?,?,'SA')", siparisler)
    c.executemany("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, "
                  "delivery_status, invoice_status, stock_entry_date) VALUES(?,?,?,?,?,?,?,?,?)", kalemler)
    c.commit()
    c.close()


def test_kardes_kur_yok_bir_sayilmaz(izleyici, db_path):
    # PO10: C, Z, EUR kur 1,0 (KUR YOK) · P2 5 × 8. P2 EUR: A ort (50+60)/10 = 11 · C ort 8 · grup ort 150/15 = 10
    _ekle(db_path, [(10, 'PO10', C, Z, '2025-03-01', '60 GÜN', 'HAVALE', 'EUR', 1.0, 'PO001', None)],
          [(10, 10, 2, 5, 8, 40, 'OK', 'OK', '2025-03-02')])
    kd = _get(izleyici, "/api/analiz/fiyat")["kardes"]
    # P1: 3 × (110−90) × 10 = 600 · P2: yalnız I6 (kur 30) → (11−8) × 5 × 30 = 450; I5 ve I10 kursuz → hariç
    assert kd["etki_ucuza_try"] == pytest.approx(600 + 450)
    assert kd["etki_ortalamaya_try"] == pytest.approx(150 + (11 - 10) * 5 * 30)
    assert kd["kur_yok"] == 2 and kd["neden"] is None


def test_hepsi_kursuz_neden_kur_yok(izleyici, db_path):
    # 2024: iki firma, iki tedarikçi, P2 EUR — hepsi kur 1,0 (kur yok), teslim alındı, fatura gelmedi
    _ekle(db_path, [(11, 'PO11', A, X, '2024-06-01', '30 GÜN', 'HAVALE', 'EUR', 1.0, 'PO001', None),
                    (12, 'PO12', C, Z, '2024-06-05', '30 GÜN', 'HAVALE', 'EUR', 1.0, 'PO001', None)],
          [(11, 11, 2, 1, 10, 10, 'OK', 'Hiç', '2024-06-02'), (12, 12, 2, 1, 12, 12, 'OK', 'Hiç', '2024-06-06')])
    f = _get(izleyici, "/api/analiz/fiyat", year=2024)
    assert f["kardes"]["etki_ucuza_try"] is None and f["kardes"]["neden"] == "kur_yok" and f["kardes"]["kur_yok"] == 2
    k = f["konsolidasyon"]
    assert k["toplam_try"] is None and k["neden"] == "kur_yok" and k["kur_yok"] == 1
    y = _get(izleyici, "/api/analiz/nakit", year=2024)["yaslandirma"]
    assert y["toplam_try"] is None and y["kalem"] == 2 and y["kur_yok"] == 2 and y["veri_yok"] is False
    # kalem yok: neden "kalem_yok" (kur yok değil)
    assert _get(izleyici, "/api/analiz/fiyat", year=2023)["konsolidasyon"]["neden"] == "kalem_yok"


def test_stratejik_uc_yer_esit_tedarikcisiz_kalemle(ortam, izleyici, db_path):
    # tedarikçisi boş büyük kalem (A, 10.000 TL): paydaya girer, segment ALMAZ; üç yer yine aynı sayı
    _ekle(db_path, [(13, 'PO13', A, None, '2025-02-20', '30 GÜN', 'HAVALE', 'TRY', 1.0, 'PO001', None)],
          [(13, 13, 3, 1, 10000, 10000, 'OK', 'OK', '2025-02-21')])
    segs = _get(izleyici, "/api/analytics/supplier-segments")
    assert next(r for r in segs if r["id"] is None)["segment"] is None
    n = sum(1 for r in segs if r["segment"] == "strategic")
    # payda 15.800: X öncesi %0, Y öncesi %22,8, Z öncesi %30,4 → üçü de stratejik (boş grup sıraya girmez)
    assert n == _seg(izleyici)["strategic"]["tedarikci"] == _get(izleyici, "/api/suppliers/", sekme="stratejik")["total"] == 3


# ═══ E2a SON TUR — N2: tedarikçi Excel'i ekrandaki listeyle AYNI küme (süzgeç + sekme) ═══════════════

def _excel(c, yol, **q):
    import io
    import openpyxl
    r = c.get(yol, params=q)
    assert r.status_code == 200, r.text
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    kapak = [tuple(x) for x in wb["Dayanak"].iter_rows(values_only=True)]
    veri = EY.veri_satirlari(EY.veri_sayfasi(wb))
    return kapak, veri


@pytest.mark.parametrize("sekme", [None, "stratejik", "tek_kaynakli"])
@pytest.mark.parametrize("q", [{}, {"company_id": A}, {"company_id": C}, {"f": "evrak_tipi:PO009"}, {"year": 2024},
                               {"company_id": A, "f": "evrak_tipi:PO001", "year": 2025}])
def test_tedarikci_exceli_ekrandaki_liste_ile_ayni(ortam, izleyici, q, sekme):
    """Kapaktaki "ekrandaki liste ile aynı hesap" iddiası: satır sayısı, sıra, sipariş sayısı ve tutar ekranla aynı
    (firma 9 › Stratejik vakasının uydurma eşdeğeri: firma A › Stratejik = 1 satır; eski Excel yönetici için GB verirdi)."""
    _ayar(ortam, "analiz_tek_kaynak_esik_tl", 0)
    qq = {**q, **({"sekme": sekme} if sekme else {})}
    for c in (izleyici, ortam):
        ekran = _get(c, "/api/suppliers/", page_size=100, **qq)
        kapak, veri = _excel(c, "/api/export/suppliers.xlsx", **qq)
        assert len(veri) == ekran["total"] == len(ekran["data"])
        assert [(v[0], v[5], v[6]) for v in veri] == [(r["name"], r["order_count"], r["total_spend"]) for r in ekran["data"]]
        k = dict((x[0], x[1]) for x in kapak if x[0] != "Not")
        assert k["Satır sayısı"] == ekran["total"]
        assert k.get("Filtre: firma_id") == q.get("company_id") and k.get("Filtre: yıl") == q.get("year")
        assert k.get("Filtre: süzgeç: Sipariş tipi") == (q["f"].split(":")[1] if "f" in q else None)
        notlar = [x[1] for x in kapak if x[0] == "Not"]
        assert any("ekrandaki liste ile aynı hesap" in n for n in notlar)
        assert any("cari bakiye süzgeçsiz" in n for n in notlar) == ekran["basis"]["suzgec"]["uygulandi"]
    # firma A › Stratejik: ekran 1 = Excel 1 (X); süzgeçsiz yönetici listesinde stratejik GB'dir
    assert [v[0] for v in _excel(ortam, "/api/export/suppliers.xlsx", company_id=A, sekme="stratejik")[1]] == ["Ted X"]
    assert [v[0] for v in _excel(ortam, "/api/export/suppliers.xlsx", sekme="stratejik")[1]] == ["GIZLI-B-TED"]


def test_tedarikci_exceli_izinsiz_firma_403(izleyici):
    assert izleyici.get("/api/export/suppliers.xlsx", params={"company_id": B}).status_code == 403


def test_teklif_exceli_kapakta_alan_suzgeci(ortam):
    kapak, veri = _excel(ortam, "/api/export/quotes.xlsx", company_id=A, f="evrak_tipi:PO001")
    k = dict((x[0], x[1]) for x in kapak if x[0] != "Not")
    assert k["Filtre: süzgeç: Sipariş tipi"] == "PO001" and k["Satır sayısı"] == len(veri) == 1
    kapak, _ = _excel(ortam, "/api/export/quotes.xlsx", company_id=A)
    assert not any(str(x[0]).startswith("Filtre: süzgeç") for x in kapak)
