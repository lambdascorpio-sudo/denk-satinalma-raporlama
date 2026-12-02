"""Tur 7 T7D — M9 Risk yapısal türleri (/api/analiz/risk-turleri), M10 Özet ek (/api/analiz/ozet-ek), M11 Bulgular
para dışı aileleri (nakit TL-yıl, veri kalitesi kayıt). Uydurma fixture; gerçek veri YOK. Beklenen değerler aşağıdaki
tablodan ELLE / bağımsız formülle (uygulama fonksiyonu çağrılmadan) hesaplanır.

Firmalar: 1 A · 2 B (GIZLI — izleyici görmez) · 3 C. Kategoriler: 10 Kok1 (11 Alt → 10) · 20 Kok2.
Tedarikçiler: 1 'Ted Alfa A.Ş.' · 2 'TED ALFA' (ad kümesi 1–2) · 3 'Ted Beta Ltd. Şti.' · 5 'Ted Gama' ·
6 'TED GAMA SAN. TİC. LTD.' (ad kümesi 5–6) · 4 'Ted Gama Ltd' (yalnız B siparişinde → izleyicide sayılmaz).
Ürünler: P1 (11) · P4 (11) · P2 (20) · P3 (20, yalnız B).

 Sip Firma Ted Onay        Para/kur   Ürün mik fiyat tutar  teslim  onay_info            talep eden
 1   A     1   2025-01-10  TRY        P1  10  100   1000   OK      Onayci Bir           Ali   (talep T1)
 2   A     1   2025-02-10  TRY        P1  10  130   1300   OK      Onayci Bir           Ali   (talep T1)
 3   A     1   2025-01-19  TRY        P1  10   70    700   Hiç     Onayci Bir           Ali   (açık, yaş 60, talep T1)
 14  A     1   2025-02-20  TRY        P1   1 1500   1500   OK      (boş)                Ali   (10× şüpheli fiyat, talep T1)
 15  A     3   2025-03-01  TRY        P4   1 1000   1000   OK      Onayci Iki           Ali
 4   A     3   2025-03-01  TRY        P2   1  300    300   OK      yer tutucu 01.01.2100 Veli
 5   A     2   2025-03-05  EUR/30     P2   1  100    100   Hiç     Onayci Iki           Ali   (açık, TRY 3000, yaş 15)
 6   A     5   2025-03-06  USD/1,0    P2   1   50     50   Hiç     Onayci Iki           Ali   (KUR YOK, açık)
 7   A     6   2025-03-20  EUR/3000   P2   1    1      1   OK      Onayci Iki           Ali   (kur 10× sapma; TRY 3000)
 8   A     2   2025-03-15  EUR/31     P2   1   10     10   OK      Onayci Iki           Ali   (TRY 310)
 10–13 C  3,1,5,6 2025-02-0x TRY      P2   1  500    500   OK      Kisi 10..13          Kisi 10..13
 16  C     3   2025-02-05  TRY        P4   1  500    500   OK      Kisi 16              Kisi 16 (C·Kok1 tek tedarikçi)
 20  B     4   2025-06-01  TRY        P3   1 777777.77     Hiç     GIZLI                GIZLI (sızmamalı)
Teklifler (A, P1, talep T1, 2025-01-05): Ted 1 → 90, Ted 3 → 120 (ortalama 105).
Veri tarihi (izleyici, A+C): 2025-03-20.
"""
import json
import math
import sqlite3

import pytest
from fastapi.testclient import TestClient
from tests.test_firma_yetki_detektor import _kural_ver  # Tur 35-A: eski PUT /veri-yetkisi yerine profil düzenlemesi

