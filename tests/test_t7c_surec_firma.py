"""Tur 7 T7C — sipariş Süreç zaman çizelgesi (M6, `/api/orders/{id}/process` → `surec`) ve firma profili (M8,
`/api/icgoru/firma/{id}/profil`). Uydurma fixture; gerçek veri YOK. Beklenen sayılar fixture'dan BAĞIMSIZ hesaplanır.

Firmalar: 1 A · 2 B (GIZLI — izleyici görmez) · 3 C · 4 D (siparişsiz). Kategoriler: 1 K1 (kök) ← 2 K1.A · 3 K2 (kök).
Ürünler: 1 P1 (K1.A) · 2 P2 (K2) · 3 P3 (kategorisiz). Tedarikçiler: 1 S1 · 2 S2 · 3 S3 · 4 GIZLI-B-TED.

  Sip Firma Ted Talep      Onay        Onay kaydı          Kalem: ürün tutar teslim/fatura durum · stok · fatura
  O1  A  S1  2025-01-01 2025-01-03  gerçek              P1 1000  OK/OK 01-13 · 01-15
  O2  A  S1  2025-02-01 2025-02-05  gerçek              P1 2000  OK/OK 02-11 · 02-10   (fatura < stok)
  O3  A  S2  2025-03-01 2025-03-07  gerçek              P1 500 OK/OK 03-10 · 03-20 | P2 1500 OK/Hiç 03-17 · — (açık)
                                                         | P3 1000 Hiç/Hiç — · — (açık teslim)
  O4  A  S2  2025-04-01 2025-04-02  yalnız 01.01.2100   P2 3000  OK/OK 04-10 · 03-30   (fatura < onay ve < stok)
  O5  A  S3  —          2025-05-01  boş                 P1 500   —/— (durum boş: açık DEĞİL, veri yok)
  O6  A  S3  2025-05-10 2025-05-12  gerçek   USD kur 1  P2 1000  OK/OK 05-20 · 05-25   (KUR YOK)
  O9  A  —   2025-05-01 2025-05-02  gerçek              P2 400   OK/OK 05-06 · 05-08   (tedarikçisiz)
  O7  C  S1  2025-06-01 2100-01-01  gerçek              P1 700   OK/OK 06-10 · 06-12   (onay tarihi yer tutucu)
  O10 C  S1  2025-06-25 2025-07-01  gerçek              P1 100   OK/OK 07-05 · 07-06
  O8  B  GZ  2025-01-01 2025-03-01  gerçek              P1 777777 OK/OK 03-02 · 03-03  (B — sızmamalı)
Veri tarihi A = 2025-05-12 (O6).
"""
import sqlite3
import statistics

import pytest
from fastapi.testclient import TestClient

