"""Tur 37-A — "veri yok" kalan üç görsel artık hesaplanır (veri DB'de vardı, uç yoktu). Tüm veri UYDURMA.

Kişi         /api/ekip/kisi/{id} → ozet.dongu_trend: ay başına medyan gün + n (kayıt sayısı); kaydı olmayan ay null (0 değil).
             Satınalmacı = talep → sipariş günü (orders.talep_siparis_gunu, TEK kural); onaycı = kademe süresi (KPI ile aynı
             kayıt); talepçi = talep onay tarihi alanı yok → tüm aylar null + neden.
Bulgu        fiyat-endeksi bulgusu → seri (Fiyat ekranının TL zincir endeksi; kopya hesap yok — aynı değerler).
Karşılaştır  /api/karsilastir/tedarikci → ortak_endeks: ORTAK sepetin (en az iki seçili tedarikçinin sattığı anahtarlar)
             tedarikçi başına aylık sepet endeksi (analiz_ekranlari.sepet_endeksi); kur yok = ağırlık bilinmeyen çift, hariç.
Firma kapsamı: B firmasının siparişleri (aynı kişi, aynı tedarikçi, aynı ürün) A kapsamlı seriye SAYI olarak sızmaz.
"""
import json
import sqlite3

import pytest

from tests.test_t31a_ekip import _ayar, _izleyici, _kisi, _kisi_profili, _ozet