A, B, C = 1, 2, 3
RISK = "/api/analiz/risk-turleri"
OZET = "/api/analiz/ozet-ek"
BULGU = "/api/bulgular/"
YT = "1 - Onayci Bir / 01.01.2100 00:00:00"


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _seed(db_path):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'A1','Firma A'),(2,'B2','GIZLI-B-FIRMA'),(3,'C3','Firma C')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'Ted Alfa A.Ş.'),(2,'TED ALFA'),"
      "(3,'Ted Beta Ltd. Şti.'),(4,'Ted Gama Ltd'),(5,'Ted Gama'),(6,'TED GAMA SAN. TİC. LTD.')")
    x("INSERT INTO product_categories(id, name, parent_id) VALUES(10,'Kok1',NULL),(11,'Alt',10),(20,'Kok2',NULL)")
    x("INSERT INTO products(id, code, name, category_id) VALUES(1,'P1','Urun 1',11),(4,'P4','Urun 4',11),"
      "(2,'P2','Urun 2',20),(3,'GIZLI-B-URUN','GIZLI-B-URUN',20)")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
          "approval_info, requestor, internal_req_no, order_type, source) VALUES(?,?,?,?,?,?,?,?,?,?,'PO001','SA')")

    def on(ad, gun="10.01.2025"):
        return f"1 - {ad} / {gun} 10:00:00"

    for r in [
        (1, 'S1', A, 1, '2025-01-10', 'TRY', 1.0, on('Onayci Bir'), 'Ali', 'T1'),
        # S2/S3/S14 P1 teklifleri talep bağıyla (T1): yalnız pencere eşleşmesi artık olası teklif (denetim siparis-kimlik B2)
        (2, 'S2', A, 1, '2025-02-10', 'TRY', 1.0, on('Onayci Bir'), 'Ali', 'T1'),
        (3, 'S3', A, 1, '2025-01-19', 'TRY', 1.0, on('Onayci Bir'), 'Ali', 'T1'),
        (14, 'S14', A, 1, '2025-02-20', 'TRY', 1.0, None, 'Ali', 'T1'),
        (15, 'S15', A, 3, '2025-03-01', 'TRY', 1.0, on('Onayci Iki'), 'Ali', None),
        (4, 'S4', A, 3, '2025-03-01', 'TRY', 1.0, YT, 'Veli', None),
        (5, 'S5', A, 2, '2025-03-05', 'EUR', 30.0, on('Onayci Iki'), 'Ali', None),
        (6, 'S6', A, 5, '2025-03-06', 'USD', 1.0, on('Onayci Iki'), 'Ali', None),
        (7, 'S7', A, 6, '2025-03-20', 'EUR', 3000.0, on('Onayci Iki'), 'Ali', None),
        (8, 'S8', A, 2, '2025-03-15', 'EUR', 31.0, on('Onayci Iki'), 'Ali', None),
        (10, 'S10', C, 3, '2025-02-01', 'TRY', 1.0, on('Kisi 10'), 'Kisi 10', None),
        (11, 'S11', C, 1, '2025-02-02', 'TRY', 1.0, on('Kisi 11'), 'Kisi 11', None),
        (12, 'S12', C, 5, '2025-02-03', 'TRY', 1.0, on('Kisi 12'), 'Kisi 12', None),
        (13, 'S13', C, 6, '2025-02-04', 'TRY', 1.0, on('Kisi 13'), 'Kisi 13', None),
        (16, 'S16', C, 3, '2025-02-05', 'TRY', 1.0, on('Kisi 16'), 'Kisi 16', None),
        (20, 'B-SIPARIS-9999', B, 4, '2025-06-01', 'TRY', 1.0, on('GIZLI-B-ONAY'), 'GIZLI-B-TALEPCI', None),
    ]:
        x(po, r)
    it = ("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status, "
          "invoice_status) VALUES(?,?,?,?,?,?,?,?)")
    for r in [(1, 1, 1, 10, 100, 1000, 'OK', 'OK'), (2, 2, 1, 10, 130, 1300, 'OK', 'OK'),
              (3, 3, 1, 10, 70, 700, 'Hiç', 'Hiç'), (14, 14, 1, 1, 1500, 1500, 'OK', 'OK'),
              (15, 15, 4, 1, 1000, 1000, 'OK', 'OK'), (4, 4, 2, 1, 300, 300, 'OK', 'OK'),
              (5, 5, 2, 1, 100, 100, 'Hiç', 'Hiç'), (6, 6, 2, 1, 50, 50, 'Hiç', 'Hiç'),
              (7, 7, 2, 1, 1, 1, 'OK', 'OK'), (8, 8, 2, 1, 10, 10, 'OK', 'OK'),
              (10, 10, 2, 1, 500, 500, 'OK', 'OK'), (11, 11, 2, 1, 500, 500, 'OK', 'OK'),
              (12, 12, 2, 1, 500, 500, 'OK', 'OK'), (13, 13, 2, 1, 500, 500, 'OK', 'OK'),
              (16, 16, 4, 1, 500, 500, 'OK', 'OK'),
              (20, 20, 3, 1, 777777.77, 777777.77, 'Hiç', 'Hiç')]:
        x(it, r)
    # Tur 47 A: teslim edilmiş = stok girişi dolu (kullanıcı tanımı 3; açık = stok girişi boş ya da 'Kısmen'). 'OK' kalemler
    # siparişin onay günü stoğa girmiş sayılır — açık/teslim ayrımı tablodaki 'teslim' sütunuyla aynı kalır
    x("UPDATE order_items SET stock_entry_date = (SELECT approval_date FROM purchase_orders po "
      "WHERE po.id = order_items.order_id) WHERE delivery_status = 'OK'")
    # Tur 42 TEK birim kuralı: teklifle kıyaslanan kalemler (P1 · P4/S15) ve teklifleri AYNI birimde (birimsiz kalem
    # teklifle kıyaslanmaz — unit_unknown)
    x("UPDATE order_items SET unit = 'AD' WHERE id IN (1, 2, 3, 14, 15)")
    q = ("INSERT INTO quotes(internal_req_no, supplier_id, company_id, product_id, price, currency, quote_date, unit) "
         "VALUES(?,?,?,?,?,?,?,'AD')")
    for r in [('T1', 1, A, 1, 90, 'TRY', '2025-01-05'), ('T1', 3, A, 1, 120, 'TRY', '2025-01-05')]:
        x(q, r)
    c.commit()
    c.close()


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    for k, v in [("analiz_tek_kaynak_esik_tl", 100), ("risk_kilit_kisi_min_siparis", 2)]:
        assert admin_client.put(f"/api/settings/{k}", json={"value": str(v)}).status_code == 200
    return admin_client


