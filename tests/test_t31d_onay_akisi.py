"""Tur 31-D — Sipariş çekmecesi · Süreç sekmesi "Onay akışı" ucu (`GET /api/orders/{id}/onay-akisi`). Tüm veri UYDURMA.

Çözümleme TEK yerde (app/services/ekip/onay_zinciri): bu uç yalnız tek siparişe uygular. Kademe süresi, en uzun kademe ve
uzun bekleyen kademe SUNUCUDA; arayüz hesaplamaz. Boş/ayrıştırılamayan metin uydurma adım üretmez, bozuk parça sayılır.
Yetki: kişi izninden BAĞIMSIZ (karar: onaycı adı sipariş ekranında görünür); firma kapsamı gölge görünümden
(başka firmanın siparişi 404, var olmayanla aynı); girişsiz 401.
"""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _tohum(db_path):
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Uyd Firma A'), (2, 'B02', 'GIZLI-B-FIRMA');
        INSERT INTO suppliers(id, name, vkn) VALUES (1, 'Uyd Ted 1', '1001'), (2, 'GIZLI-B-TED', '9999');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, currency,
                                    exchange_rate, approval_info) VALUES
          (1, 'S1', 1, 1, '2026-01-10', '2026-01-15', 'TRY', 1,
           '1 - UYD ONAYCI BIR / 11.01.2026 12:00:00 || 2 - UYD ONAYCI IKI / 14.01.2026 12:00:00 || 3 - UYD ONAYCI UC / 15.01.2026 00:00:00'),
          (2, 'S2', 1, 1, '2026-01-10', '2026-01-12', 'TRY', 1, '1 - UYD ONAYCI BIR / 12.01.2026 00:00:00'),
          (3, 'S3', 1, 1, '2026-02-01', NULL, 'TRY', 1,
           '1 - UYD ONAYCI BIR / 02.02.2026 00:00:00 || 2 -  / 01.01.2100 00:00:00 || 3 -  / 01.01.1975 00:00:00'),
          (4, 'S4', 1, 1, '2026-02-28', '2026-03-06', 'TRY', 1,
           '1 - UYD A / 01.03.2026 00:00:00 || 2 - UYD B / 02.03.2026 00:00:00 || 3 - UYD C / 05.03.2026 00:00:00 || 4 - UYD D / 06.03.2026 00:00:00'),
          (5, 'S5', 1, 1, '2026-03-01', NULL, 'TRY', 1, NULL),
          (6, 'S6', 1, 1, '2026-03-01', NULL, 'TRY', 1, 'bozuk onay metni'),
          (7, 'S7', 1, 1, '2026-01-02', NULL, 'TRY', 1, '1 - UYD ONAYCI BIR / 03.01.2026 00:00:00 || anlamsiz parca'),
          (8, 'S8', 1, 1, '2026-02-27', NULL, 'TRY', 1, '1 - UYD ONAYCI BIR / 28.02.2026 00:00:00 || 2 -  / 01.01.2100 00:00:00'),
          (10, 'S10', 1, 1, '2026-02-20', NULL, 'TRY', 1, '1 - UYD ONAYCI BIR / 05.03.2026 00:00:00 || 2 -  / 01.01.2100 00:00:00'),
          (11, 'S11', 1, 1, NULL, '2026-01-20', 'TRY', 1,
           '1 - UYD ONAYCI BIR / 18.01.2026 00:00:00 || 2 - UYD ONAYCI IKI / 20.01.2026 00:00:00'),
          (9, 'B-SIP-9', 2, 2, '2026-02-01', '2026-02-03', 'TRY', 1, '1 - GIZLI-B-ONAYCI / 03.02.2026 00:00:00');
    """)
    c.commit()
    c.close()


def _al(c, oid):
    r = c.get(f"/api/orders/{oid}/onay-akisi")
    assert r.status_code == 200, r.text
    return r.json()


def _k(d, no):
    return next(k for k in d["kademeler"] if k["kademe"] == no)


def test_uc_kademe_sureler_en_uzun_ve_toplam(admin_client, db_path):
    _tohum(db_path)
    d = _al(admin_client, 1)
    assert d["durum"] == "var" and d["ayristirilamadi"] == 0
    assert [k["kademe"] for k in d["kademeler"]] == [1, 2, 3]
    assert [k["kisi"] for k in d["kademeler"]] == ["UYD ONAYCI BIR", "UYD ONAYCI IKI", "UYD ONAYCI UC"]
    assert [k["durum"] for k in d["kademeler"]] == ["onaylandi"] * 3
    assert [k["gun"] for k in d["kademeler"]] == [1.5, 3.0, 0.5]       # 1. kademe − sipariş tarihi; sonra ardışık
    assert _k(d, 1)["zaman"] == "2026-01-11T12:00:00"
    assert d["en_uzun_kademe"] == 2 and _k(d, 2)["istisna"] == "en_uzun"
    assert _k(d, 1)["istisna"] is None and _k(d, 3)["istisna"] is None
    assert d["toplam_gun"] == 5.0 and d["bekleyen"] == 0
    assert d["tanim"]


def test_tek_kademe_en_uzun_isaretlenmez(admin_client, db_path):
    _tohum(db_path)
    d = _al(admin_client, 2)
    assert [k["gun"] for k in d["kademeler"]] == [2.0]
    assert d["en_uzun_kademe"] is None and _k(d, 1)["istisna"] is None
    assert d["toplam_gun"] == 2.0


def test_dort_kademe(admin_client, db_path):
    _tohum(db_path)
    d = _al(admin_client, 4)
    assert [k["gun"] for k in d["kademeler"]] == [1.0, 1.0, 3.0, 1.0]
    assert d["en_uzun_kademe"] == 3 and d["toplam_gun"] == 6.0


def test_yer_tutucu_kademeler_bekliyor_ve_uzun_bekleme(admin_client, db_path):
    _tohum(db_path)
    d = _al(admin_client, 3)
    assert [k["durum"] for k in d["kademeler"]] == ["onaylandi", "bekliyor", "bekliyor"]
    k2, k3 = _k(d, 2), _k(d, 3)
    assert k2["kisi"] is None and k2["zaman"] is None and k2["gun"] is None      # 2100 yer tutucu onay sayılmaz
    assert k3["kisi"] is None and k3["zaman"] is None                              # 1975 yer tutucu
    assert d["toplam_gun"] is None and d["bekleyen"] == 2
    # veri tarihi = firmanın en son dönem tarihi (sipariş tarihi, yoksa onay; S5/S6 2026-03-01): ilk bekleyen kademe
    # son onaydan beri bekler
    assert d["veri_tarihi"] == "2026-03-01"
    assert k2["bekleme_gun"] == 27 and k3["bekleme_gun"] is None               # sonraki kademe henüz başlamadı
    assert d["uzun_bekleme_esik_gun"] == 7 and k2["istisna"] == "uzun_bekleyen"


def test_kisa_bekleme_istisna_degil(admin_client, db_path):
    _tohum(db_path)
    d = _al(admin_client, 8)                     # 28.02 onay → veri tarihi 01.03: 1 gün < 7
    assert _k(d, 2)["bekleme_gun"] == 1 and _k(d, 2)["istisna"] is None
    d = _al(admin_client, 10)                    # son onay veri tarihinden sonra: negatif bekleme yazılmaz
    assert _k(d, 2)["bekleme_gun"] is None and _k(d, 2)["istisna"] is None


def test_siparis_tarihi_yoksa_ilk_kademe_veri_yok_onay_tarihi_baslangic_degil(admin_client, db_path):
    """KAPI kuralı: 1. kademe başlangıcı YALNIZ sipariş tarihi. Dönem tarihi onay tarihine düşerse (zincirin sonu)
    sahte negatif süre çıkardı; artık 'siparis_tarihi_yok' ve süre yok."""
    _tohum(db_path)
    d = _al(admin_client, 11)
    k1, k2 = _k(d, 1), _k(d, 2)
    assert k1["gun"] is None and k1["neden"] == "siparis_tarihi_yok"
    assert k2["gun"] == 2.0 and k2["neden"] is None
    assert d["toplam_gun"] is None and d["en_uzun_kademe"] is None      # tek ölçülen kademe: istisna yok


def test_bos_onay_bilgisi_uydurma_adim_yok(admin_client, db_path):
    _tohum(db_path)
    d = _al(admin_client, 5)
    assert d["durum"] == "bos" and d["kademeler"] == [] and d["ayristirilamadi"] == 0
    assert d["ham_metin"] is None and d["toplam_gun"] is None


def test_bozuk_metin_sessiz_atilmaz(admin_client, db_path):
    _tohum(db_path)
    d = _al(admin_client, 6)
    assert d["durum"] == "ayristirilamadi" and d["kademeler"] == []
    assert d["ayristirilamadi"] == 1 and d["ham_metin"] == "bozuk onay metni"


def test_kismi_bozuk_parca_sayilir(admin_client, db_path):
    _tohum(db_path)
    d = _al(admin_client, 7)
    assert d["durum"] == "var" and [k["kademe"] for k in d["kademeler"]] == [1]
    assert d["ayristirilamadi"] == 1 and "anlamsiz parca" in d["ham_metin"]


def test_olmayan_siparis_404(admin_client, db_path):
    _tohum(db_path)
    assert admin_client.get("/api/orders/999/onay-akisi").status_code == 404


def test_girissiz_401(client, db_path):
    _tohum(db_path)
    assert client.get("/api/orders/1/onay-akisi").status_code == 401


def _izleyici(admin, ad, firmalar):
    r = admin.post("/api/auth/users", json={"username": ad, "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == ad)
    _firma_ver(admin, uid, firmalar, tum=False)
    from app.main import app
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": ad, "password": "Gecici-1234"}).status_code == 200
    assert c.post("/api/auth/change-password",
                  json={"old_password": "Gecici-1234", "new_password": "Izleyici-A-2026"}).status_code == 200
    return c


def test_izleyici_kisi_izni_olmadan_adlari_gorur_baska_firma_404(admin_client, db_path):
    _tohum(db_path)
    v = _izleyici(admin_client, "izle_a", [1])          # ekip ayarında kişi izni varsayılan: yalnız yönetici
    d = _al(v, 1)
    assert _k(d, 1)["kisi"] == "UYD ONAYCI BIR"
    r = v.get("/api/orders/9/onay-akisi")
    assert r.status_code == 404 and "GIZLI" not in r.text
    assert "GIZLI" in json.dumps(_al(admin_client, 9))  # yönetici B'yi görür