def _tohum(db_path):
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Uyd Firma A'), (2, 'B02', 'GIZLI-B-FIRMA');
        INSERT INTO suppliers(id, name, vkn) VALUES (1, 'Uyd Ted Bir', '1001'), (2, 'Uyd Ted Iki', '1002'),
                                                    (3, 'Uyd Ted Uc', '1003');
        INSERT INTO products(id, code, name) VALUES (1, 'U1', 'Uyd Urun 1'), (2, 'U2', 'Uyd Urun 2'),
            (3, 'U3', 'Uyd Urun 3'), (4, 'U4', 'Uyd Urun 4'), (5, 'U5', 'Uyd Urun 5'), (6, 'U6', 'Uyd Urun 6');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, request_date, currency,
                                    exchange_rate, approval_info, buyer) VALUES
          (1, 'S1', 1, 1, '2026-01-10', '2026-01-05', 'TRY', 1, '1 - UYD ONAYCI BIR / 12.01.2026 00:00:00', 'Uyd Ayşe Demir'),
          (2, 'S2', 1, 2, '2026-01-20', '2026-01-10', 'TRY', 1, '1 - UYD ONAYCI BIR / 24.01.2026 00:00:00', 'Uyd Ayşe Demir'),
          (3, 'S3', 1, 1, '2026-02-15', NULL, 'TRY', 1, NULL, 'Uyd Ayşe Demir'),
          (4, 'S4', 1, 2, '2026-04-10', '2026-04-01', 'TRY', 1, '1 - UYD ONAYCI BIR / 15.04.2026 00:00:00', 'Uyd Ayşe Demir'),
          (6, 'S6', 1, 1, '2026-03-12', NULL, 'TRY', 1, NULL, 'Uyd Mehmet Kaya'),
          (7, 'S7', 1, 3, '2026-01-15', NULL, 'TRY', 1, NULL, 'Uyd Mehmet Kaya'),
          (11, 'U1', 1, 1, '2026-01-11', NULL, 'USD', NULL, NULL, NULL),
          (12, 'U2', 1, 2, '2026-01-21', NULL, 'USD', NULL, NULL, NULL),
          (13, 'U3', 1, 1, '2026-02-16', NULL, 'USD', NULL, NULL, NULL),
          (14, 'U4', 1, 2, '2026-04-11', NULL, 'USD', NULL, NULL, NULL),
          (9, 'B-SIP-9', 2, 2, '2026-03-10', '2026-01-19', 'TRY', 1, '1 - UYD ONAYCI BIR / 20.03.2026 00:00:00',
           'Uyd Ayşe Demir');
        INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status) VALUES
          (1, 1, 1, 100, 100, 'OK'), (1, 2, 1, 200, 200, 'OK'), (1, 3, 1, 300, 300, 'OK'), (1, 4, 1, 50, 50, 'OK'),
          (2, 1, 1, 110, 110, 'OK'), (2, 2, 1, 210, 210, 'OK'), (2, 3, 1, 310, 310, 'OK'),
          (3, 1, 1, 110, 110, 'OK'), (3, 2, 1, 220, 220, 'OK'), (3, 3, 1, 330, 330, 'OK'), (3, 4, 1, 60, 60, 'OK'),
          (6, 1, 1, 121, 121, 'OK'), (6, 2, 1, 242, 242, 'OK'), (6, 3, 1, 363, 363, 'OK'),
          (4, 1, 1, 121, 121, 'OK'), (4, 2, 1, 231, 231, 'OK'), (4, 3, 1, 341, 341, 'OK'),
          (7, 6, 1, 70, 70, 'OK'),
          (11, 5, 1, 10, 10, 'OK'), (12, 5, 1, 10, 10, 'OK'), (13, 5, 1, 50, 50, 'OK'), (14, 5, 1, 50, 50, 'OK'),
          (9, 1, 1, 165, 165, 'OK'), (9, 2, 1, 315, 315, 'OK'), (9, 3, 1, 465, 465, 'OK');
    """)
    c.commit()
    c.close()


# ─── 1. Kişi › aylık döngü süresi ──────────────────────────────────────────────────────────────────────────────────

def _kisi_ozeti(c, rol, ad, **params):
    d = _ozet(c, rol, **params)
    k = c.get(f"/api/ekip/kisi/{_kisi(d, ad)['kisi_id']}", params={"rol": rol, **params})
    assert k.status_code == 200, k.text
    return k.json()["ozet"]


def _ay(o, ay):
    return next(x for x in o["dongu_trend"] if x["ay"] == ay)


def test_kisi_satinalmaci_talep_siparis_aylik_medyan_bos_ay_null(admin_client, db_path):
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    o = _kisi_ozeti(admin_client, "satinalmaci", "ayşe", company_id=1)
    assert [x["ay"] for x in o["dongu_trend"]] == o["sparkline_aylari"]          # 12 ay, sparkline ile hizalı
    assert _ay(o, "2026-01") == {"ay": "2026-01", "gun": 7.5, "n": 2}               # 5 ve 10 gün → medyan
    assert _ay(o, "2026-02") == {"ay": "2026-02", "gun": None, "n": 0}              # talep tarihi yok: null, 0 değil
    assert _ay(o, "2026-03") == {"ay": "2026-03", "gun": None, "n": 0}              # kayıt yok
    assert _ay(o, "2026-04") == {"ay": "2026-04", "gun": 9.0, "n": 1}
    assert o["dongu_n"] == 3                                                       # basis: ayların kayıt toplamı
    assert o["dongu_tanim"] and "talep" in o["dongu_tanim"] and o["dongu_neden"] is None


def test_kisi_onayci_kademe_suresi_aylik_medyan(admin_client, db_path):
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    o = _kisi_ozeti(admin_client, "onayci", "onayci bir", company_id=1)
    assert _ay(o, "2026-01") == {"ay": "2026-01", "gun": 3.0, "n": 2}               # 2 ve 4 gün
    assert _ay(o, "2026-03") == {"ay": "2026-03", "gun": None, "n": 0}
    assert _ay(o, "2026-04") == {"ay": "2026-04", "gun": 5.0, "n": 1}


def test_kisi_talepci_seri_veri_yok_ve_neden(admin_client, db_path):
    _tohum(db_path)
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO requisitions(id, req_no, company_id, request_date, requestor) "
              "VALUES (1, 'T1', 1, '2026-01-02', 'Uyd Ali Veli')")
    c.commit()
    c.close()
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    o = _kisi_ozeti(admin_client, "talepci", "ali", company_id=1)
    assert o["dongu_trend"] and all(x["gun"] is None and x["n"] == 0 for x in o["dongu_trend"])
    assert o["dongu_neden"]


def test_kisi_dongu_firma_kapsami_disi_sayi_sizmaz(admin_client, db_path):
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    hepsi = _kisi_ozeti(admin_client, "satinalmaci", "ayşe")
    assert _ay(hepsi, "2026-03") == {"ay": "2026-03", "gun": 50.0, "n": 1}         # B siparişi (kapsam yoksa görünür)
    v = _izleyici(admin_client, "izle_a", [1])
    _kisi_profili(admin_client, "izle_a", [1])
    for rol, ad in (("satinalmaci", "ayşe"), ("onayci", "onayci bir")):
        o = _kisi_ozeti(v, rol, ad)
        assert _ay(o, "2026-03") == {"ay": "2026-03", "gun": None, "n": 0}, rol   # B'nin 50 / 10 günü yok
        assert "50.0" not in json.dumps(o["dongu_trend"]) and "10.0" not in json.dumps(o["dongu_trend"])


# ─── 2. Bulgu › önce/sonra serisi (fiyat endeksi) ──────────────────────────────────────────────────────────────────

def test_bulgu_endeks_serisi_fiyat_ekrani_ile_ayni(admin_client, db_path):
    _tohum(db_path)
    b = next(x for x in admin_client.get("/api/bulgular/", params={"company_id": 1}).json()["items"]
             if x["kural"] == "fiyat-endeksi")
    assert b["hesap"] == "bulgu", b
    s = b["seri"]
    f = admin_client.get("/api/analiz/fiyat", params={"company_id": 1}).json()["endeks"]
    tl = next(x for x in f["seriler"] if x["currency"] == "TL")
    assert s["aylar"] == f["aylar"] and s["degerler"] == tl["degerler"] and s["n"] == tl["eslesen_urun"]
    assert s["baz_ay"] == tl["baz_ay"] and s["degerler"][s["aylar"].index(s["baz_ay"])] == 100.0
    assert b["endeks_son"] == next(v for v in reversed(s["degerler"]) if v is not None)


def test_bulgu_endeks_disi_kurallarda_seri_yok(admin_client, db_path):
    _tohum(db_path)
    items = admin_client.get("/api/bulgular/", params={"company_id": 1}).json()["items"]
    assert all(x["seri"] is None for x in items if x["kural"] != "fiyat-endeksi")


def test_bulgu_seri_firma_kapsami_disi_sizmaz(admin_client, db_path):
    _tohum(db_path)
    a = next(x for x in admin_client.get("/api/bulgular/", params={"company_id": 1}).json()["items"]
             if x["kural"] == "fiyat-endeksi")
    v = _izleyici(admin_client, "izle_a", [1])
    bv = next(x for x in v.get("/api/bulgular/").json()["items"] if x["kural"] == "fiyat-endeksi")
    assert bv["seri"] == a["seri"]                                                   # B'nin Mart alımı A serisine girmez


# ─── 3. Karşılaştır › ortak ürün aylık fiyat endeksi ───────────────────────────────────────────────────────────────

def _ortak(c, ids, **params):
    r = c.get("/api/karsilastir/tedarikci", params={"id": ids, **params})
    assert r.status_code == 200, r.text
    return r.json()["ortak_endeks"]


def test_karsilastir_ortak_sepet_endeksi_tedarikci_basina(admin_client, db_path):
    _tohum(db_path)
    e = _ortak(admin_client, [1, 2], company_id=1)
    assert e["aylar"] == ["2026-01", "2026-02", "2026-03", "2026-04"]
    assert e["sepet_urun"] == 4                                  # U1–U3 TL + U5 USD; U4 yalnız 1'de → sepette değil
    s = {x["id"]: x for x in e["seriler"]}
    assert [round(v, 2) if v is not None else None for v in s[1]["degerler"]] == [100.0, 110.0, 121.0, None]
    assert [round(v, 2) if v is not None else None for v in s[2]["degerler"]] == [100.0, None, None, 110.0]
    # kur yok (USD, kur boş): ağırlığı bilinmeyen çift endekse girmez, sayılır
    assert s[1]["tutar_bilinmeyen_cift"] == 1 and s[2]["tutar_bilinmeyen_cift"] == 1 and e["tutar_bilinmeyen_cift"] == 2
    assert e["neden"] is None and e["kural"] and e["min_cift"] == 3


def test_karsilastir_ortak_urun_yoksa_veri_yok(admin_client, db_path):
    _tohum(db_path)
    e = _ortak(admin_client, [1, 3], company_id=1)
    assert e["sepet_urun"] == 0 and e["neden"]
    assert all(v is None for x in e["seriler"] for v in x["degerler"])
    y = _ortak(admin_client, [1, 2], year=2025)                  # yıl süzgeci: o yılda alım yok
    assert y["sepet_urun"] == 0 and y["neden"] and y["aylar"] == []


def test_karsilastir_ortak_endeks_firma_kapsami_disi_sizmaz(admin_client, db_path):
    _tohum(db_path)
    hepsi = {x["id"]: x for x in _ortak(admin_client, [1, 2])["seriler"]}
    assert round(hepsi[2]["degerler"][2], 2) == 150.0                                # B'nin Mart alımı (×1,5)
    v = _izleyici(admin_client, "izle_a", [1])
    s = {x["id"]: x for x in _ortak(v, [1, 2])["seriler"]}
    assert s[2]["degerler"][2] is None and round(s[2]["degerler"][3], 2) == 110.0