def _kullanici(ortam, ad, firmalar=None, kurallar=None):
    from app.main import app
    ortam.post("/api/auth/users", json={"username": ad, "password": "Gecici-1234", "role": "viewer"})
    uid = next(u["id"] for u in ortam.get("/api/auth/users").json() if u["username"] == ad)
    if firmalar is not None:
        _firma_ver(ortam, uid, firmalar, tum=False)
    if kurallar is not None:
        _kural_ver(ortam, uid, kurallar)
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": ad, "password": "Gecici-1234"}).status_code == 200
    assert c.post("/api/auth/change-password",
                  json={"old_password": "Gecici-1234", "new_password": "Izleyici-Sifre-9"}).status_code == 200
    return c


@pytest.fixture
def izleyici(ortam):
    return _kullanici(ortam, "izl", firmalar=[A, C])


def _get(c, yol, **q):
    r = c.get(yol, params=q)
    assert r.status_code == 200, r.text
    return r.json()


def _hhi(paylar):          # BAĞIMSIZ: Σ (pay %)²
    t = sum(paylar)
    return sum((v / t * 100) ** 2 for v in paylar)


# ═══ M9 RİSK ═════════════════════════════════════════════════════════════════════════════════════

def test_yogunlasma_firma_kategori_hhi_bagimsiz(izleyici):
    y = _get(izleyici, RISK)["turler"]["yogunlasma"]
    grup = {(r["company_id"], r["grup_id"]): r for r in y["satirlar"]}
    # A · Kok1: Ted1 = 1000+1300+700+1500 = 4500, Ted3 = 1000 · A · Kok2: Ted2 3000+310, Ted3 300, Ted6 3000 (Ted5 kur yok)
    assert grup[(A, 10)]["hhi"] == round(_hhi([4500, 1000]))
    assert grup[(A, 10)]["baskin_tedarikci"] == "Ted Alfa A.Ş."
    assert grup[(A, 20)]["hhi"] == round(_hhi([3310, 300, 3000]))
    # C · Kok2: dört eşit tedarikçi → HHI tam 2.500 = eşik → "üstü" değil (sınır dahil değil)
    assert (C, 20) not in grup and y["hesaplanan_grup"] == 4
    # C · Kok1: tek tedarikçi → HHI 10.000 ama Yoğunlaşma DEĞİL (tek kaynak türünün işi; en az 2 tedarikçi)
    assert (C, 10) not in grup
    assert y["sayi"] == 2 and y["birim"] == "firma × kategori" and y["esik"] == 2500.0
    assert y["kur_yok"] == 1


def test_dovizli_taahhut_para_birimi_ayri_kur_yok(izleyici):
    d = _get(izleyici, RISK)["turler"]["dovizli_taahhut"]
    pb = {p["currency"]: p for p in d["para_birimleri"]}
    assert pb["EUR"]["tutar"] == 100 and pb["EUR"]["tutar_try"] == 3000
    assert pb["USD"]["tutar"] == 50 and pb["USD"]["tutar_try"] is None and pb["USD"]["kur_yok"] == 1
    assert d["sayi"] == 2 and d["kur_yok"] == 1
    assert "toplam" not in d and "toplam_try" not in d          # para birimleri arası toplam YOK


