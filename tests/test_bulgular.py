"""Tur 5 Dalga 3 — Bulgular (/api/bulgular). Uydurma fixture; gerçek veri YOK.

Firmalar: 1 A · 2 B (GIZLI — izleyici görmez) · 3 C. Tedarikçi: 1 X · 2 Y · 3 GIZLI-B-TED. Ürünler: 1 P1 · 2 P2 · 3 P3.

  Sip  Firma Ted Onay        Para/kur   Kalem                    Teslim / fatura
  O1   A     X   2025-01-10  TRY        P1 10 × 100              OK / OK
  O2   A     X   2025-02-10  TRY        P1 10 × 120  (önceki alım O3 90 → 300 TL fazla ödeme; Y'nin 90'ı → fırsat)
  O3   A     Y   2025-01-20  TRY        P1  5 × 90
  O4   C     X   2025-03-01  TRY        P1  1 × 80   (kardeş firma daha ucuz)
  O5   A     X   2025-02-15  USD/1,0    P2  1 × 50   (kur yok)
  O6   A     X   2025-03-15  USD/1,0    P2  1 × 60   (pahalı ama KUR YOK → tutara girmez, "kur yok 1")
  O7   A     Y   2025-01-05  TRY        P3  1 × 600.000  onay kaydı boş · OK / Hiç, stok girişi 2025-01-06 (faturasız)
  O8   A     X   2024-10-01  TRY        P3  1 × 1.000    teslim Hiç (açık, 165 gün)
  O9   B     GZ  2025-02-01  TRY        P1  1 × 777.777,77 (GIZLI)
Teklif yok (başta) → teklif dayanaklı kurallar "veri yok"/"kilitli", 0 DEĞİL.
"""
import sqlite3

import pytest
from fastapi.testclient import TestClient
from tests.test_firma_yetki_detektor import _kural_ver  # Tur 35-A: eski PUT /veri-yetkisi yerine profil düzenlemesi

A, B, C = 1, 2, 3
X, Y, GZ = 1, 2, 3
URL = "/api/bulgular/"


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _seed(db_path):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'A1','Firma A'),(2,'B2','GIZLI-B-FIRMA'),(3,'C3','Firma C')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'TedX'),(2,'TedY'),(3,'GIZLI-B-TED')")     # Tur 81-B: 'Ted X'/'Ted Y' ad benzer sayılır, rakip olmaz
    x("INSERT INTO products(id, code, name) VALUES(1,'P1','Urun 1'),(2,'P2','Urun 2'),(3,'P3','Urun 3')")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, currency, "
          "exchange_rate, approval_info, requestor, source, order_type) VALUES(?,?,?,?,?,?,?,?,?,?,'SA','PO001')")
    for r in [(1, 'O1', A, X, '2025-01-09', '2025-01-10', 'TRY', 1.0, '1 - ALI / 10.01.2025 12:00:00', 'ali'),
              (2, 'O2', A, X, '2025-02-09', '2025-02-10', 'TRY', 1.0, '1 - ALI / 10.02.2025 12:00:00', 'ali'),
              (3, 'O3', A, Y, '2025-01-19', '2025-01-20', 'TRY', 1.0, '1 - ALI / 20.01.2025 12:00:00', 'ali'),
              (4, 'O4', C, X, '2025-02-28', '2025-03-01', 'TRY', 1.0, '1 - CEM / 01.03.2025 12:00:00', 'cem'),
              (5, 'O5', A, X, '2025-02-14', '2025-02-15', 'USD', 1.0, '1 - ALI / 15.02.2025 12:00:00', 'ali'),
              (6, 'O6', A, X, '2025-03-14', '2025-03-15', 'USD', 1.0, '1 - ALI / 15.03.2025 12:00:00', 'ali'),
              (7, 'O7', A, Y, '2025-01-04', '2025-01-05', 'TRY', 1.0, '', 'ali'),
              (8, 'O8', A, X, '2024-09-30', '2024-10-01', 'TRY', 1.0, '1 - ALI / 01.10.2024 12:00:00', 'ali'),
              (9, 'O9', B, GZ, '2025-01-31', '2025-02-01', 'TRY', 1.0, '', 'GIZLI-B-TALEPCI')]:
        x(po, r)
    oi = ("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status, "
          "invoice_status, stock_entry_date) VALUES(?,?,?,?,?,?,?,?,?)")
    for (i, o, p, q, f, d, fa, st) in [
            (1, 1, 1, 10, 100, 'OK', 'OK', '2025-01-11'), (2, 2, 1, 10, 120, 'OK', 'OK', '2025-02-11'),
            (3, 3, 1, 5, 90, 'OK', 'OK', '2025-01-21'), (4, 4, 1, 1, 80, 'OK', 'OK', '2025-03-02'),
            (5, 5, 2, 1, 50, 'OK', 'OK', '2025-02-16'), (6, 6, 2, 1, 60, 'OK', 'OK', '2025-03-16'),
            (7, 7, 3, 1, 600000, 'OK', 'Hiç', '2025-01-06'), (8, 8, 3, 1, 1000, 'Hiç', 'Hiç', None),
            (9, 9, 1, 1, 777777.77, 'OK', 'OK', '2025-02-02')]:
        x(oi, (i, o, p, q, f, q * f, d, fa, st))
    c.commit()
    c.close()


def _teklif_ekle(db_path):
    c = sqlite3.connect(db_path)
    # A'nın P1 teklifi (Y, 95) O2'nin onayından önce, O2 ile AYNI dahili talep → O2 için (120−95)×10 = 250 TL en ucuz
    # teklife göre. Denetim siparis-kimlik B2 (2026-10-04): yalnız pencere eşleşmesi "olası teklif" — bulguya girmez;
    # bu yüzden bağ talep no ile kurulur (eskiden pencereyle), sayı aynı.
    # Tur 42 TEK birim kuralı: O2 kalemi ve teklifi AYNI birimde (birimsiz kalem teklifle kıyaslanmaz — unit_unknown).
    c.execute("INSERT INTO quotes(id, company_id, product_id, supplier_id, price, currency, quote_date, internal_req_no, "
              "internal_req_key, unit) VALUES(1, 1, 1, 2, 95, 'TRY', '2025-02-01', 'UYD-T2', 'UYD-T2', 'AD')")
    c.execute("UPDATE purchase_orders SET internal_req_no='UYD-T2', internal_req_key='UYD-T2' WHERE id=2")
    c.execute("UPDATE order_items SET unit='AD' WHERE id=2")
    c.commit()
    c.close()