A, B, C, D = 1, 2, 3, 4
S1, S2, S3, GZ = 1, 2, 3, 4
GERCEK = "1 - ALI / {d} 09:00:00 || 2 - VELI / {d} 15:00:00"
YER_TUTUCU = "1 -  / 01.01.2100 00:00:00 || 2 -  / 01.01.2100 00:00:00"


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _seed(db_path):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'A1','Firma A'),(2,'B2','GIZLI-B-FIRMA'),(3,'C3','Firma C'),"
      "(4,'D4','Firma D')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'Ted S1'),(2,'Ted S2'),(3,'Ted S3'),(4,'GIZLI-B-TED')")
    x("INSERT INTO product_categories(id, name, parent_id) VALUES(1,'K1',NULL),(2,'K1.A',1),(3,'K2',NULL)")
    x("INSERT INTO products(id, code, name, category_id) VALUES(1,'P1','Urun 1',2),(2,'P2','Urun 2',3),"
      "(3,'P3','Urun 3',NULL)")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, currency, "
          "exchange_rate, approval_info, source) VALUES(?,?,?,?,?,?,?,?,?,'SA')")
    for r in [(1, 'O1', A, S1, '2025-01-01', '2025-01-03', 'TRY', 1.0, GERCEK.format(d='03.01.2025')),
              (2, 'O2', A, S1, '2025-02-01', '2025-02-05', 'TRY', 1.0, GERCEK.format(d='05.02.2025')),
              (3, 'O3', A, S2, '2025-03-01', '2025-03-07', 'TRY', 1.0, GERCEK.format(d='07.03.2025')),
              (4, 'O4', A, S2, '2025-04-01', '2025-04-02', 'TRY', 1.0, YER_TUTUCU),
              (5, 'O5', A, S3, None, '2025-05-01', 'TRY', 1.0, ''),
              (6, 'O6', A, S3, '2025-05-10', '2025-05-12', 'USD', 1.0, GERCEK.format(d='12.05.2025')),
              (9, 'O9', A, None, '2025-05-01', '2025-05-02', 'TRY', 1.0, GERCEK.format(d='02.05.2025')),
              (7, 'O7', C, S1, '2025-06-01', '2100-01-01', 'TRY', 1.0, GERCEK.format(d='01.06.2025')),
              (10, 'O10', C, S1, '2025-06-25', '2025-07-01', 'TRY', 1.0, GERCEK.format(d='01.07.2025')),
              (8, 'B-SIPARIS-9999', B, GZ, '2025-01-01', '2025-03-01', 'TRY', 1.0, GERCEK.format(d='01.03.2025'))]:
        x(po, r)
    oi = ("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status, "
          "invoice_status, stock_entry_date, invoice_date) VALUES(?,?,?,?,?,?,?,?,?,?)")
    for r in [(1, 1, 1, 10, 100, 1000, 'OK', 'OK', '2025-01-13', '2025-01-15'),
              (2, 2, 1, 20, 100, 2000, 'OK', 'OK', '2025-02-11', '2025-02-10'),
              (3, 3, 1, 5, 100, 500, 'OK', 'OK', '2025-03-10', '2025-03-20'),
              (4, 3, 2, 15, 100, 1500, 'OK', 'Hiç', '2025-03-17', None),
              (5, 3, 3, 10, 100, 1000, 'Hiç', 'Hiç', None, None),
              (6, 4, 2, 30, 100, 3000, 'OK', 'OK', '2025-04-10', '2025-03-30'),
              (7, 5, 1, 5, 100, 500, None, None, None, None),
              (8, 6, 2, 10, 100, 1000, 'OK', 'OK', '2025-05-20', '2025-05-25'),
              (9, 9, 2, 4, 100, 400, 'OK', 'OK', '2025-05-06', '2025-05-08'),
              (10, 7, 1, 7, 100, 700, 'OK', 'OK', '2025-06-10', '2025-06-12'),
              (12, 10, 1, 1, 100, 100, 'OK', 'OK', '2025-07-05', '2025-07-06'),
              (11, 8, 1, 1, 777777, 777777, 'OK', 'OK', '2025-03-02', '2025-03-03')]:
        x(oi, r)
    c.commit()
    c.close()