def test_kilit_kisi_ad_yalniz_admin(ortam, izleyici):
    k = _get(izleyici, RISK)["turler"]["kilit_kisi"]
    rows = {(r["company_id"], r["grup_id"], r["rol"]): r for r in k["satirlar"]}
    # A·Kok1: talep eden Ali 5/5 (onaylayan Onayci Bir 3/4 = %75 → değil) · A·Kok2: onaylayan Onayci Iki 4/4 (S4 yer
    # tutucu sayılmaz), talep eden Ali 5/6 = %83,3 → değil · C: herkes farklı
    assert set(rows) == {(A, 10, "talep_eden"), (A, 20, "onaylayan")}
    assert rows[(A, 20, "onaylayan")]["bilinen_siparis"] == 4 and rows[(A, 20, "onaylayan")]["pay_pct"] == 100.0
    assert all(r["kisi"] is None for r in k["satirlar"]) and k["sayi"] == 2
    adm = _get(ortam, RISK)["turler"]["kilit_kisi"]
    assert {r["kisi"] for r in adm["satirlar"] if r["company_id"] == A} == {"Ali", "Onayci Iki"}


def test_oynak_tek_kaynak_cv_10x_haric(izleyici):
    o = _get(izleyici, RISK)["turler"]["oynak_tek_kaynak"]
    fiyat = [100, 130, 70]                    # 1500 10× şüpheli → hariç
    ort = sum(fiyat) / 3
    cv = math.sqrt(sum((p - ort) ** 2 for p in fiyat) / 3) / ort * 100
    assert o["sayi"] == 1 and o["satirlar"][0]["product_id"] == 1
    assert o["satirlar"][0]["cv_pct"] == round(cv, 1) and o["satirlar"][0]["alim"] == 3
    assert o["supheli_disi_kalem"] == 1


def test_oynak_esik_ayardan(ortam, izleyici):
    assert ortam.put("/api/settings/risk_oynak_cv_pct", json={"value": "30"}).status_code == 200
    assert _get(izleyici, RISK)["turler"]["oynak_tek_kaynak"]["sayi"] == 0


def test_kilitli_turler_ve_sayac_disi(izleyici):
    r = _get(izleyici, RISK)
    assert [k["key"] for k in r["kilitli"]] == ["gercek_gecikme", "bakiye_riski", "bekleyen_talep", "iade_riski"]
    assert r["sayaca_girer"] is False and "toplam" not in r


def test_risk_sayaci_degismez(izleyici):
    """Üst çubuk sayacı /api/analytics/risk'in işlem türlerinden (konuSayisi): yapısal türler o uca GİRMEZ.
    T15D (Mesaj 14 KAPI 1): gecikmiş açık kalem bir işlem türü olarak eklendi (bilinçli değişiklik)."""
    r = _get(izleyici, "/api/analytics/risk")
    assert set(r["totals"]) == {"single_source_products", "late_invoice_suppliers", "old_pending_orders", "gecikmis_kalem"}
    assert not any(k in json.dumps(r) for k in ("yogunlasma", "kilit_kisi", "dovizli", "oynak"))


def test_risk_veri_yok_sifir_degil(izleyici):
    t = _get(izleyici, RISK, year=2031)["turler"]
    for ad in ("yogunlasma", "dovizli_taahhut", "kilit_kisi", "oynak_tek_kaynak"):
        assert t[ad]["sayi"] is None and t[ad]["veri_yok"] is True, ad


# ═══ M10 ÖZET ════════════════════════════════════════════════════════════════════════════════════

def test_acik_taahhut_yas_kovalari(izleyici):
    a = _get(izleyici, OZET)["acik_taahhut"]
    kova = {k["kova"]: k for k in a["kovalar"]}
    # S3 700 TRY yaş 60 → 31-60 · S5 3000 TRY yaş 15 → 0-30 · S6 USD kur yok (0-30, tutara girmez)
    assert a["toplam_try"] == 3700 and a["kur_yok"] == 1 and a["kalem"] == 3 and a["reference_date"] == "2025-03-20"
    assert kova["0-30"]["tutar_try"] == 3000 and kova["0-30"]["kur_yok"] == 1
    assert kova["31-60"]["tutar_try"] == 700 and kova["61-90"]["tutar_try"] == 0.0