def _izleyici(admin, ad, firmalar=None, tum=False):
    r = admin.post("/api/auth/users", json={"username": ad, "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == ad)
    _firma_ver(admin, uid, firmalar or [], tum=tum)
    from app.main import app
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": ad, "password": "Gecici-1234"}).status_code == 200
    assert c.post("/api/auth/change-password",
                  json={"old_password": "Gecici-1234", "new_password": "Izleyici-2026-Q"}).status_code == 200
    return c, uid


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _kural(resp, kural):
    assert resp.status_code == 200, resp.text
    return next(b for b in resp.json()["items"] if b["kural"] == kural)


def _eylem(c, kural, eylem, params=None, **ek):
    return c.post("/api/bulgular/eylem", params=params or {}, json={"kural": kural, "eylem": eylem, **ek})


# ── Kural hesapları ─────────────────────────────────────────────────────────────────────────────

def test_on_bir_kural_ve_hesap_durumlari(ortam):
    j = ortam.get(URL).json()
    assert [b["kural"] for b in j["items"]] and len(j["items"]) == 19   # Tur 7: +4 para dışı kural (nakit 1, veri kalitesi 3) · T13D: +2 fatura kuralı · Mesaj 29: +1 nakliye çelişkisi · T42 L1: +1 teklifsiz ek sipariş
    assert {b["hesap"] for b in j["items"]} <= {"bulgu", "temiz", "veri_yok", "kilitli", "kapsam_disi"}
    for b in j["items"]:
        assert b["kimlik"] and len(b["kimlik"]) == 32
        assert b["baglanti"] == f"?bulgu={b['kural']}"
        if b["hesap"] in ("veri_yok", "kilitli", "kapsam_disi"):
            assert b["sayi"] is None and b["tutar_try"] is None and b["neden"]     # 0 DEĞİL, nedenli
    assert "ERP" in j["basis"]["erp"]


def test_son_alim_pahali_toplu_ve_kur_yok(ortam):
    b = _kural(ortam.get(URL), "son-alim-pahali")
    # O2: A'nın önceki alımı O3 (Y, 90) → (120 − 90) × 10 = 300 TL; O6 (USD kur yok → tutara girmez) pahalı;
    # O3 O1'e göre ucuz; O1/O4/O5 ilk alım
    assert b["hesap"] == "bulgu" and b["sayi"] == 2
    assert b["tutar_try"] == 300.0
    assert b["kur_yok"] == 1
    assert b["kanit"]["toplam"] == 2
    assert b["kanit"]["satirlar"][0]["cekmece"] == {"kind": "kalem", "id": 2}
    assert b["kanit"]["satirlar"][0]["tutar_try"] == 300.0
    assert b["kanit"]["satirlar"][1]["tutar_try"] is None           # kur yok satırı sonda, 0 değil


def test_son_alim_pahali_icgoru_kalem_cevabiyla_birebir(ortam):
    """son-alim-pahali içgörü kalem fonksiyonunu çağırır: kalem çekmecesinin TRY etkilerinin toplamı = bulgu tutarı."""
    j = ortam.get(URL).json()
    toplam, n = 0.0, 0
    for kid in range(1, 9):
        r = ortam.get(f"/api/icgoru/kalem/{kid}")
        assert r.status_code == 200
        s = next(x for x in r.json()["items"] if x["key"] == "onceki_alim")
        if s["status"] == "hesaplandi" and s["tone"] == "kotu":
            n += 1
            toplam += s["impact_try"] or 0
    b = next(x for x in j["items"] if x["kural"] == "son-alim-pahali")
    assert b["sayi"] == n and (b["tutar_try"] or 0) == pytest.approx(toplam)


@pytest.mark.parametrize("q", [{}, {"year": 2025}, {"company_id": A}, {"f": "evrak_tipi:PO001"}])
def test_hep_en_ucuz_ve_kardes_fiyat_ekraniyla_ayni_db_de_esit(ortam, q):
    """KAPI takip kararı 1: iki bulgu bağlandıkları Fiyat ekranının hesabını tek kaynak olarak kullanır."""
    by = {b["kural"]: b for b in ortam.get(URL, params=q).json()["items"]}
    f = ortam.get("/api/analiz/fiyat", params=q).json()
    k, u = f["konsolidasyon"], by["hep-en-ucuz"]
    if k["neden"] is None:
        assert u["hesap"] == "bulgu" and u["sayi"] == k["kalem"] and u["tutar_try"] == k["toplam_try"]
        assert u["kanit"]["toplam"] == k["urun"]
    else:
        assert u["hesap"] in ("veri_yok", "temiz") and (u["sayi"] in (None, 0))
    kd, g = f["kardes"], by["kardes-firma"]
    if kd["etki_ucuza_try"]:
        assert g["hesap"] == "bulgu" and g["sayi"] == kd["anahtar"] and g["tutar_try"] == kd["etki_ucuza_try"]
        assert g["aralik"] == {"alt": kd["etki_ortalamaya_try"], "ust": kd["etki_ucuza_try"]}
    else:
        assert g["hesap"] != "bulgu"


def test_hep_en_ucuz_ve_kardes_bulgusu_var(ortam):
    by = {b["kural"]: b for b in ortam.get(URL).json()["items"]}
    # P1: A'da X ortalaması 110 (100×10, 120×10), Y 90 → X kalemleri (110−90)… fırsat; C 80 ile kardeş farkı
    assert by["hep-en-ucuz"]["hesap"] == "bulgu" and by["hep-en-ucuz"]["tutar_try"] > 0
    assert by["kardes-firma"]["hesap"] == "bulgu" and by["kardes-firma"]["aralik"]["alt"] <= by["kardes-firma"]["aralik"]["ust"]


def test_uyum_ve_risk_kurallari_tek_kaynaklariyla_ayni(ortam):
    j = ortam.get(URL).json()
    u = ortam.get("/api/analytics/uyum").json()
    r = ortam.get("/api/analytics/risk", params={"limit": 500}).json()
    by = {b["kural"]: b for b in j["items"]}
    assert by["onaysiz-buyuk"]["sayi"] == u["onaysiz"]["siparis"] == 2              # O7 + (yönetici görür) O9
    assert by["onaysiz-buyuk"]["tutar_try"] == u["onaysiz"]["toplam_try"] == 1377777.77
    assert by["tek-kaynak"]["sayi"] == r["totals"]["single_source_products"]["count"]
    assert by["acik-90"]["sayi"] == r["totals"]["old_pending_orders"]["count"] == 1
    assert by["acik-90"]["tutar_try"] == 1000.0
    assert by["acik-90"]["baslik"].startswith("90 günden uzun")
    # teklif dökümü yok → teklifsiz kilitli (0 / %100 değil), en ucuz teklif veri yok
    assert by["teklifsiz"]["hesap"] == "kilitli" and by["teklifsiz"]["tutar_try"] is None
    assert by["en-ucuz-teklif"]["hesap"] == "veri_yok" and "teklif" in by["en-ucuz-teklif"]["neden"]
    # bölünmüş: onay sınırı ayarlanmamış → kilitli
    assert by["bolunmus"]["hesap"] == "kilitli" and by["bolunmus"]["sayi"] is None


def test_faturasiz_30_risky_suppliers_esigiyle(ortam, db_path):
    b = _kural(ortam.get(URL), "faturasiz-30")
    assert b["hesap"] == "bulgu" and b["sayi"] == 1 and b["tutar_try"] == 600000.0
    assert b["baslik"] == "30+ gün geç fatura" and "faturası gelmemiş" not in b["olcu"]   # /risk kümesiyle aynı ad değil
    rs = ortam.get("/api/analytics/risky-suppliers").json()
    assert rs["basis"]["late_invoice"]["item_count"] == b["sayi"]
    # eşik 100 gün → gerçek sıfır (hesaplandı, bulgu yok): tutar 0, veri yok DEĞİL
    c = sqlite3.connect(db_path)
    c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('analiz_gec_fatura_esik_gun', '100')")
    c.commit()
    c.close()
    b = _kural(ortam.get(URL), "faturasiz-30")
    assert b["hesap"] == "temiz" and b["sayi"] == 0 and b["tutar_try"] == 0.0 and b["neden"] is None


def test_en_ucuz_teklif_kur_cevrimli(ortam, db_path):
    _teklif_ekle(db_path)
    j = ortam.get(URL).json()
    e = next(b for b in j["items"] if b["kural"] == "en-ucuz-teklif")
    assert e["hesap"] == "bulgu" and e["sayi"] == 1 and e["tutar_try"] == 250.0
    t = next(b for b in j["items"] if b["kural"] == "teklifsiz")
    assert t["hesap"] in ("bulgu", "temiz") and t["tutar_try"] is not None


def test_gercek_sifir_ile_veri_yok_ayrimi(ortam):
    # Firma C: tek P1 alımı → önceki alım yok = VERİ YOK (0 değil)
    b = _kural(ortam.get(URL, params={"company_id": C}), "son-alim-pahali")
    assert b["hesap"] == "veri_yok" and b["sayi"] is None and b["tutar_try"] is None and b["neden"]
    # Sipariş olmayan yıl: hiçbir kural sayı/tutar söylemez
    j = ortam.get(URL, params={"year": 2030}).json()
    assert all(x["hesap"] != "bulgu" and x["hesap"] != "temiz" for x in j["items"])
    assert all(x["sayi"] is None and x["tutar_try"] is None for x in j["items"])
    assert j["sayac"]["acik"] == 0


def test_donem_ve_firma_ve_alan_suzgeci(ortam):
    # 2024: yalnız O8 → açık kalem bulgusu var; fiyat kuralları veri yok
    j = ortam.get(URL, params={"year": 2024}).json()
    by = {b["kural"]: b for b in j["items"]}
    assert by["son-alim-pahali"]["hesap"] == "veri_yok"
    # alan süzgeci: evrak tipi başka → sipariş yok
    j = ortam.get(URL, params={"f": "evrak_tipi:YOK-TIP"}).json()
    assert all(x["sayi"] is None for x in j["items"])
    # kapsam kimliği süzgece bağlı: aynı kural farklı kapsamda farklı kimlik
    k1 = _kural(ortam.get(URL), "son-alim-pahali")["kimlik"]
    k2 = _kural(ortam.get(URL, params={"year": 2025}), "son-alim-pahali")["kimlik"]
    k3 = _kural(ortam.get(URL, params={"f": "evrak_tipi:PO001"}), "son-alim-pahali")["kimlik"]
    assert len({k1, k2, k3}) == 3
    assert _kural(ortam.get(URL), "son-alim-pahali")["kimlik"] == k1         # kararlı


def test_x3_sirasi(ortam, db_path):
    _teklif_ekle(db_path)
    items = ortam.get(URL).json()["items"]
    bulgu = [b for b in items if b["hesap"] == "bulgu"]
    tutarli = [b for b in bulgu if b["tutar_try"] is not None and b["grup"] != "endeks"]
    assert [b["tutar_try"] for b in tutarli] == sorted([b["tutar_try"] for b in tutarli], reverse=True)
    assert bulgu[:len(tutarli)] == tutarli                                   # TRY'liler önce
    idx = [i for i, b in enumerate(items) if b["grup"] == "endeks" and b["hesap"] == "bulgu"]
    assert all(i == len(bulgu) - 1 for i in idx)                             # endeks bulguların en sonunda
    hesapsiz = [i for i, b in enumerate(items) if b["hesap"] != "bulgu"]
    assert all(i >= len(bulgu) for i in hesapsiz)


# ── Yetki ────────────────────────────────────────────────────────────────────────────────────────

def test_izleyici_salt_okur_403_ve_b_verisi_yok(ortam):
    izl, _ = _izleyici(ortam, "izle_a", [A])
    r = izl.get(URL)
    assert r.status_code == 200
    assert "GIZLI" not in r.text and "777777" not in r.text
    assert r.json()["basis"]["yazabilir"] is False
    for eylem, ek in [("isaretle", {}), ("ata", {"atanan_id": 1}), ("kapat", {"neden": "beklenen"}),
                      ("yeniden_ac", {}), ("isareti_kaldir", {})]:
        assert _eylem(izl, "son-alim-pahali", eylem, **ek).status_code == 403
    assert izl.get(URL, params={"company_id": B}).status_code == 403
    assert izl.get("/api/bulgular/gecmis", params={"company_id": B}).status_code == 403


def _evrak_tipi(db_path, order_id, tip):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET order_type=? WHERE id=?", (tip, order_id))
    c.commit()
    c.close()


def _kuralli_izleyici(ortam, ad, firmalar=None, tum=False):
    izl, uid = _izleyici(ortam, ad, firmalar, tum=tum)
    _kural_ver(ortam, uid, [{"field": "evrak_tipi", "values": ["PO001"]}])
    return izl, uid


def test_sutun_kurali_teklif_dayanakli_kapsam_disi(kapali_tablolar, ortam, db_path):
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    _teklif_ekle(db_path)
    _evrak_tipi(db_path, 7, "PO002")          # denetim B3: kural GERÇEKTEN kayıt gizlesin (PO001/PO002 karışık)
    izl, uid = _kuralli_izleyici(ortam, "izle_kural", tum=True)
    j = izl.get(URL).json()
    # ön koşul: kural O7'yi (PO002) gizliyor — onaysız büyük: yönetici O7 + O9, kurallı izleyici yalnız O9
    assert _kural(ortam.get(URL), "onaysiz-buyuk")["sayi"] == 2
    assert next(x for x in j["items"] if x["kural"] == "onaysiz-buyuk")["sayi"] == 1
    assert j["basis"]["kisitli"] is True
    for kural in ("teklifsiz", "en-ucuz-teklif"):
        b = next(x for x in j["items"] if x["kural"] == kural)
        assert b["hesap"] == "kapsam_disi" and b["sayi"] is None and b["tutar_try"] is None
        assert "kapsam" in b["neden"]
    # yönetici aynı kuralları görür (kapsam dışı değil)
    a = ortam.get(URL).json()
    assert next(x for x in a["items"] if x["kural"] == "en-ucuz-teklif")["hesap"] == "bulgu"


# ── Durum geçişleri ve geçmiş ───────────────────────────────────────────────────────────────────

def test_durum_gecisleri_acik_isaretli_kapatildi_yeniden(ortam):
    k = "son-alim-pahali"
    assert _kural(ortam.get(URL), k)["durum"] == "acik"
    assert _eylem(ortam, k, "isaretle").status_code == 200
    j = ortam.get(URL).json()
    assert next(b for b in j["items"] if b["kural"] == k)["durum"] == "isaretli"
    assert j["sayac"]["isaretli"] == 1
    acik_once = j["sayac"]["acik"]
    assert _eylem(ortam, k, "isaretle").status_code == 409                   # zaten işaretli
    assert _eylem(ortam, k, "kapat").status_code == 400                      # neden zorunlu
    assert _eylem(ortam, k, "kapat", neden="uydurma").status_code == 422     # 3 nedenden biri
    assert _eylem(ortam, k, "kapat", neden="veri_hatasi").status_code == 200
    j = ortam.get(URL).json()
    b = next(x for x in j["items"] if x["kural"] == k)
    assert b["durum"] == "kapatildi" and b["kapanis_nedeni"] == "veri_hatasi"
    assert j["sayac"]["acik"] == acik_once - 1 and j["sayac"]["kapatilan"] == 1   # Açık sekmesinden çıktı
    assert _eylem(ortam, k, "isaretle").status_code == 409
    assert _eylem(ortam, k, "yeniden_ac").status_code == 200
    assert _kural(ortam.get(URL), k)["durum"] == "yeniden_acildi"
    g = ortam.get("/api/bulgular/gecmis", params={"kural": k}).json()["rows"]
    assert [x["eylem"] for x in g] == ["yeniden_ac", "kapat", "isaretle"]
    assert g[1]["neden"] == "veri_hatasi" and g[1]["neden_metni"] == "veri hatası"
    assert all("imza" not in x for x in g)
    assert g[0]["kullanici"] == "admin"


def test_kapatilan_bulgu_yeni_veride_yeniden_acilir(ortam, db_path):
    k = "son-alim-pahali"
    assert _eylem(ortam, k, "kapat", neden="beklenen").status_code == 200
    assert _kural(ortam.get(URL), k)["durum"] == "kapatildi"               # veri aynı: kapalı kalır
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate,"
              " source, order_type) VALUES(10,'O10',1,1,'2025-03-20','TRY',1.0,'SA','PO001')")
    c.execute("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax) "
              "VALUES(10,10,1,10,150,1500)")
    c.commit()
    c.close()
    b = _kural(ortam.get(URL), k)
    assert b["durum"] == "yeniden_acildi"
    g = ortam.get("/api/bulgular/gecmis", params={"kural": k}).json()["rows"]
    assert g[0]["eylem"] == "yeni_veri" and g[0]["sistem"] is True and g[0]["kullanici"] is None


def test_t63c_durum_yazimi_kural_hesabini_yeniden_yaptirmaz(ortam, db_path, monkeypatch):
    """Tur 63-C: bulgu durumu (işaretle/kapat/yeniden aç) hesabın girdisi değil — yazımı içgörü önbelleğini düşürmez,
    durum yine ANINDA yanıtta (her istekte ayrıca okunur). İş verisi yazımı ise önbelleği düşürmeye devam eder."""
    from app.services import bulgular as BS
    k = "son-alim-pahali"
    assert _kural(ortam.get(URL), k)["durum"] == "acik"                     # ılık: hesap önbellekte
    sayac = {"n": 0}
    asil = BS._hesapla

    def sayan(*a, **kw):
        sayac["n"] += 1
        return asil(*a, **kw)
    monkeypatch.setattr(BS, "_hesapla", sayan)
    assert _eylem(ortam, k, "isaretle").status_code == 200
    assert _kural(ortam.get(URL), k)["durum"] == "isaretli"                 # durum hemen görünür
    assert _eylem(ortam, k, "kapat", neden="beklenen").status_code == 200
    assert _kural(ortam.get(URL), k)["durum"] == "kapatildi"
    assert _eylem(ortam, k, "yeniden_ac").status_code == 200
    assert _kural(ortam.get(URL), k)["durum"] == "yeniden_acildi"
    assert sayac["n"] == 0, "durum yazımı kural hesabını baştan yaptırdı (önbellek düştü)"
    c = sqlite3.connect(db_path)                                              # iş verisi yazımı: önbellek düşer
    c.execute("UPDATE order_items SET unit_price = unit_price + 1 WHERE id = (SELECT MIN(id) FROM order_items)")
    c.commit()
    c.close()
    ortam.get(URL)
    assert sayac["n"] == 1


def _sayan_hesap(monkeypatch, bekle=0.0):
    import time
    from app.services import bulgular as BS
    sayac = {"n": 0}
    asil = BS._hesapla

    def sayan(*a, **kw):
        sayac["n"] += 1
        time.sleep(bekle)
        return asil(*a, **kw)
    monkeypatch.setattr(BS, "_hesapla", sayan)
    return sayac


def test_t63c_veri_degisince_isitilir_veri_disi_yazimda_isitilmaz(ortam, monkeypatch):
    """Tur 63-C: iş verisi yazan istek (ayar eşiği) sonrası analiz ısıtması başlar; veri dışı yazım (görünüm kaydı,
    bulgu durumu, kayıtlı liste) başlatmaz — sürümü taşıdığı için önbellek de düşmez."""
    import app.routers.import_ as imp
    basla = []
    monkeypatch.setattr(imp, "analiz_isit_baslat", lambda *a, **k: basla.append(1))
    ortam.get(URL)
    sayac = _sayan_hesap(monkeypatch)
    r = ortam.post("/api/views", json={"name": "Benim", "screen": "bulgular", "shared": False, "state": {}})
    assert r.status_code == 200, r.text
    assert ortam.put(f"/api/views/{r.json()['id']}", json={"name": "Benim 2"}).status_code == 200
    assert _eylem(ortam, "son-alim-pahali", "isaretle").status_code == 200
    ortam.get(URL)
    assert basla == [] and sayac["n"] == 0                      # veri dışı: ısıtma yok, hesap önbellekten
    assert ortam.put("/api/settings/analiz_tek_kaynak_esik_tl", json={"value": 1000}).status_code == 200
    assert basla == [1]                                         # iş verisi (ayar) değişti → arka planda ısıt
    ortam.get(URL)
    assert sayac["n"] == 1                                      # ve önbellek gerçekten düştü (bayat sayı yok)


def test_t63c_durum_sayaclari_onbellek_dusmeden_tazelenir(ortam):
    """Bayat sayı yok: bulgu durumuna dayanan her sayaç (Bulgular sayaçları, hazır rapor 'bulgular' Açık/İşaretli/
    Kapatılan) durum yazımından HEMEN sonra yeni değeri verir — durum hiçbir önbellekte tutulmuyor, her istekte okunur."""
    def rapor():
        return {x["anahtar"]: x["deger"] for x in ortam.get("/api/raporlar/hazir/bulgular").json()["sayilar"]}
    once, j0 = rapor(), ortam.get(URL).json()["sayac"]
    assert _eylem(ortam, "son-alim-pahali", "isaretle").status_code == 200
    j1 = ortam.get(URL).json()["sayac"]
    assert j1["isaretli"] == j0["isaretli"] + 1 and rapor()["isaretli"] == once["isaretli"] + 1
    assert _eylem(ortam, "son-alim-pahali", "kapat", neden="beklenen").status_code == 200
    j2, son = ortam.get(URL).json()["sayac"], rapor()
    assert j2["acik"] == j0["acik"] - 1 and j2["kapatilan"] == j0["kapatilan"] + 1
    assert son["acik"] == once["acik"] - 1 and son["kapatilan"] == once["kapatilan"] + 1


def test_t63c_isinma_sonrasi_ilk_istek_hesaplamaz(ortam, monkeypatch):
    """Isıtma (sunucu açılışı / veri değişikliği sonrası arka plan) bittikten sonra ilk Bulgular isteği hesap yapmaz."""
    import app.routers.import_ as imp
    from app.services.analytics import icgoru as I
    monkeypatch.setattr(imp, "ANALIZ_ISITMA", True)
    asil = imp._analiz_isitma_adimlari
    monkeypatch.setattr(imp, "_analiz_isitma_adimlari",                   # testte yalnız Bulgular adımı (hız)
                        lambda: tuple(a for a in asil() if getattr(a, "__name__", "") == "bulgular"))
    ortam.get(URL)                  # fikstürün anahtar tamamlama COMMIT'i önce (bkz. eşzamanlı testi)
    I.onbellek_temizle()
    t = imp.analiz_isit_baslat(0.0)
    t.join(60)
    assert not t.is_alive()
    sayac = _sayan_hesap(monkeypatch)
    assert _kural(ortam.get(URL), "son-alim-pahali")["hesap"] == "bulgu"
    assert sayac["n"] == 0


def test_t63c_eszamanli_iki_istek_tek_hesap(ortam, monkeypatch):
    """Önbellek boşken aynı anda gelen iki istek (ör. ısıtma + kullanıcı) kural hesabını BİR kez yapar; ikincisi bekler."""
    import threading
    from app.database import get_db
    from app.services import bulgular as BS
    from app.services.analytics import icgoru as I
    # Önce bir istek: test fikstürü (conftest _AnahtarTamamlayanSqlite3) ilk bağlantıda tohum satırlarının gizli
    # anahtarlarını tamamlayıp COMMIT eder → veri sürümü değişir. İki iş parçacığının bağlantısı bunu yarışarak
    # yaparsa iki ayrı sürüm (= iki anahtar) görülür; üretimde anahtarlar içe aktarmada tamdır.
    ortam.get(URL)
    I.onbellek_temizle()
    sayac = _sayan_hesap(monkeypatch, bekle=0.3)
    sonuc = []

    def iste():
        conn = get_db()
        try:
            sonuc.append(len(BS.hesapla(conn, None, None)))
        finally:
            conn.close()
    ipler = [threading.Thread(target=iste) for _ in range(2)]
    for t in ipler:
        t.start()
    for t in ipler:
        t.join(60)
    assert sayac["n"] == 1 and len(sonuc) == 2 and sonuc[0] == sonuc[1] > 0


def test_t63c_bellek_boyu_kestirimi_tam_sayima_yakin():
    """bellek_boyu uzun listede örnekten kestirir (hız); sapma küçük, kısa yapı TAM sayılır."""
    import sys
    from app.services.analytics import icgoru as I

    def tam(v, g=None):
        g = set() if g is None else g
        if id(v) in g:
            return 0
        g.add(id(v))
        n = sys.getsizeof(v)
        if isinstance(v, dict):
            n += sum(tam(k, g) + tam(x, g) for k, x in v.items())
        elif isinstance(v, (list, tuple, set, frozenset)):
            n += sum(tam(x, g) for x in v)
        return n
    uzun = {"k": [{"ad": f"Ürün {i} " + "x" * (i % 37), "alt": None, "deger": f"%{i % 90},5", "tutar_try": i * 1.5,
                   "cekmece": {"kind": "siparis", "id": i}} for i in range(20_000)]}
    assert abs(I.bellek_boyu(uzun) - tam(uzun)) / tam(uzun) < 0.03
    kisa = {"a": [1, "iki", (3.0, None)], "b": "c" * 500}
    assert I.bellek_boyu(kisa) == tam(kisa)


DURUM_ALANLARI = ("durum", "atanan", "kapanis_nedeni", "durum_zamani")


def _veri_degistir_gizli(db_path, oid):
    """Kısıtlı izleyicilerin GÖREMEDİĞİ kayıt: firma B (firma kısıtlı izleyici görmez) + evrak tipi PO002 (sütun kurallı
    izleyici görmez). Onay kaydı boş, eşik üstü → yöneticinin onaysız-büyük bulgusunu değiştirir."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate,"
              " approval_info, source, order_type) VALUES(?,?,2,3,'2025-03-10','TRY',1.0,'','SA','PO002')",
              (oid, f"GIZLI-B-O{oid}"))
    c.execute("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax) "
              "VALUES(?,?,3,1,654321,654321)", (oid, oid))
    c.commit()
    c.close()


def _durum_tablosu(db_path):
    c = sqlite3.connect(db_path)
    try:
        return (c.execute("SELECT kimlik, durum, atanan_id, neden, zaman FROM finding_state ORDER BY kimlik").fetchall(),
                c.execute("SELECT COUNT(*) FROM finding_history").fetchone()[0])
    finally:
        c.close()


def test_kisitli_gorunumde_durum_yok_ve_yanit_degismez(ortam, db_path):
    """KAPI kararı (denetim D3a B2; takip kararı 3 GERİ ALINDI): kısıtlı görünümde (firma kısıtlı izleyici / sütun kurallı
    kullanıcı) durum, kapanış nedeni, atanan ve geçmiş yanıta girmez; yeniden açma sınanmaz. Yanıt, görmediği veride ve
    bulgu durumunda olan değişiklikten BİREBİR bağımsızdır (çıkarım kanalı yok)."""
    _evrak_tipi(db_path, 7, "PO002")                                         # sütun kuralı O7'yi gizler
    izl_a, uid_a = _izleyici(ortam, "izle_a", [A])                           # firma kısıtlı
    izl_k, _ = _kuralli_izleyici(ortam, "izle_kural", tum=True)             # tüm firma + sütun kuralı
    izl_ak, _ = _kuralli_izleyici(ortam, "izle_kural_a", [A])               # ikisi birden
    kisitlilar = {"a": izl_a, "k": izl_k, "ak": izl_ak}

    def al():
        out = {}
        for ad, c in kisitlilar.items():
            r = c.get(URL)
            assert r.status_code == 200, r.text
            g = c.get("/api/bulgular/gecmis", params={"kural": "onaysiz-buyuk"})
            assert g.status_code == 200, g.text
            out[ad] = (r.json(), g.json())
        return out

    once = al()
    for ad, (j, g) in once.items():
        assert j["basis"]["kisitli"] is True and j["basis"]["durum_notu"] == "Bulgu durumu yönetici görünümünde izlenir"
        assert set(j["sayac"]) == {"bulgu"}                                   # durum sayaçları (sekmeler) yok
        assert j["sayac"]["bulgu"] == sum(1 for b in j["items"] if b["hesap"] == "bulgu")
        for b in j["items"]:
            assert not set(DURUM_ALANLARI) & set(b), (ad, b["kural"])
        assert g["rows"] == [] and g["kisitli"] is True
    assert _kural(ortam.get(URL), "onaysiz-buyuk")["sayi"] == 2                # yönetici O7 + O9

    # 1) Yönetici durum değiştirir: kapat, ata, işaretle. Kısıtlı izleyiciye YENİ atama artık 400 (Tur 5 küçükler);
    #    göç öncesinden kalmış kısıtlıya atanmış kayıt (göç yok) doğrudan DB'de kurulur — o da sızmamalı
    assert _eylem(ortam, "onaysiz-buyuk", "kapat", neden="beklenen").status_code == 200
    assert _eylem(ortam, "faturasiz-30", "ata", atanan_id=uid_a).status_code == 400
    admin_id = next(u["id"] for u in ortam.get("/api/auth/users").json() if u["role"] == "admin")
    assert _eylem(ortam, "faturasiz-30", "ata", atanan_id=admin_id).status_code == 200
    c = sqlite3.connect(db_path)
    assert c.execute("UPDATE finding_state SET atanan_id=? WHERE kural='faturasiz-30'", (uid_a,)).rowcount == 1
    c.commit()
    c.close()
    assert _eylem(ortam, "son-alim-pahali", "isaretle").status_code == 200
    assert al() == once

    # 2) Görmedikleri veride değişiklik: kısıtlı GET'ler durum tablosuna DOKUNMAZ (yeniden açma tetiklenmez)
    tablo = _durum_tablosu(db_path)
    _veri_degistir_gizli(db_path, 11)
    assert al() == once
    assert _durum_tablosu(db_path) == tablo

    # 3) Yeniden açma yalnız kısıtsız istekte; sonrasında da kısıtlı yanıt aynı
    b = _kural(ortam.get(URL), "onaysiz-buyuk")
    assert b["durum"] == "yeniden_acildi" and b["sayi"] == 3
    assert al() == once
    r = izl_a.get(URL)
    assert "GIZLI" not in r.text and "654321" not in r.text and "777777" not in r.text


def test_tum_firma_kuralsiz_izleyici_kisitsiz_gorunur(ortam, db_path):
    """Tüm firma yetkili, sütun kuralı olmayan izleyici kısıtsız görünümdedir: durumu görür, isteği yeniden açabilir."""
    izl, _ = _izleyici(ortam, "izle_tum", tum=True)
    k = "onaysiz-buyuk"
    assert _eylem(ortam, k, "kapat", neden="beklenen").status_code == 200
    j = izl.get(URL).json()
    assert j["basis"]["kisitli"] is False and j["basis"]["durum_notu"] is None
    assert _kural(izl.get(URL), k)["durum"] == "kapatildi"
    _veri_degistir_gizli(db_path, 12)
    assert _kural(izl.get(URL), k)["durum"] == "yeniden_acildi"
    g = izl.get("/api/bulgular/gecmis", params={"kural": k}).json()
    assert g["kisitli"] is False and g["rows"][0]["eylem"] == "yeni_veri"


def test_acik_bulgu_yeniden_acilamaz_409(ortam):
    """Denetim D3a B4: geçiş tablosunun 'açık → yeniden aç' ve 'açık → işareti kaldır' kolları 409."""
    k = "son-alim-pahali"
    assert _kural(ortam.get(URL), k)["durum"] == "acik"
    assert _eylem(ortam, k, "yeniden_ac").status_code == 409
    assert _eylem(ortam, k, "isareti_kaldir").status_code == 409
    assert _eylem(ortam, k, "isaretle").status_code == 200
    assert _eylem(ortam, k, "yeniden_ac").status_code == 409                 # işaretli de kapalı değil
    assert _kural(ortam.get(URL), k)["durum"] == "isaretli"
    assert [x["eylem"] for x in ortam.get("/api/bulgular/gecmis", params={"kural": k}).json()["rows"]] == ["isaretle"]


def test_risk_kurallari_500_ustu_tam_kumeden(ortam, db_path):
    """Denetim D3a B1/B5: /risk satır listesi 500'de kesilir; bulgu sayısı ve kanıt toplamı TAM kümeden (totals),
    tutarla aynı kümeden. Eşik düşürülünce 500'ü aşan açık sipariş ve tek kaynak ürün kümesi."""
    n = 510                                   # 510 ürün × 2 sipariş = 1.020 açık sipariş; ≥ 510 tek kaynak ürün
    c = sqlite3.connect(db_path)
    c.executemany("INSERT INTO products(id, code, name) VALUES(?,?,?)",
                  [(100 + i, f"TK{i:04d}", f"Uydurma urun {i}") for i in range(n)])
    po, oi = [], []
    for i in range(n):
        for j in range(2):
            oid = 1000 + 2 * i + j
            po.append((oid, f"T{oid}", A, X, f"2025-03-0{1 + j}", f"2025-03-0{1 + j}", "TRY", 1.0,
                       "1 - ALI / 01.03.2025 12:00:00", "ali"))
            oi.append((oid, oid, 100 + i, 1, 10.0 + i, 10.0 + i, "Hiç", "Hiç", None))
    c.executemany("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, "
                  "currency, exchange_rate, approval_info, requestor, source, order_type) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?,'SA','PO001')", po)
    c.executemany("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, "
                  "delivery_status, invoice_status, stock_entry_date) VALUES(?,?,?,?,?,?,?,?,?)", oi)
    for key, v in [("analiz_gecikme_esik_gun", "5"), ("analiz_tek_kaynak_esik_tl", "1")]:
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)", (key, v))
    c.commit()
    c.close()
    j = ortam.get(URL).json()
    r = ortam.get("/api/analytics/risk", params={"limit": 500}).json()
    by = {b["kural"]: b for b in j["items"]}
    a, t = by["acik-90"], by["tek-kaynak"]
    ot, st = r["totals"]["old_pending_orders"], r["totals"]["single_source_products"]
    assert ot["count"] > 500 and len(r["old_pending_orders"]) == 500          # ön koşul: liste gerçekten kesik
    assert st["count"] > 500 and len(r["single_source_products"]) == 500
    assert a["baslik"].startswith("5 günden uzun")
    assert a["sayi"] == ot["count"] and a["tutar_try"] == round(ot["amount"], 2)
    # KAPI (Tur 5 küçükler): açık sipariş kanıtı TAM kümeden seçilir (liste = toplam, kesik not yok) — /risk yaşa göre
    # sıraladığı için 500'lük liste "en eski 500"dür, en büyük TRY'ler onun dışında kalabilir (Tur 5 g1'den beri /risk
    # TRY'ye göre sıralı; kanıt kuralı yine TAM kümeden)
    assert a["kanit"]["toplam"] == ot["count"] and a["kanit"]["liste"] == ot["count"] and a["kanit"]["kesik"] is None
    assert t["sayi"] == st["count"] and t["tutar_try"] == round(st["amount"], 2)
    assert t["kanit"]["toplam"] == st["count"] and t["kanit"]["liste"] == 500 and "500" in t["kanit"]["kesik"]
    assert len(a["kanit"]["satirlar"]) == 20
    assert by["faturasiz-30"]["kanit"]["kesik"] is None                     # kesilmeyen küme: not yok