def _izleyici(admin, ad, firmalar):
    r = admin.post("/api/auth/users", json={"username": ad, "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == ad)
    _firma_ver(admin, uid, firmalar, tum=False)
    from app.main import app
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": ad, "password": "Gecici-1234"}).status_code == 200
    assert c.post("/api/auth/change-password",
                  json={"old_password": "Gecici-1234", "new_password": "Izleyici-2026-Q"}).status_code == 200
    return c


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    return admin_client, _izleyici(admin_client, "iz_t7c", [A, C])


def _surec(client, oid):
    r = client.get(f"/api/orders/{oid}/process")
    assert r.status_code == 200, r.text
    return r.json()["surec"]


def _adim(s, key):
    return next(a for a in s["adimlar"] if a["key"] == key)


def _aralik(s, key):
    return next(a for a in s["araliklar"] if a["key"] == key)


# Firma A medyanları — fixture tablosundan elle (0–365 gün geçerli; eksik, negatif, yer tutucu dışarıda)
MED_TALEP_ONAY = statistics.median([2, 4, 6, 1, 2, 1])          # O1 O2 O3 O4 O6 O9 (O5 talep yok)
MED_ONAY_TESLIM = statistics.median([10, 6, 3, 10, 8, 8, 4])    # O1 O2 O3k1 O3k2 O4 O6 O9 (O3k3, O5 tarih yok)
MED_TESLIM_FATURA = statistics.median([2, 10, 5, 2])            # O1 O3k1 O6 O9 (O2 −1, O4 −11 negatif: dışarıda)


def test_adim_sirasi_ve_kilitli_adimlar_katalogdan(ortam):
    s = _surec(ortam[0], 1)
    assert [a["key"] for a in s["adimlar"]] == ["talep", "siparis_olusturma", "onay", "teslim", "fatura", "odeme"]
    for key, kat in (("siparis_olusturma", "siparis_olusturma_tarihi"), ("odeme", "gercek_odeme_tarihi")):
        a = _adim(s, key)
        assert a["durum"] == "kilitli" and a["tarih"] is None and a["kilit"]["katalog"] == kat and a["kilit"]["sutun"]
    assert [a["durum"] for a in s["adimlar"] if a["key"] not in ("siparis_olusturma", "odeme")] == ["var"] * 4


def test_medyan_firma_bagimsiz_hesap(ortam):
    s = _surec(ortam[0], 1)
    assert (_aralik(s, "talep_onay")["gun"], _aralik(s, "talep_onay")["medyan"]) == (2, MED_TALEP_ONAY)
    assert (_aralik(s, "onay_teslim")["gun"], _aralik(s, "onay_teslim")["medyan"]) == (10, MED_ONAY_TESLIM)
    assert (_aralik(s, "teslim_fatura")["gun"], _aralik(s, "teslim_fatura")["medyan"]) == (2, MED_TESLIM_FATURA)
    assert _aralik(s, "teslim_fatura")["medyan_kayit"] == 4
    assert all(a["ton"] == "notr" for a in s["araliklar"])       # 10 ≤ 2 × 8
    # B'nin O8 kalemi (onay→teslim 1 gün, talep→onay 59 gün) A medyanına KARIŞMAZ; izleyici aynı medyanı görür
    assert _surec(ortam[1], 1)["araliklar"] == s["araliklar"]


def test_eksik_adim_veri_yok_sifir_degil_medyana_girmez(ortam):
    s = _surec(ortam[0], 5)
    assert _adim(s, "talep")["durum"] == "veri_yok" and _adim(s, "talep")["tarih"] is None
    t = _aralik(s, "talep_onay")
    assert t["durum"] == "veri_yok" and t["gun"] is None and t["gun_min"] is None and t["medyan"] == MED_TALEP_ONAY
    # Tur 47 A (SÖZLEŞME tek açık tanımı): stok girişi boş = teslim edilmemiş → teslim durumu BOŞ olsa da AÇIK kalem;
    # süre yine 0 yazılmaz (gun None), açık yaşı veri tarihine göre söylenir. Eskiden durum boş → "veri yok" idi.
    ot = _aralik(s, "onay_teslim")
    assert ot["durum"] == "acik" and ot["gun"] is None and ot["acik_kalem"] == 1 and ot["acik_gun"] > 0
    assert _adim(s, "teslim")["durum"] == "veri_yok" and _adim(s, "fatura")["durum"] == "veri_yok"
    assert _adim(s, "onay")["onay_kaydi"]["durum"] == "bos"


def test_cok_kalem_aralik_min_max_ve_acik_yas(ortam):
    s = _surec(ortam[0], 3)
    t = _adim(s, "teslim")
    assert (t["durum"], t["tarih"], t["tarih_son"], t["kayit"], t["toplam"]) == ("kismi", "2025-03-10", "2025-03-17", 2, 3)
    f = _adim(s, "fatura")
    assert (f["durum"], f["tarih"], f["tarih_son"], f["kayit"]) == ("kismi", "2025-03-20", None, 1)
    ot = _aralik(s, "onay_teslim")
    assert (ot["gun"], ot["gun_min"], ot["gun_max"], ot["kayit"], ot["toplam"]) == (None, 3, 10, 2, 3)
    # O3k3 teslim 'Hiç' → açık: onaydan (03-07) veri tarihine (05-12) 66 gün; 66 > 2 × 8 → uyarı
    assert (ot["acik_kalem"], ot["acik_gun"], ot["ton"]) == (1, 66, "uyari")
    tf = _aralik(s, "teslim_fatura")
    # O3k2 teslim OK, fatura 'Hiç' → açık: stoktan (03-17) veri tarihine 56 gün
    assert (tf["gun"], tf["acik_kalem"], tf["acik_gun"], tf["ton"]) == (10, 1, 56, "uyari")


def test_fatura_stoktan_once_surec_anlami_fatura_onaydan_once_suphe(ortam):
    s2 = _surec(ortam[0], 2)
    tf = _aralik(s2, "teslim_fatura")
    assert (tf["gun"], tf["negatif"], tf["medyan"]) == (-1, 1, MED_TESLIM_FATURA)
    assert [(e["key"], e["ton"], e["kayit"]) for e in s2["etiketler"]] == [("fatura_stoktan_once", "bilgi", 1)]
    s4 = _surec(ortam[0], 4)
    assert {(e["key"], e["ton"]) for e in s4["etiketler"]} == {("fatura_stoktan_once", "bilgi"),
                                                              ("fatura_onaydan_once", "dikkat")}
    assert "hata değil" in next(e["metin"] for e in s4["etiketler"] if e["key"] == "fatura_stoktan_once")
    assert "şüphe" in next(e["metin"] for e in s4["etiketler"] if e["key"] == "fatura_onaydan_once")


def test_yer_tutucu_onay_kaydi_gosterilir_hesaba_girmez(ortam):
    s = _surec(ortam[0], 4)
    ok = _adim(s, "onay")["onay_kaydi"]
    assert (ok["durum"], ok["gercek_adim"], ok["yer_tutucu_adim"], ok["yer_tutucu_tarih"]) == \
        ("yalniz_yer_tutucu", 0, 2, "2100-01-01")
    # onay tarihi sütunu gerçek (2025-04-02): aralıklar ondan; 2100 hiçbir aralığa girmez
    assert _aralik(s, "talep_onay")["gun"] == 1 and _aralik(s, "onay_teslim")["gun"] == 8


def test_yer_tutucu_onay_tarihi_gosterilir_hesaba_ve_medyana_girmez(ortam):
    s = _surec(ortam[0], 7)
    o = _adim(s, "onay")
    assert (o["durum"], o["tarih"], o["yer_tutucu_tarih"]) == ("yer_tutucu", None, "2100-01-01")
    assert _aralik(s, "talep_onay")["durum"] == "veri_yok"
    ot = _aralik(s, "onay_teslim")
    assert ot["durum"] == "veri_yok" and ot["gun"] is None
    # C medyanı yalnız O10'dan (4 gün): yer tutucu onaylı O7 kalemi (2100 → negatif gün) medyana GİRMEDİ
    assert ot["medyan"] == 4 and ot["medyan_kayit"] == 1
    tt = _aralik(s, "talep_teslim")                 # onay yokken talep → teslim gösterilir
    assert (tt["gun"], tt["medyan"], tt["medyan_kayit"]) == (9, statistics.median([9, 10]), 2)
    assert [a["key"] for a in s["araliklar"]] == ["talep_onay", "onay_teslim", "talep_teslim", "teslim_fatura"]
    assert "talep_teslim" not in [a["key"] for a in _surec(ortam[0], 1)["araliklar"]]


def test_surec_yetki_b_siparisi_404(ortam):
    assert ortam[1].get("/api/orders/8/process").status_code == 404
    assert ortam[0].get("/api/orders/8/process").status_code == 200


# ─── Firma profili ────────────────────────────────────────────────────────────────────────────────

def _profil(client, cid):
    r = client.get(f"/api/icgoru/firma/{cid}/profil")
    assert r.status_code == 200, r.text
    return r.json()


def test_firma_hhi_bagimsiz_hesap_ve_ilk3(ortam):
    p = _profil(ortam[0], A)
    ted = {S1: 1000 + 2000, S2: 500 + 1500 + 1000 + 3000, S3: 500}       # O6 kur yok, O9 tedarikçisiz: HARİÇ
    top = sum(ted.values())
    hhi = sum((v / top * 100) ** 2 for v in ted.values())
    y = p["yogunlasma"]
    assert y["hhi"] == round(hhi) and y["tedarikci"] == 3 and y["esik"] == 2500 and y["yogun"] is True
    assert [(t["supplier"], t["pay_pct"]) for t in y["ilk3"]] == [
        ("Ted S2", round(6000 / top * 100, 2)), ("Ted S1", round(3000 / top * 100, 2)), ("Ted S3", round(500 / top * 100, 2))]
    assert y["tedarikcisiz_kalem"] == 1 and y["tedarikcisiz_try"] == 400 and y["kur_yok"] == 1


def test_firma_hhi_esigi_ayardan(ortam):
    admin = ortam[0]
    assert admin.put("/api/settings/analiz_hhi_yogun_esik", json={"value": 6000}).status_code == 200
    y = _profil(admin, A)["yogunlasma"]
    assert y["esik"] == 6000 and y["yogun"] is False


def test_firma_kategori_dagilimi_kok_grup_kategorisiz_ayri_kur_yok(ortam):
    p = _profil(ortam[0], A)
    k = p["kategoriler"]
    h = p["harcama"]
    assert (h["try"], h["kur_yok"], h["kalem"]) == (9900, 1, 9)          # 9500 tedarikçili + 400 tedarikçisiz; O6 hariç
    sat = {r["kod"]: r for r in k["satirlar"]}
    assert set(sat) == {"K1", "K2"}                                       # K1.A kök K1'e toplanır; ad değil kod
    k1 = {S1: 3000, S2: 500, S3: 500}
    assert sat["K1"]["harcama_try"] == 4000 and sat["K1"]["hhi"] == round(sum((v / 40) ** 2 for v in k1.values()))
    assert sat["K2"]["harcama_try"] == 4500 and sat["K2"]["hhi"] == 10000
    assert (k["kategorisiz_try"], k["kategorisiz_kalem"]) == (1000, 1)
    assert k["tedarikcisiz_try"] == 400 and k["kur_yok"] == 1
    assert sum(r["harcama_try"] for r in k["satirlar"]) + k["kategorisiz_try"] + k["tedarikcisiz_try"] == h["try"]
    assert k["ad_kilidi"]["katalog"] == "grup_kategori_adlari" and k["ad_kilidi"]["sutun"]


def test_firma_egilim_bos_ay_veri_yok_onceki_yil_yok(ortam):
    p = _profil(ortam[0], A)
    e = p["egilim"]
    ay = {m["ay"]: m for m in e["aylar"]}
    # görünür verinin GERÇEK tarih aralığı: 2025-01 … 2025-07 (O7'nin 2100 onayı aralığı uzatmaz)
    assert list(ay) == ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06", "2025-07"]
    assert [ay[m]["harcama_try"] for m in list(ay)[:5]] == [1000, 2000, 3000, 3000, 900]
    assert ay["2025-05"]["kur_yok"] == 1
    for m in ("2025-06", "2025-07"):          # A'nın bu aylarda kalemi yok: 0 değil "veri yok"
        assert ay[m]["harcama_try"] is None and ay[m]["kalem"] == 0
    assert e["onceki_yil_verisi"] is False and e["donem"].startswith("dönem (")
    assert _profil(ortam[0], C)["egilim"]["tarihsiz_kalem"] == 1                          # yer tutucu onay aya konmaz


def test_firma_profili_veri_yok_ve_yetki(ortam):
    admin, iz = ortam
    d = _profil(admin, D)
    assert d["durum"] == "veri_yok" and d["yogunlasma"] is None and d["harcama"] is None and "sıfır" in d["neden"]
    assert iz.get(f"/api/icgoru/firma/{B}/profil").status_code == 404
    assert iz.get("/api/icgoru/firma/999999/profil").status_code == 404
    metin = iz.get(f"/api/icgoru/firma/{A}/profil").text
    assert "GIZLI" not in metin and "777777" not in metin
    assert _profil(iz, A)["yogunlasma"] == _profil(admin, A)["yogunlasma"]