def test_tam_teslim_zamaninda_kilitli(izleyici):
    o = _get(izleyici, OZET)
    t = o["teslim"]["tam_teslim"]
    assert t["tam_kalem"] == 12 and t["bilinen_kalem"] == 15 and t["pct"] == round(12 / 15 * 100, 1)
    assert o["teslim"]["zamaninda"] == "kilitli"
    assert {k["key"] for k in o["kilitli"]} == {"zamaninda", "butce", "yildan_yila"}


def test_kontrol_altindaki_harcama_dort_parca(izleyici):
    k = _get(izleyici, OZET, company_id=A)["kontrol"]
    p = {ad: v["tutar_try"] for ad, v in k["parcalar"].items()}
    # P1 teklifli (T1 teklifleri): S1/S2/S3 onaylı 3000 · S14 onaysız 1500 · P4/P2 teklifsiz: onaylı 1000+3000+3000+310
    # · S4 yer tutucu onay → ikisi de yok 300 · S6 kur yok hariç
    assert p == {"teklifli_onayli": 3000, "yalniz_teklifli": 1500, "yalniz_onayli": 7310, "ikisi_yok": 300,
                 "baglanamaz": 0, "olasi": 0}            # olası teklif ayrı parça (denetim siparis-kimlik B2)
    assert k["pct"] == round(3000 / 12110 * 100, 2) and k["kur_yok"] == 1


def test_gerceklesen_tasarruf_ortalama_teklif(izleyici):
    t = _get(izleyici, OZET, company_id=A)["tasarruf"]
    # ortalama teklif 105: S1 (105−100)×10 + S2 (105−130)×10 + S3 (105−70)×10 = 150; S14 1500 10× → teklifler dışlanır
    assert t["try"]["tutar"] == 150 and t["try"]["kalem"] == 3 and t["doviz"] == []


def test_doviz_enflasyon_kur_sapmasi(izleyici):
    o = _get(izleyici, OZET)
    assert o["doviz"]["kur_yok"] == 1
    assert o["kur_sapmasi"]["sayi"] == 1
    assert "endeks_son" in o["enflasyon"]


def test_ozet_veri_yok_sifir_degil(izleyici):
    o = _get(izleyici, OZET, year=2031)
    assert o["acik_taahhut"]["toplam_try"] is None and o["acik_taahhut"]["veri_yok"] is True
    assert o["kontrol"]["durum"] == "veri_yok" and o["kontrol"]["pct"] is None


def test_sutun_kurali_kapsam_disi_sifir_demez(kapali_tablolar, ortam):
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    c = _kullanici(ortam, "stn", firmalar=[A, C], kurallar=[{"field": "evrak_tipi", "values": ["PO001"]}])
    o = _get(c, OZET)
    assert o["kontrol"]["durum"] == "kapsam_disi" and o["kontrol"]["pct"] is None
    assert o["tasarruf"]["durum"] == "kapsam_disi" and o["tasarruf"]["try"] is None
    kil = {k["key"]: k for k in _get(c, RISK)["kilitli"]}
    assert kil["bakiye_riski"]["kapsam_disi"] is True and kil["bekleyen_talep"]["kapsam_disi"] is True


def test_yetki_disi_sizmaz(izleyici):
    for yol in (RISK, OZET):
        metin = json.dumps(_get(izleyici, yol), ensure_ascii=False)
        assert "GIZLI" not in metin and "777777" not in metin, yol
    assert izleyici.get(RISK, params={"company_id": B}).status_code == 403
    assert izleyici.get(OZET, params={"company_id": B}).status_code == 403


# ═══ M11 BULGULAR ════════════════════════════════════════════════════════════════════════════════

def _kural(j, k):
    return next(b for b in j["items"] if b["kural"] == k)


def test_para_disi_aileler(izleyici):
    j = _get(izleyici, BULGU)
    n = _kural(j, "acik-taahhut-tlyil")
    assert n["grup"] == "nakit" and n["tutar_try"] is None and n["deger_birim"] == "TL-yıl"
    # Tur 17: sayı = Özet 'Açık taahhüt' siparişi (kursuz açık kalemli sipariş dahil: 3); TL-yıl yalnız 2'sinden
    assert n["deger"] == round(700 * 60 / 365 + 3000 * 15 / 365, 2) and n["sayi"] == 3 and n["kur_yok"] == 1
    y = _kural(j, "yer-tutucu-tarih")
    assert y["grup"] == "kalite" and y["sayi"] == 1 and y["deger"] == 1 and y["tutar_try"] is None
    k = _kural(j, "kur-sapmasi")
    assert k["sayi"] == 1 and k["kanit"]["satirlar"][0]["ad"] == "S7"
    t = _kural(j, "tedarikci-tekrar")
    assert t["sayi"] == 4 and t["deger_birim"] == "kayıt"        # {1,2} + {5,6} ad kümesi; B'nin 4'ü görünmez
    for b in j["items"]:
        if b["grup"] in ("nakit", "kalite"):
            assert b["tutar_try"] is None, b["kural"]            # para aileleriyle hiçbir yoldan toplanmaz