def test_acik_siparis_kaniti_tam_kumenin_en_buyuk_20_tryi(ortam, db_path):
    """KAPI (Tur 5 küçükler): 500+ açık siparişte kanıtın ilk 20 satırı = TAM kümenin TRY'ye göre ilk 20'si. Kurgu:
    tutar sipariş kimliğiyle ARTAR, yaş sıralamasında kimlik küçük olan önde — en eski 500 en UCUZ 500'dür; eski
    davranış (kesik listeden seçim) burada kırmızı verir."""
    n = 520
    c = sqlite3.connect(db_path)
    c.executemany("INSERT INTO products(id, code, name) VALUES(?,?,?)",
                  [(100 + i, f"AS{i:04d}", f"Uydurma urun {i}") for i in range(n)])
    po = [(3000 + i, f"U{3000 + i}", A, X, "2025-03-01", "2025-03-01", "TRY", 1.0, "1 - ALI / 01.03.2025 12:00:00",
           "ali") for i in range(n)]
    oi = [(3000 + i, 3000 + i, 100 + i, 1, 10.0 + i, 10.0 + i, "Hiç", "Hiç", None) for i in range(n)]
    c.executemany("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, "
                  "currency, exchange_rate, approval_info, requestor, source, order_type) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?,'SA','PO001')", po)
    c.executemany("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, "
                  "delivery_status, invoice_status, stock_entry_date) VALUES(?,?,?,?,?,?,?,?,?)", oi)
    c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('analiz_gecikme_esik_gun', '5')")
    c.commit()
    c.close()
    tam = []
    for off in range(0, 2000, 500):                          # /risk sayfaları ile TAM küme (uç limit ≤ 500)
        tam += ortam.get("/api/analytics/risk", params={"limit": 500, "offset": off}).json()["old_pending_orders"]
    toplam = ortam.get("/api/analytics/risk", params={"limit": 1}).json()["totals"]["old_pending_orders"]["count"]
    assert len(tam) == toplam > 500                          # ön koşul: küme 500'ü aşıyor, sayfalar tam
    beklenen = sorted((x for x in tam if x["total_spend"] is not None), key=lambda x: -x["total_spend"])[:20]
    # Tur 5 g1: /risk artık TRY'ye göre sıralı (X3); kurgunun ön koşulu yaş sırasıyla AÇIKÇA kurulur
    ilk500 = {x["order_no"] for x in sorted(tam, key=lambda x: (-x["age_days"], x["order_id"]))[:500]}
    assert not {x["order_no"] for x in beklenen} <= ilk500    # kurgu: en büyük TRY'lerin bir kısmı en eski 500'ün dışında
    a = _kural(ortam.get(URL), "acik-90")
    assert [s["ad"] for s in a["kanit"]["satirlar"]] == [x["order_no"] for x in beklenen]
    assert [s["tutar_try"] for s in a["kanit"]["satirlar"]] == [round(x["total_spend"], 2) for x in beklenen]


def test_ata_ve_kullanici_silinince_atama_bosalir_gecmis_kalir(ortam):
    k = "faturasiz-30"
    izl, uid = _izleyici(ortam, "murat", tum=True)       # kısıtsız izleyici atamayı görür; kısıtlı görmez (B2)
    assert _eylem(ortam, k, "ata", atanan_id=999).status_code == 400
    assert _eylem(ortam, k, "ata", atanan_id=uid).status_code == 200
    b = _kural(ortam.get(URL), k)
    assert b["atanan"] == {"id": uid, "ad": "murat"} and b["durum"] == "acik"
    j = izl.get(URL).json()
    assert j["sayac"]["bana_atanan"] == 1
    assert ortam.delete(f"/api/auth/users/{uid}").status_code == 200
    b = _kural(ortam.get(URL), k)
    assert b["atanan"] is None and b["durum"] == "acik"
    g = ortam.get("/api/bulgular/gecmis", params={"kural": k}).json()["rows"]
    assert g[0]["eylem"] == "ata" and g[0]["atanan_ad"] == "murat"


def test_kisitli_kullaniciya_atama_400_ata_listesi_yalniz_kisitsiz(ortam):
    """KAPI (Tur 5 küçükler): kısıtlı kullanıcı (firma kısıtlı YA DA sütun kuralı olan) bulgu durumunu göremez →
    yönetici ona bulgu atayamaz (400, durum değişmez); kısıtsız izleyici ve yönetici atanabilir."""
    k = "faturasiz-30"
    _, firma_kisitli = _izleyici(ortam, "firmali", firmalar=[A])
    _, sutunlu = _izleyici(ortam, "sutunlu", tum=True)
    _kural_ver(ortam, sutunlu, [{"field": "evrak_tipi", "values": ["PO001"]}])
    _, serbest = _izleyici(ortam, "serbest", tum=True)
    for uid in (firma_kisitli, sutunlu):
        r = _eylem(ortam, k, "ata", atanan_id=uid)
        assert r.status_code == 400 and "kısıtlı kullanıcı bulgu durumunu göremez" in r.json()["detail"].lower()
    assert _kural(ortam.get(URL), k)["atanan"] is None                       # engellenen atama iz bırakmaz
    assert ortam.get("/api/bulgular/gecmis", params={"kural": k}).json()["rows"] == []
    assert _eylem(ortam, k, "ata", atanan_id=serbest).status_code == 200
    admin_id = next(u["id"] for u in ortam.get("/api/auth/users").json() if u["role"] == "admin")
    assert _eylem(ortam, k, "ata", atanan_id=admin_id).status_code == 200
    assert _kural(ortam.get(URL), k)["atanan"]["id"] == admin_id