def test_kimlik_tekrari_admin_b_dahil(ortam):
    assert _kural(_get(ortam, BULGU), "tedarikci-tekrar")["sayi"] == 5


def test_para_disi_durum_mekanizmasi(ortam, izleyici):
    r = ortam.post("/api/bulgular/eylem", json={"kural": "kur-sapmasi", "eylem": "isaretle"})
    assert r.status_code == 200, r.text
    assert _kural(_get(ortam, BULGU), "kur-sapmasi")["durum"] == "isaretli"
    kis = _get(izleyici, BULGU)                   # kısıtlı görünüm: durum alanı yok
    assert "durum" not in _kural(kis, "kur-sapmasi") and kis["basis"]["kisitli"] is True


def test_para_disi_veri_yok(izleyici):
    j = _get(izleyici, BULGU, year=2031)
    for k in ("acik-taahhut-tlyil", "yer-tutucu-tarih", "kur-sapmasi", "tedarikci-tekrar"):
        b = _kural(j, k)
        assert b["hesap"] == "veri_yok" and b["sayi"] is None and b["deger"] is None, k


# ═══ T8B — denetim T7D bulguları (B2–B4, Ş1) + yeşil kalan mutasyonların testleri ═════════════════════
# Elle beklenen değerler; fixture üstüne yalnız UYDURMA ek satır / güncelleme. (B1 ve B4 ekranı: vitest t7d-yapisal)

def _db(db_path, *sql):
    c = sqlite3.connect(db_path)
    for s in sql:
        if isinstance(s, tuple):
            c.execute(*s)
        else:
            c.execute(s)
    c.commit()
    c.close()
    from app.services.analytics import icgoru as I
    I.onbellek_temizle()                       # doğrudan DB yazımı veri sürümünü artırmaz


def _baglanti():
    from app.database import get_db
    return get_db()


def _k(oid, tarih, tl, kur=1.0, ds="Hiç"):
    """Uydurma açık kalem (acik_taahhut / tl_yil girdisi)."""
    return {"order_id": oid, "order_no": f"U{oid}", "approval_date": tarih, "donem_tarihi": tarih, "tl": tl, "kur": kur,
            "delivery_status": ds,   # T24A: kalem dönem tarihini taşır (sipariş tarihi yoksa = onay)
            "stock_entry_date": None}   # Tur 47 A: açık tanımı stok girişine bakar (boş = teslim edilmemiş)


def test_t8b_b2_ozet_kur_sapmasi_veri_yok_sifir_degil(izleyici):
    o = _get(izleyici, OZET, year=2031)
    assert o["kur_sapmasi"]["sayi"] is None and o["kur_sapmasi"]["veri_yok"] is True
    assert _get(izleyici, OZET)["kur_sapmasi"] == {"sayi": 1, "birim": "sipariş", "veri_yok": False}


def test_t8b_b3_nakit_tumu_tarihsiz_veri_yok(izleyici, db_path):
    # A'nın açık kalemleri S3, S5, S6: üçünün de onay tarihi yok → TL-yıl hesaplanamaz, "temiz 0" DEĞİL
    _db(db_path, "UPDATE purchase_orders SET approval_date = NULL WHERE id IN (3, 5, 6)")
    n = _kural(_get(izleyici, BULGU), "acik-taahhut-tlyil")
    assert n["hesap"] == "veri_yok" and n["sayi"] is None and n["deger"] is None
    assert "tarih yok 3" in n["neden"]
    assert {"metin": "dönem tarihi yok / yer tutucu", "sayi": 3} in n["haric"]   # T24A: dönem tarihi


def test_t8b_b3_nakit_tutar_bos_ayri_sayac(izleyici, db_path):
    # S3 (TRY) tutarı boş, S5/S6 tarihsiz → hiçbir kalem TL-yıla girmez; tutarı boş kalem ayrı sayılır
    _db(db_path, "UPDATE order_items SET amount_excl_tax = NULL WHERE id = 3",
        "UPDATE purchase_orders SET approval_date = NULL WHERE id IN (5, 6)")
    n = _kural(_get(izleyici, BULGU), "acik-taahhut-tlyil")
    assert n["hesap"] == "veri_yok" and n["deger"] is None and n["kur_yok"] == 0
    assert {"metin": "tutar boş", "sayi": 1} in n["haric"]