def test_tesis_kisitli_kullanici_kisitsiz_sayilmaz_bulgu_atanamaz(ortam, db_path):
    """Tüm firma + tek tesis: bulgu durumunu göremez (kisitsiz_gorunum), ona atanan iş görünmez kalırdı."""
    from app.routers import bulgular as RB
    from tests.test_tesis_yetki_detektor import _tesis_ver
    k = "faturasiz-30"
    c = sqlite3.connect(db_path)
    firma = c.execute("SELECT id FROM companies ORDER BY id LIMIT 1").fetchone()[0]
    c.execute("INSERT INTO tesisler(id, company_id, tesis_kodu, tesis_anahtari) VALUES(301, ?, '01', '01')", (firma,))
    c.commit()
    c.close()
    _, tesisli = _izleyici(ortam, "tesisli", tum=True)
    _tesis_ver(ortam, tesisli, [301], ())
    _, serbest = _izleyici(ortam, "serbest", tum=True)
    assert RB._kisitsiz_kullanici(tesisli) is False
    assert RB._kisitsiz_kullanici(serbest) is True
    r = _eylem(ortam, k, "ata", atanan_id=tesisli)
    assert r.status_code == 400 and "kısıtlı kullanıcı bulgu durumunu göremez" in r.json()["detail"].lower()
    assert _kural(ortam.get(URL), k)["atanan"] is None
    assert _eylem(ortam, k, "ata", atanan_id=serbest).status_code == 200


def test_bulgu_yokken_eylem_409_ve_bilinmeyen_kural_400(ortam):
    assert _eylem(ortam, "bolunmus", "isaretle").status_code == 409          # kilitli kural
    assert _eylem(ortam, "yok-boyle", "isaretle").status_code == 400
    assert ortam.get("/api/bulgular/gecmis", params={"kural": "yok-boyle"}).status_code == 400
    assert _eylem(ortam, "son-alim-pahali", "isaretle", neden="beklenen").status_code == 400


def test_durum_kapsama_bagli(ortam):
    k = "son-alim-pahali"
    assert _eylem(ortam, k, "isaretle", params={"year": 2025}).status_code == 200
    assert _kural(ortam.get(URL, params={"year": 2025}), k)["durum"] == "isaretli"
    assert _kural(ortam.get(URL), k)["durum"] == "acik"


# ── Şema: migrate idempotent, yedek / geri dönüş ────────────────────────────────────────────────

def test_migrate_idempotent(db_path):
    from app import database
    database.init_db()
    database.init_db()
    c = sqlite3.connect(db_path)
    cols = {r[1] for r in c.execute("PRAGMA table_info(finding_state)")}
    assert {"kimlik", "kural", "kapsam", "durum", "atanan_id", "neden", "zaman"} <= cols
    fk = c.execute("PRAGMA foreign_key_list(finding_state)").fetchall()
    assert [(r[2], r[3], r[6]) for r in fk] == [("users", "atanan_id", "SET NULL")]
    assert c.execute("PRAGMA foreign_key_list(finding_history)").fetchall() == []   # kullanıcı silinse de kalır
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO finding_state(kimlik, kural, kapsam, durum) VALUES('x','k','{}','uydurma')")
    c.close()