def test_t8b_b3_tl_yil_tutar_yok_sayaci():
    from app.routers import analiz_ekranlari as AE
    ty = AE.tl_yil([_k(1, "2025-01-01", None), _k(2, "2025-01-01", None, kur=None), _k(3, "2025-01-01", 100.0)],
                   "2025-01-31")
    assert ty["tutar_yok"] == 1 and ty["kur_yok"] == 1 and ty["acik_kalem"] == 3
    assert ty["tl_yil"] == round(100 * 30 / 365, 2) and ty["siparis"] == 1


def test_t8b_b4_acik_taahhut_tarih_yok_kovasi_toplami_tutar():
    from app.routers import analiz_ekranlari as AE
    a = AE.acik_taahhut([_k(1, "2025-01-21", 100.0), _k(2, None, 40.0), _k(3, "2025-02-05", 7.0)], "2025-01-31")
    # U3 onayı veri tarihinden sonra (yaş < 0) → tarih yok; U2 tarihsiz → tarih yok
    assert a["toplam_try"] == 147 and a["tarih_yok"]["tutar_try"] == 47 and a["tarih_yok"]["kalem"] == 2
    assert sum(k["tutar_try"] for k in a["kovalar"]) + a["tarih_yok"]["tutar_try"] == a["toplam_try"]


def test_t8b_m7_yas_kovasi_siniri_30():
    from app.routers import analiz_ekranlari as AE
    a = AE.acik_taahhut([_k(1, "2025-01-01", 10.0), _k(2, "2025-01-02", 20.0)], "2025-01-31")   # yaş 30 · 29
    b = AE.acik_taahhut([_k(3, "2024-12-31", 5.0)], "2025-01-31")                               # yaş 31
    assert {k["kova"]: k["tutar_try"] for k in a["kovalar"]}["0-30"] == 30
    assert {k["kova"]: k["tutar_try"] for k in b["kovalar"]} == {"0-30": 0.0, "31-60": 5, "61-90": 0.0, "90+": 0.0}


def test_t8b_m10_tarihsiz_kalem_tl_yila_girmez():
    from app.routers import analiz_ekranlari as AE
    ty = AE.tl_yil([_k(1, "2025-01-01", 365.0), _k(2, None, 1000.0)], "2025-01-31")
    assert ty["tarih_yok"] == 1 and ty["siparis"] == 1 and [r["order_id"] for r in ty["satirlar"]] == [1]
    assert ty["tl_yil"] == 30.0


def test_t8b_m15_nakit_tumu_kur_yok_veri_yok(izleyici, db_path):
    # S3 teslim edildi, S5 kuru 1,0 (kur yok) → açık S5 + S6 ikisi de kursuz
    # Tur 47 A: teslim = stok girişi dolu → S3'e stok girişi de verilir
    _db(db_path, "UPDATE order_items SET delivery_status = 'OK', stock_entry_date = '2025-02-01' WHERE id = 3",
        "UPDATE purchase_orders SET exchange_rate = 1.0 WHERE id = 5")
    n = _kural(_get(izleyici, BULGU), "acik-taahhut-tlyil")
    assert n["hesap"] == "veri_yok" and n["kur_yok"] == 2 and "kuru yok (kur yok 2)" in n["neden"]


def test_t8b_m2_kontrol_paydasi_bag_sinanamayan_dahil(monkeypatch):
    from app.routers import analiz_ekranlari as AE
    from app.services.analytics import uyum as U
    ks = [{"order_id": 1, "tl": 300.0, "kur": 1.0, "_teklif": "teklifli"},
          {"order_id": 1, "tl": 100.0, "kur": 1.0, "_teklif": "baglanamaz"}]
    monkeypatch.setattr(U, "teklif_durumlu_kalemler", lambda *a: (ks, {}, None))
    monkeypatch.setattr(U, "_teklif_kilidi", lambda *a: None)
    monkeypatch.setattr(U, "_siparisler", lambda xs: {1: {"onay": (True,)}})
    monkeypatch.setattr(AE, "kapsam_disi_durumu", lambda *a: None)
    k = AE.kontrol_altinda(None, None, None)
    assert k["toplam_try"] == 400 and k["pct"] == 75.0 and k["parcalar"]["baglanamaz"]["tutar_try"] == 100


def test_t8b_m5_gerceklesen_tasarruf_en_az_iki_aday(monkeypatch):
    from app.routers import analiz_ekranlari as AE
    from app.services.analytics import tasarruf as T
    it = {"currency": "TL", "product_id": 1, "item_id": 1, "unit_price": 10.0, "quantity": 2}
    monkeypatch.setattr(AE, "etiket_sozlugu", lambda conn: {})      # tesis kapısı kapalı: kırılım test_tesis_kirilim'de
    monkeypatch.setattr(T, "tasarruf", lambda *a: {"items": [
        {**it, "candidate_quotes": 1, "median_quote_price": 100.0},            # tek aday: girmez
        {**it, "candidate_quotes": 2, "median_quote_price": 12.0}], "basis": {"items_matched": 2}})
    t = AE.gerceklesen_tasarruf(None, None, None)
    assert t["try"] == {"currency": "TL", "tutar": 4.0, "kalem": 1, "urun": 1}


def test_t8b_m6_tedarikci_tekrari_firma_yil_suzgeci(ortam):
    # C'nin tedarikçileri 3, 1, 5, 6: yalnız {5, 6} kümesi (2'nin ve 4'ün siparişi C'de yok)
    assert _kural(_get(ortam, BULGU, company_id=C), "tedarikci-tekrar")["sayi"] == 2
    from app.routers import analiz_ekranlari as AE
    from app.filters import po_filter
    conn = _baglanti()
    try:
        assert AE.tedarikci_tekrari(conn, *po_filter(2024, None))["sayi"] == 0     # 2024'te sipariş yok
    finally:
        conn.close()


def test_t8b_m13_kilit_kisi_esik_dahil_degil(ortam, izleyici):
    # A·Kok1 onaylayan Onayci Bir 3/4 = tam %75 → eşik 75 iken "üstü" DEĞİL; A·Kok2 talep eden Ali 5/6 = %83,3 → üstü
    assert ortam.put("/api/settings/risk_kilit_kisi_pay_pct", json={"value": "75"}).status_code == 200
    rows = {(r["company_id"], r["grup_id"], r["rol"]) for r in _get(izleyici, RISK)["turler"]["kilit_kisi"]["satirlar"]}
    assert (A, 10, "onaylayan") not in rows and (A, 20, "talep_eden") in rows


def _p4_teklifleri(db_path, *fiyatlar):
    """A · P4 (S15: 1 × 1000 TRY, onay 2025-03-01) için uydurma teklifler — talep bağıyla (T15); yalnız pencere
    eşleşmesi artık olası teklif, tasarrufa girmez (denetim siparis-kimlik B2). Teklif veren rakip (tedarikçi 4): kalemin kendi
    tedarikçisinin (3) teklifleri kıyas değildir (Tur 81 hüküm 9)."""
    _db(db_path, "UPDATE purchase_orders SET internal_req_no = 'T15' WHERE id = 15",
        *[("INSERT INTO quotes(internal_req_no, supplier_id, company_id, product_id, price, currency, "
           "quote_date, unit) VALUES('T15', 4, 1, 4, ?, 'TRY', '2025-02-27', 'AD')", (f,)) for f in fiyatlar])


def test_t8b_s1_aday_teklifler_kendi_aralarinda_10x_kalem_disi(ortam, db_path):
    # 900 · 950 · 9500: her biri kalem fiyatına (1000) göre 10× içinde, ama en yüksek/en düşük = 10,56× → kalem dışı
    _p4_teklifleri(db_path, 900, 950, 9500)
    t = _get(ortam, OZET, company_id=A)["tasarruf"]
    assert t["try"]["tutar"] == 150 and t["try"]["kalem"] == 3          # yalnız P1 kalemleri (T7D testiyle aynı)
    from app.services.analytics import tasarruf as T
    conn = _baglanti()
    try:
        r = T.tasarruf(conn, None, A)
    finally:
        conn.close()
    assert 15 not in {k["item_id"] for k in r["items"]}


def test_t8b_s1_tam_10x_temiz(ortam, db_path):
    # 900 · 9000 = tam 10× → temiz (tek yardımcı: 10×'u AŞARSA şüpheli); ortalama 4950 → (4950 − 1000) × 1 = 3950
    _p4_teklifleri(db_path, 900, 9000)
    t = _get(ortam, OZET, company_id=A)["tasarruf"]
    assert t["try"]["tutar"] == 150 + 3950 and t["try"]["kalem"] == 4