def test_yedek_geri_donus_durumu_korur_ve_onbellegi_tazeler(ortam, db_path):
    from app.services import backup
    once = _kural(ortam.get(URL), "son-alim-pahali")
    yedek = backup.create_backup("test")["name"]
    # yedekten sonra: bulgu kapatılır ve veri değişir (yeni pahalı alım)
    assert _eylem(ortam, "son-alim-pahali", "kapat", neden="incelendi_islem_yok").status_code == 200
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate,"
              " source, order_type) VALUES(10,'O10',1,1,'2025-03-20','TRY',1.0,'SA','PO001')")
    c.execute("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax) "
              "VALUES(10,10,1,10,150,1500)")
    c.commit()
    c.close()
    sonra = _kural(ortam.get(URL), "son-alim-pahali")
    assert sonra["sayi"] == once["sayi"] + 1 and sonra["durum"] == "yeniden_acildi"     # yeni veri → yeniden açıldı
    backup.restore_backup(yedek)
    b = _kural(ortam.get(URL), "son-alim-pahali")
    assert b["sayi"] == once["sayi"] and b["tutar_try"] == once["tutar_try"]     # önbellek eski veriyi göstermez
    assert b["durum"] == "yeniden_acildi"          # durum yedekteki (boş) hâline dönmez — PRESERVED
    assert [x["eylem"] for x in ortam.get("/api/bulgular/gecmis").json()["rows"]] == ["yeni_veri", "kapat"]
    assert "finding_state" in backup.PRESERVED_TABLES and "finding_history" in backup.PRESERVED_TABLES


# ══ Tur 5 G3: Bulgular Excel (tasarımdaki "Excel'e aktar") — EKRAN = EXCEL ═══════════════════════════════════════
XLSX = "/api/bulgular/excel"


def _excel(c, params=None):
    import io
    import openpyxl
    r = c.get(XLSX, params=params or {})
    assert r.status_code == 200, r.text
    assert "spreadsheetml" in r.headers["content-type"]
    return openpyxl.load_workbook(io.BytesIO(r.content))


def _sayfa(wb, ad):
    rows = list(wb[ad].iter_rows(values_only=True))
    return rows[0], [dict(zip(rows[0], r)) for r in rows[1:]]


def _dayanak(wb):
    return {str(r[0]): r[1] for r in wb["Dayanak"].iter_rows(values_only=True)}, \
        " ".join(str(v) for r in wb["Dayanak"].iter_rows(values_only=True) for v in r if v is not None)


def _ekran_excel_esit(c, params=None):
    """Ekranın yanıtı ile Excel satır satır aynı: kural, hesap, sayı, TRY, kur yok, hariç, neden, kanıt listeleri."""
    ekran = c.get(URL, params=params or {}).json()
    wb = _excel(c, params)
    _, satir = _sayfa(wb, "Bulgular")
    hesap = ekran["basis"]["hesap"]
    assert [s["Bulgu"] for s in satir] == [b["baslik"] for b in ekran["items"]]
    for s, b in zip(satir, ekran["items"]):
        assert s["Hesap"] == hesap[b["hesap"]] and s["Alan"] == b["alan"] and s["Ölçü"] == b["olcu"]
        assert s["Sayı"] == b["sayi"] and s["Birim"] == b["birim"] and s["Açıklama"] == b["alt"]
        assert (s["Tutar TRY"] is None) == (b["tutar_try"] is None)      # veri yok boş, 0 değil
        if b["tutar_try"] is not None:
            assert s["Tutar TRY"] == pytest.approx(b["tutar_try"])
        assert s["Kur yok"] == b["kur_yok"] and s["Neden"] == b["neden"] and s["Tanım"] == b["tanim"]
        assert s["Kanıt toplam"] == b["kanit"]["toplam"] and s["Gösterilen"] == len(b["kanit"]["satirlar"])
        for h in b["haric"]:
            assert f"{h['metin']}: {h['sayi']}" in s["Hariç tutulan"]
    _, kanit = _sayfa(wb, "Kanıt")
    beklenen = [(b["baslik"], r["ad"], r["alt"], r["deger"], r["tutar_try"])
                for b in ekran["items"] for r in b["kanit"]["satirlar"]]
    assert [(k["Bulgu"], k["Kayıt"], k["Ayrıntı"], k["Değer"], k["TRY"]) for k in kanit] == beklenen
    return ekran, wb, satir


def test_bulgular_excel_ekranla_ayni_ve_durum_gecmis_yoneticide(ortam, db_path):
    _teklif_ekle(db_path)
    assert _eylem(ortam, "son-alim-pahali", "isaretle").status_code == 200
    assert _eylem(ortam, "hep-en-ucuz", "kapat", neden="veri_hatasi").status_code == 200
    ekran, wb, satir = _ekran_excel_esit(ortam)
    assert wb.sheetnames == ["Bulgular", "Kanıt", "Geçmiş", "Dayanak", "Açıklamalar"]     # T63-G
    # T63-G: her sayfanın başlığı ≤ 15; kısaltılan dört başlığın tam adı Açıklamalar'da
    for ad in ("Bulgular", "Kanıt", "Geçmiş"):
        uzun = [v for v in next(wb[ad].iter_rows(max_row=1, values_only=True)) if v and len(str(v)) > 15]
        assert not uzun, (ad, uzun)
    ac = {r[0]: r[1] for r in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True)}
    assert ac == {"Tutar TRY": "Tutar TRY (kur çevrimli)", "Para dışı değer": "Para dışı değer (TL-yıl / kayıt)",
                  "Gösterilen": "Kanıt gösterilen", "Kanıt sütunları": "Kanıt başlıkları"}
    assert sum(1 for b in ekran["items"] if b["kanit"]["satirlar"]) >= 3            # kanıt listeleri gerçekten dolu
    durum = {s["Bulgu"]: (s["Durum"], s["Kapanış nedeni"]) for s in satir}
    bas = {b["kural"]: b["baslik"] for b in ekran["items"]}
    assert durum[bas["son-alim-pahali"]] == ("işaretli", None)
    assert durum[bas["hep-en-ucuz"]] == ("kapatıldı", "veri hatası")
    _, gecmis = _sayfa(wb, "Geçmiş")
    g = ortam.get("/api/bulgular/gecmis").json()["rows"]
    assert [(x["Bulgu"], x["Eylem"]) for x in gecmis] == [(bas[r["kural"]], r["eylem_metni"]) for r in g] and len(g) == 2
    d, metin = _dayanak(wb)
    assert d["Filtre"] == "yok (tüm kayıtlar)" and d["Satır sayısı"] == 19 and d["Satır sayısı: Geçmiş"] == 2
    assert "Veri yetkisi" not in d and "Kapsam dışı" not in metin and "kısıtlı görünüm" not in metin
    assert ekran["basis"]["sira"] in metin and "işaretli 1" in metin and "kapatılan 1" in metin


@pytest.mark.parametrize("q", [{"year": 2025}, {"company_id": A}, {"f": "evrak_tipi:PO001"}])
def test_bulgular_excel_suzgec_ekranla_ayni(ortam, q):
    _, wb, _ = _ekran_excel_esit(ortam, q)
    d, _ = _dayanak(wb)
    assert any(k.startswith("Filtre:") for k in d)


def test_bulgular_excel_kisitli_durum_gecmis_yok_ve_kapsam_disi_notu(kapali_tablolar, ortam, db_path):
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    _teklif_ekle(db_path)
    _evrak_tipi(db_path, 7, "PO002")
    izl_a, _ = _izleyici(ortam, "izle_xa", [A])
    izl_k, _ = _kuralli_izleyici(ortam, "izle_xk", tum=True)
    for c, kural in ((izl_a, False), (izl_k, True)):
        ekran, wb, satir = _ekran_excel_esit(c)
        assert wb.sheetnames == ["Bulgular", "Kanıt", "Dayanak", "Açıklamalar"]                      # Geçmiş sayfası YOK
        baslik = list(wb["Bulgular"].iter_rows(values_only=True))[0]
        assert not {"Durum", "Atanan", "Kapanış nedeni", "Durum zamanı"} & set(baslik)
        d, metin = _dayanak(wb)
        assert "yönetici görünümünde izlenir" in metin and "kısıtlı görünüm" in metin
        assert "GIZLI" not in metin and not any("GIZLI" in str(v) for s in satir for v in s.values())
        assert ("Veri yetkisi" in d) == kural
        if kural:
            assert "kapsam dışı: teklif, talep, cari" in d["Veri yetkisi"]
            kd = [s for s in satir if s["Hesap"] == ekran["basis"]["hesap"]["kapsam_disi"]]
            assert {s["Bulgu"] for s in kd} == {b["baslik"] for b in ekran["items"] if b["hesap"] == "kapsam_disi"}
            assert len(kd) == 3 and all(s["Sayı"] is None and s["Tutar TRY"] is None for s in kd)
            assert "Kapsam dışı 3 kural" in metin and "0 değil" in metin
        else:
            assert "Firma yetkisi: yalnız yetkili" in metin
    # kısıtlı Excel yöneticinin durum değişikliğinden BAĞIMSIZ (çıkarım kanalı yok)
    once = [list(_excel(izl_a)[ad].iter_rows(values_only=True)) for ad in ("Bulgular", "Kanıt")]
    assert _eylem(ortam, "son-alim-pahali", "kapat", neden="beklenen").status_code == 200
    sonra = [list(_excel(izl_a)[ad].iter_rows(values_only=True)) for ad in ("Bulgular", "Kanıt")]
    assert once == sonra


def test_risk_acik_siparis_try_sirali_kesikte_en_buyukler_ve_bulgularla_ayni_sayi(ortam, db_path):
    """Tur 5 g1 (X3): /risk açık sipariş listesi TRY etkisine göre sıralı — 500'de kesilince en ESKİ değil en BÜYÜK
    500 kalır; tutarı bilinmeyen (kur yok) en sonda. Sayı, tutar ve 'en eski' TAM kümeden; Risk ekranının okuduğu
    sayı (basis.order_count) = Bulgular 'açık' kuralının sayısı. Kurgu: eski sipariş ucuz, yeni sipariş pahalı."""
    import datetime as dt
    n = 530
    c = sqlite3.connect(db_path)
    c.executemany("INSERT INTO products(id, code, name) VALUES(?,?,?)",
                  [(100 + i, f"TS{i:04d}", f"Uydurma urun {i}") for i in range(n)])
    gun = lambda i: (dt.date(2023, 1, 1) + dt.timedelta(days=i)).isoformat()   # noqa: E731
    po = [(3000 + i, f"R{3000 + i}", A, X, gun(i), gun(i), "TRY", 1.0, "1 - ALI / 01.03.2025 12:00:00", "ali")
          for i in range(n)]
    po.append((4000, "R-KURSUZ", A, X, gun(0), gun(0), "USD", 1.0, "1 - ALI / 01.03.2025 12:00:00", "ali"))
    oi = [(3000 + i, 3000 + i, 100 + i, 1, 10.0 + i, 10.0 + i, "Hiç", "Hiç", None) for i in range(n)]
    oi.append((4000, 4000, 100, 1, 9e9, 9e9, "Hiç", "Hiç", None))           # kur yok: TL tutarı bilinmez
    c.executemany("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, "
                  "currency, exchange_rate, approval_info, requestor, source, order_type) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?,'SA','PO001')", po)
    c.executemany("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, "
                  "delivery_status, invoice_status, stock_entry_date) VALUES(?,?,?,?,?,?,?,?,?)", oi)
    c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('analiz_gecikme_esik_gun', '5')")
    c.commit()
    c.close()
    ilk = ortam.get("/api/analytics/risk", params={"limit": 500}).json()
    tam = []
    for off in range(0, 2000, 500):
        tam += ortam.get("/api/analytics/risk", params={"limit": 500, "offset": off}).json()["old_pending_orders"]
    tot, bas = ilk["totals"]["old_pending_orders"], ilk["basis"]["old_pending_orders"]
    assert len(tam) == tot["count"] == bas["order_count"] > 500              # ön koşul: liste gerçekten kesik
    sayfa = ilk["old_pending_orders"]
    assert len(sayfa) == 500 and sayfa == tam[:500]
    tl = [x["total_spend"] for x in sayfa]
    assert tl == sorted(tl, reverse=True)                                    # TRY büyükten küçüğe
    kalan = [x["total_spend"] for x in tam[500:] if x["total_spend"] is not None]
    assert min(tl) >= max(kalan)                                             # kesikte en büyük 500 kaldı
    assert tam[-1]["order_no"] == "R-KURSUZ" and tam[-1]["total_spend"] is None   # tutarı bilinmeyen en sonda
    # 'en eski' tam kümeden: en eski sipariş (ucuz) ilk sayfada YOK ama dayanakta doğru
    en_eski = max(x["age_days"] for x in tam)
    assert bas["oldest_age_days"] == en_eski > max(x["age_days"] for x in sayfa)
    assert bas["sort"] == "total_spend_desc"
    # Risk ekranı ile Bulgular aynı sayı/tutar/en eski
    a = _kural(ortam.get(URL), "acik-90")
    assert a["sayi"] == bas["order_count"] == tot["count"]
    assert a["tutar_try"] == round(tot["amount"], 2) == round(bas["total_amount"], 2)
    assert f"en eski {en_eski:,} gün".replace(",", ".") in a["alt"]


def test_risk_gecikmis_tedarikci_sayaci_tam_kumeden(ortam, db_path):
    """Tur 5 g1 takip: Paranın yolu işaretleri için tedarikçi başına sayaç TAM kümeden (sayfa limit=1 olsa da)."""
    c = sqlite3.connect(db_path)
    po = [(5000 + i, f"V{i}", A, (X if i % 2 else Y), f"2024-0{1 + i}-01", f"2024-0{1 + i}-01", "TRY", 1.0,
           "1 - ALI / 01.03.2025 12:00:00", "ali") for i in range(6)]
    c.executemany("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, "
                  "currency, exchange_rate, approval_info, requestor, source, order_type) "
                  "VALUES(?,?,?,?,?,?,?,?,?,?,'SA','PO001')", po)
    c.executemany("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, "
                  "delivery_status, invoice_status, stock_entry_date) VALUES(?,?,?,?,?,?,?,?,?)",
                  [(5000 + i, 5000 + i, 1, 1, 100.0 * (i + 1), 100.0 * (i + 1), "Hiç", "Hiç", None) for i in range(6)])
    c.commit()
    c.close()
    r = ortam.get("/api/analytics/risk", params={"limit": 1}).json()
    tam = ortam.get("/api/analytics/risk", params={"limit": 500}).json()["old_pending_orders"]
    sup = r["basis"]["old_pending_orders"]["suppliers"]
    assert len(r["old_pending_orders"]) == 1 and len(tam) > 1                   # ön koşul: sayfa kesik
    assert sum(s["order_count"] for s in sup) == r["totals"]["old_pending_orders"]["count"] == len(tam)
    for s in sup:
        mine = [x for x in tam if x["supplier_id"] == s["supplier_id"]]
        assert s["order_count"] == len(mine)
        assert s["oldest_age_days"] == max(x["age_days"] for x in mine)
        assert s["total_spend"] == pytest.approx(sum(x["total_spend"] for x in mine))
    tl = [s["total_spend"] for s in sup]
    assert tl == sorted(tl, reverse=True)                                        # X3


def test_yalniz_kendi_kullanici_kisitsiz_sayilmaz_bulgu_atanamaz(ortam):
    from app.routers import bulgular as RB
    _, uid = _izleyici(ortam, "yalniz_kendi", tum=True)
    pid = next(u for u in ortam.get("/api/auth/users").json() if u["id"] == uid)["profil"]["id"]
    p = ortam.get(f"/api/auth/profiller/{pid}").json()
    r = ortam.put(f"/api/auth/profiller/{pid}", json={"ad": p["ad"], "aciklama": p.get("aciklama"), "tum_firmalar": True, "firmalar": [],
                                                      "kurallar": [], "ekranlar": p["ekranlar"], "siparis_kapsami": "kendi"})
    assert r.status_code == 200, r.text
    assert RB._kisitsiz_kullanici(uid) is False
    r = _eylem(ortam, "faturasiz-30", "ata", atanan_id=uid)
    assert r.status_code == 400 and "kısıtlı kullanıcı bulgu durumunu göremez" in r.json()["detail"].lower()
