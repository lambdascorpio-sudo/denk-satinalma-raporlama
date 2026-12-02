"""Tur 36-E — Yönetici Göstergeleri (sunucu yarısı; Mesaj 26). Ekran anahtarı `yonetici` + 5 hesap (/api/yonetici/...).

Kırmızı-önce: her hesap uydurma fixture ile — hafta sınırı, tam N dakika, onay damgası yok, teklif yok. YETKİ: izleyici
403 + katalogda yok, admin 200, ekranı açılan özel profil 200, firma / sipariş tipi kapsamı dışı veri ve SAYI sızmaz;
mevcut profillerin göç sonrası ekran kümesi birebir; aynı-gün bölünme kartı değişmedi. Veriler uydurma.
"""
import json
import sqlite3

import pytest

from app import yetki_profili as YP
from tests import test_firma_yetki_detektor as D
from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil, _yerlesik

A, B = 1, 2
S1, S2, S3, SB = 1, 2, 3, 4
P1, P2, PB = 1, 2, 3
KAT_KOK, KAT_ALT, KAT_B = 1, 2, 3
GIZLI = "GIZLI-B"
B_TUTAR = 777777.77


def _seed(db_path, siparisler, teklifler=(), tip="PO001"):
    """siparisler: (id, firma, tedarikçi, sipariş tarihi, onay bilgisi, talep no, [(ürün, miktar, fiyat)], [tip])."""
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Firma A'), ({B}, 'B02', '{GIZLI}-FIRMA');
        INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES ({S1}, 'Ted Bir', '1001', 'T1'),
            ({S2}, 'Ted Iki', '1002', 'T2'), ({S3}, 'Ted Uc', '1003', 'T3'), ({SB}, '{GIZLI}-TED', '9999', 'TB');
        INSERT INTO product_categories(id, name, parent_id) VALUES ({KAT_KOK}, 'Kat Kok', NULL),
            ({KAT_ALT}, 'Kat Alt', {KAT_KOK}), ({KAT_B}, '{GIZLI}-KAT', NULL);
        INSERT INTO products(id, code, name, category_id, unit) VALUES ({P1}, 'U-1', 'Urun Bir', {KAT_KOK}, 'AD'),
            ({P2}, 'U-2', 'Urun Iki', {KAT_ALT}, 'AD'), ({PB}, '{GIZLI}-U', '{GIZLI}-URUN', {KAT_B}, 'AD');
    """)
    for s in siparisler:
        oid, firma, ted, tarih, onay, talep, kalemler = s[:7]
        evrak = s[7] if len(s) > 7 else tip
        no = f"{GIZLI}-S{oid}" if firma == B else f"S-{oid}"
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, "
                  "order_type, currency, exchange_rate, source, approval_info, internal_req_no) "
                  "VALUES(?,?,?,?,?,?,?,'TRY',1.0,'SA',?,?)",
                  (oid, no, firma, ted, tarih, tarih, evrak, onay, talep))
        for urun, miktar, fiyat in kalemler:
            c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, "
                      "req_no) VALUES(?,?,?,'AD',?,?,?)", (oid, urun, miktar, fiyat, miktar * fiyat, talep))
    for talep, ted, firma, urun, fiyat, tarih in teklifler:
        c.execute("INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, "
                  "unit, currency, quote_date) VALUES(?,?,?,?,?,?,1,'AD','TRY',?)",
                  (f"RFQ-{talep}", talep, ted, firma, urun, fiyat, tarih))
    c.commit()
    c.close()


def _onay(ad, zaman):
    return f"1 - {ad} / {zaman}"


def _b_siparisleri(baslangic=900):
    """B firmasının aynı hafta / aynı dakika / teklifsiz siparişleri — her KPI'ya girebilecek biçimde (sızma tuzağı)."""
    return [(baslangic + i, B, SB, "2025-03-04", _onay(f"{GIZLI}-ONAYCI", f"04.03.2025 11:00:0{i}"), None,
             [(PB, 1, B_TUTAR)]) for i in range(6)]


def _sizmaz(r):
    metin = r.text
    assert GIZLI not in metin and "777777" not in metin, metin[:400]


def _yonetici_profili(admin, ad="Mudur", firmalar=None, kurallar=(), ekranlar=("yonetici",)):
    pid = _profil(admin, f"P-{ad}", firmalar, kurallar, ekranlar=ekranlar)
    _kullanici(admin, ad, pid)
    return _istemci(ad)


def _ayar(admin, key, value):
    r = admin.put(f"/api/settings/{key}", json={"value": str(value)})
    assert r.status_code == 200, r.text


# ═══ 1. Ekran anahtarı · katalog · göç ═════════════════════════════════════════════════════════════════════════════

def test_ekran_katalogda_ve_izleyicide_varsayilan_kapali():
    assert ("yonetici", "Yönetici Göstergeleri") in [(k, a) for k, a, _g in YP.EKRANLAR]
    assert "yonetici" not in YP.IZLEYICI_EKRANLARI
    assert "yonetici" not in YP.YALNIZ_YONETICI          # admin başka yönetici profiline açabilir
    assert "yonetici" not in YP.CEKMECE_EKRANLARI


def test_yeni_veritabaninda_yalniz_yonetici_profili_gorur(admin_client, db_path):
    c = sqlite3.connect(db_path)
    acik = {r[0]: r[1] for r in c.execute(
        "SELECT p.builtin, s.enabled FROM access_profile_screens s JOIN access_profiles p ON p.id = s.profile_id "
        "WHERE s.screen_key = 'yonetici'")}
    c.close()
    assert acik == {"yonetici": 1, "izleyici": 0}
    me = admin_client.get("/api/auth/me").json()
    assert "yonetici" in me["ekranlar"]


def test_gocte_mevcut_profiller_ekrani_almaz_birebir(admin_client, db_path):
    """36-E öncesi veritabanı: profil satırlarında `yonetici` anahtarı YOK. Göç (init_db) sonrası her profilin etkin ekran
    kümesi BİREBİR aynı kalır — İzleyici, adlı ve özel profil yeni ekranı almaz; Yönetici zaten tümünü görür."""
    from app import database
    _profil(admin_client, "Adli Profil", None, ekranlar=["ozet", "risk"])
    admin_client.post("/api/auth/users", json={"username": "eski_izleyici", "password": "Gecici-1234",
                                               "role": "viewer"})
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    c.execute("DELETE FROM access_profile_screens WHERE screen_key = 'yonetici'")     # 36-E öncesi durum
    c.commit()
    pids = [r[0] for r in c.execute("SELECT id FROM access_profiles ORDER BY id")]
    once = {p: (YP.profil_etkin(c, p).acik) for p in pids}
    c.close()
    database.init_db()
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    sonra = {p: (YP.profil_etkin(c, p).acik) for p in pids}
    yon = YP.yerlesik_id(c, "yonetici")
    c.close()
    assert once == sonra
    assert all("yonetici" not in a for p, a in sonra.items() if p != yon)
    assert "yonetici" in sonra[yon]


def test_izleyici_403_ve_katalogda_yok(admin_client, db_path):
    _seed(db_path, [])
    _kullanici(admin_client, "izl", _yerlesik(admin_client, "izleyici"))
    izl = _istemci("izl")
    for yol in ("/api/yonetici/birlestirme", "/api/yonetici/kural-disi", "/api/yonetici/seri-onay",
                f"/api/yonetici/pazarlik/{S1}", f"/api/yonetici/kategori/{KAT_KOK}", "/api/yonetici/secenekler"):
        r = izl.get(yol)
        assert r.status_code == 403 and r.json().get("ekran_kapali") is True, (yol, r.status_code, r.text)
    kat = izl.get("/api/auth/ekranlar").json()
    assert "yonetici" not in [e["anahtar"] for e in kat["ekranlar"]] and kat["ekran_toplam"] == 15   # Tur 47-L: + Açık siparişler · 47-O: + Talepler · 53-P6: + Tanımlar
    assert "yonetici" not in izl.get("/api/auth/me").json()["ekranlar"]
    ara = izl.get("/api/ara", params={"q": "Yönetici Göstergeleri"}).json()
    assert not [g for g in ara["gruplar"] if g.get("tur") == "ekran"]
    assert "/yonetici" not in json.dumps(ara["gruplar"], ensure_ascii=False)
    # admin katalogda görür (profil düzenleyicideki anahtar satırı)
    kat_admin = admin_client.get("/api/auth/ekranlar").json()
    assert "yonetici" in [e["anahtar"] for e in kat_admin["ekranlar"]] and kat_admin["ekran_toplam"] == 16   # 47-O: + Talepler · 53-P6: + Tanımlar


def test_admin_200_ve_acilan_ozel_profil_200(admin_client, db_path):
    _seed(db_path, [(1, A, S1, "2025-03-03", _onay("Onayci", "03.03.2025 10:00:00"), None, [(P1, 1, 100)])])
    mudur = _yonetici_profili(admin_client)
    for c in (admin_client, mudur):
        for yol in ("/api/yonetici/birlestirme", "/api/yonetici/kural-disi", "/api/yonetici/seri-onay",
                    f"/api/yonetici/pazarlik/{S1}", f"/api/yonetici/kategori/{KAT_KOK}", "/api/yonetici/secenekler"):
            r = c.get(yol)
            assert r.status_code == 200, (yol, r.text)
    kat = mudur.get("/api/auth/ekranlar").json()
    assert "yonetici" in [e["anahtar"] for e in kat["ekranlar"]]


def test_her_erisim_denetim_kaydina_yazilir(admin_client, db_path):
    _seed(db_path, [])
    mudur = _yonetici_profili(admin_client)
    mudur.get("/api/yonetici/seri-onay", params={"year": 2025})
    mudur.get(f"/api/yonetici/pazarlik/{S1}")
    c = sqlite3.connect(db_path)
    rows = c.execute("SELECT username, action, target FROM audit_log WHERE action = 'yonetici_goster' "
                     "ORDER BY id").fetchall()
    c.close()
    assert [(r[0], r[2]) for r in rows] == [("Mudur", "seri-onay"), ("Mudur", "pazarlik")]


def test_firma_kapsami_disi_veri_ve_sayi_sizmaz(admin_client, db_path):
    a = [(1, A, S1, "2025-03-03", _onay("Onayci A", "03.03.2025 10:00:00"), None, [(P1, 2, 100)]),
         (2, A, S1, "2025-03-05", None, None, [(P2, 1, 50)])]
    _seed(db_path, a + _b_siparisleri(), teklifler=[("T-X", S1, A, P1, 90, "2025-02-01")])
    mudur = _yonetici_profili(admin_client, firmalar=[A])
    for yol in ("/api/yonetici/birlestirme", "/api/yonetici/kural-disi", "/api/yonetici/seri-onay",
                f"/api/yonetici/kategori/{KAT_KOK}", f"/api/yonetici/pazarlik/{S1}", "/api/yonetici/secenekler"):
        r = mudur.get(yol)
        assert r.status_code == 200, (yol, r.text)
        _sizmaz(r)
    assert mudur.get("/api/yonetici/birlestirme", params={"company_id": B}).status_code == 403
    assert mudur.get(f"/api/yonetici/pazarlik/{SB}").status_code == 404
    assert mudur.get(f"/api/yonetici/kategori/{KAT_B}").status_code == 404
    b = mudur.get("/api/yonetici/birlestirme").json()
    assert b["basis"]["siparis_toplam"] == 2 and b["grup"] == 1
    s = mudur.get("/api/yonetici/seri-onay").json()
    assert s["seri"] == 0
    # admin (tüm firmalar) B serisini görür — kapsam gerçekten süzüyor
    assert admin_client.get("/api/yonetici/seri-onay").json()["seri"] == 1


def test_siparis_tipi_kapsami_disi_sizmaz(admin_client, db_path):
    gizli_tip = [(50 + i, A, S2, "2025-03-04", _onay(f"{GIZLI}-TIP-ONAYCI", f"04.03.2025 09:00:0{i}"), None,
                  [(P1, 1, B_TUTAR)], "TIP-GIZLI") for i in range(6)]
    a = [(1, A, S1, "2025-03-03", _onay("Onayci A", "03.03.2025 10:00:00"), None, [(P1, 2, 100)]),
         (2, A, S1, "2025-03-05", None, None, [(P2, 1, 50)])]
    _seed(db_path, a + gizli_tip)
    mudur = _yonetici_profili(admin_client, firmalar=[A],
                              kurallar=[{"field": "evrak_tipi", "values": ["PO001"]}])
    for yol in ("/api/yonetici/birlestirme", "/api/yonetici/kural-disi", "/api/yonetici/seri-onay",
                f"/api/yonetici/kategori/{KAT_KOK}", f"/api/yonetici/pazarlik/{S1}", "/api/yonetici/secenekler"):
        r = mudur.get(yol)
        assert r.status_code == 200, (yol, r.text)
        _sizmaz(r)
    assert mudur.get(f"/api/yonetici/pazarlik/{S2}").status_code in (200, 404)
    _sizmaz(mudur.get(f"/api/yonetici/pazarlik/{S2}"))
    assert mudur.get("/api/yonetici/birlestirme").json()["basis"]["siparis_toplam"] == 2


# ═══ 2. Birleştirme fırsatı ═════════════════════════════════════════════════════════════════════════════════════════

def test_birlestirme_takvim_haftasi_ve_hafta_siniri(admin_client, db_path):
    _seed(db_path, [
        (1, A, S1, "2025-03-03", None, None, [(P1, 1, 100)]),    # Pazartesi
        (2, A, S1, "2025-03-05", None, None, [(P1, 2, 100)]),    # Çarşamba — aynı hafta → grup
        (3, A, S2, "2025-03-09", None, None, [(P1, 1, 10)]),     # Pazar
        (4, A, S2, "2025-03-10", None, None, [(P1, 1, 10)]),     # ertesi Pazartesi — HAFTA SINIRI: grup değil
        (5, A, S3, "2025-03-04", None, None, [(P1, 1, 10)]),     # tek sipariş
    ])
    r = admin_client.get("/api/yonetici/birlestirme").json()
    assert r["status"] == "hesaplandi" and r["pencere_gun"] == 7
    assert r["grup"] == 1 and r["siparis"] == 2 and r["toplam_try"] == 300.0
    g = r["rows"][0]
    assert (g["supplier_id"], g["baslangic"], g["bitis"], g["siparis"]) == (S1, "2025-03-03", "2025-03-09", 2)
    assert [s["order_id"] for s in g["siparisler"]] == [1, 2]
    assert r["basis"]["siparis_toplam"] == 5 and r["ayar"] == "yonetici_birlestirme_pencere_gun"
    _ayar(admin_client, "yonetici_birlestirme_pencere_gun", 1)        # pencere ayardan: 1 gün → aynı gün yok
    r1 = admin_client.get("/api/yonetici/birlestirme").json()
    assert r1["pencere_gun"] == 1 and r1["grup"] == 0 and r1["toplam_try"] is None


def test_birlestirme_bos_kapsam_veri_yok(admin_client, db_path):
    _seed(db_path, [])
    r = admin_client.get("/api/yonetici/birlestirme").json()
    assert r["status"] == "veri_yok" and r["grup"] is None and r["toplam_try"] is None


def test_ayni_gun_bolunme_anahtari_degismedi():
    from app.services.analytics import uyum as U
    s = {"company_id": 1, "supplier_id": 2, "donem_tarihi": "2025-03-05 00:00:00"}
    assert U.bolunme_anahtari(s) == (1, 2, "2025-03-05")
    assert U.bolunme_anahtari({**s, "supplier_id": None}) is None
    # pencere 7: Pazartesi başlangıçlı takvim haftası
    assert U.bolunme_anahtari(s, pencere_gun=7) == (1, 2, "2025-03-03")
    assert U.bolunme_anahtari({**s, "donem_tarihi": "2025-03-09"}, pencere_gun=7) == (1, 2, "2025-03-03")
    assert U.bolunme_anahtari({**s, "donem_tarihi": "2025-03-10"}, pencere_gun=7) == (1, 2, "2025-03-10")


def test_ayni_gun_bolunmus_karti_degismedi(admin_client, db_path):
    """Uyum 'onay sınırı altı bölünmüş' kartı yalnız AYNI GÜN gruplar (haftalık birleştirme onu genişletmez)."""
    _seed(db_path, [
        (1, A, S1, "2025-03-03", _onay("O", "03.03.2025 10:00:00"), None, [(P1, 1, 600)]),
        (2, A, S1, "2025-03-03", _onay("O", "03.03.2025 10:05:00"), None, [(P1, 1, 600)]),
        (3, A, S1, "2025-03-04", _onay("O", "04.03.2025 10:00:00"), None, [(P1, 1, 600)]),
    ])
    _ayar(admin_client, "onay_siniri", 1000)
    b = admin_client.get("/api/analytics/uyum").json()["bolunmus"]
    assert b["status"] == "hesaplandi" and b["cift"] == 1
    assert b["rows"][0]["siparisler"] == [1, 2] and b["rows"][0]["gun"] == "2025-03-03"


# ═══ 3. Kural dışı harcama ══════════════════════════════════════════════════════════════════════════════════════════

KURAL_DISI = [
    (1, A, S1, "2025-03-10", _onay("O", "10.03.2025 10:00:00"), "T-1", [(P1, 1, 100)]),   # teklifli + onaylı
    (2, A, S1, "2025-02-15", _onay("O", "15.02.2025 10:00:00"), "T-2", [(P1, 2, 100)]),   # teklifsiz (teklif penceresinden önce), onaylı
    (3, A, S2, "2025-03-12", None, "T-3", [(P2, 3, 100)]),                                  # teklifli, onaysız
    (4, A, S2, "2025-02-20", None, "T-4", [(P2, 4, 100)]),                                  # ikisi de yok (teklif penceresinden önce)
]
KURAL_DISI_TEKLIF = [("T-1", S1, A, P1, 100, "2025-03-01"), ("T-3", S2, A, P2, 100, "2025-03-01")]


def test_kural_disi_uc_parca(admin_client, db_path):
    _seed(db_path, KURAL_DISI, KURAL_DISI_TEKLIF)
    r = admin_client.get("/api/yonetici/kural-disi").json()
    assert r["status"] == "hesaplandi", r
    assert r["teklifsiz"] == {"tutar_try": 200.0, "kalem": 1}
    assert r["onaysiz"] == {"tutar_try": 300.0, "kalem": 1}
    assert r["ikisi_yok"] == {"tutar_try": 400.0, "kalem": 1}
    assert r["toplam"]["tutar_try"] == 900.0 and r["toplam"]["kalem"] == 3 and r["toplam"]["siparis"] == 3
    assert r["pay_pct"] == 90.0
    assert [(x["order_id"], x["tur"]) for x in r["rows"]] == [(4, "ikisi_yok"), (3, "onaysiz"), (2, "teklifsiz")]
    # Özet 'kontrol altında' ile AYNI kaynak (yeniden hesaplama yok): parça toplamları birebir
    from app.routers import analiz_ekranlari as AE
    from app.database import get_db
    conn = get_db()
    try:
        ka = AE.kontrol_altinda(conn, None, None)
    finally:
        conn.close()
    assert ka["parcalar"]["yalniz_onayli"]["tutar_try"] == r["teklifsiz"]["tutar_try"]
    assert ka["parcalar"]["ikisi_yok"]["tutar_try"] == r["ikisi_yok"]["tutar_try"]


def test_kural_disi_teklif_yok_veri_yok_sifir_degil(admin_client, db_path):
    _seed(db_path, KURAL_DISI)                     # teklif dökümü yüklenmemiş
    r = admin_client.get("/api/yonetici/kural-disi").json()
    assert r["status"] == "kilitli" and r["column"] == "Teklif dökümü"
    assert r["teklifsiz"] is None and r["onaysiz"] is None and r["ikisi_yok"] is None and r["toplam"] is None
    assert r["rows"] == []


def test_kural_disi_onay_bilgisi_hic_yok_kilitli(admin_client, db_path):
    _seed(db_path, [(1, A, S1, "2025-03-10", None, "T-1", [(P1, 1, 100)])],
          [("T-1", S1, A, P1, 100, "2025-03-01")])
    r = admin_client.get("/api/yonetici/kural-disi").json()
    assert r["status"] == "kilitli" and r["column"] == "Onay bilgisi" and r["onaysiz"] is None


def test_kural_disi_bos_kapsam_veri_yok(admin_client, db_path):
    _seed(db_path, [])
    r = admin_client.get("/api/yonetici/kural-disi").json()
    assert r["status"] == "veri_yok" and r["toplam"] is None


# ═══ 4. Seri onay ═══════════════════════════════════════════════════════════════════════════════════════════════════

def _seri_seed(db_path):
    sip = [(10 + i, A, S1, "2025-03-12", _onay("Hizli Onayci", f"12.03.2025 14:05:{i * 10:02d}"), None,
            [(P1, 1, 100)]) for i in range(5)]                         # 5 onay aynı dakikada → seri
    # tam dakika sınırı: 14:05:50, 14:05:55, 14:05:58 | 14:06:00, 14:06:05 → 1 dakikalık pencerede en çok 3
    zaman = ["14:05:50", "14:05:55", "14:05:58", "14:06:00", "14:06:05"]
    sip += [(20 + i, A, S2, "2025-03-12", _onay("Sinir Onayci", f"12.03.2025 {z}"), None, [(P1, 1, 10)])
            for i, z in enumerate(zaman)]
    sip += [(30, A, S3, "2025-03-12", None, None, [(P1, 1, 10)])]        # onay kaydı boş
    _seed(db_path, sip)


def test_seri_onay_ayni_dakika_ve_tam_dakika_siniri(admin_client, db_path):
    _seri_seed(db_path)
    r = admin_client.get("/api/yonetici/seri-onay").json()
    assert r["status"] == "hesaplandi" and (r["dakika"], r["min_onay"]) == (1, 5)
    assert r["seri"] == 1 and r["onay"] == 5 and r["onaylayan"] == 1 and r["toplam_try"] == 500.0
    s = r["rows"][0]
    assert s["onaylayan"] == "Hizli Onayci" and (s["baslangic"], s["bitis"]) == ("2025-03-12 14:05", "2025-03-12 14:05")
    assert [x["order_id"] for x in s["siparisler"]] == [10, 11, 12, 13, 14]
    assert r["basis"]["onay_kaydi_bos_siparis"] == 1 and r["basis"]["damgali_adim"] == 10
    _ayar(admin_client, "yonetici_seri_onay_dakika", 2)           # 2 dakika: sınırdaki 5 onay da seri olur
    r2 = admin_client.get("/api/yonetici/seri-onay").json()
    assert r2["seri"] == 2 and {x["onaylayan"] for x in r2["rows"]} == {"Hizli Onayci", "Sinir Onayci"}
    _ayar(admin_client, "yonetici_seri_onay_min_onay", 6)         # K=6: hiçbiri
    r3 = admin_client.get("/api/yonetici/seri-onay").json()
    assert r3["seri"] == 0 and r3["rows"] == [] and r3["toplam_try"] is None and r3["status"] == "hesaplandi"


def test_seri_onay_damgasi_yok_veri_yok(admin_client, db_path):
    _seed(db_path, [(1, A, S1, "2025-03-12", None, None, [(P1, 1, 10)]),
                    (2, A, S1, "2025-03-12", "1 - Ad Soyad / tarih yok", None, [(P1, 1, 10)])])
    r = admin_client.get("/api/yonetici/seri-onay").json()
    assert r["status"] == "veri_yok" and r["seri"] is None and r["onay"] is None
    assert r["column"] == "Onay bilgisi (onaylayan / tarih saat)"


def test_seri_onay_saatsiz_damga_sayilmaz(admin_client, db_path):
    """Yalnız tarih taşıyan damga (saat 00:00:00) dakika bilgisi değildir: seriye girmez, ayrı sayılır."""
    _seed(db_path, [(i, A, S1, "2025-03-12", _onay("Gece", "12.03.2025 00:00:00"), None, [(P1, 1, 10)])
                    for i in range(1, 7)])
    r = admin_client.get("/api/yonetici/seri-onay").json()
    assert r["status"] == "veri_yok" and r["basis"]["saatsiz_adim"] == 6


# ═══ 5. Pazarlık hazırlık kartı ═════════════════════════════════════════════════════════════════════════════════════

def test_pazarlik_karti_mevcut_hesaplari_cagirir(admin_client, db_path):
    _seed(db_path, [(1, A, S1, "2025-03-10", _onay("O", "10.03.2025 10:00:00"), "T-1", [(P1, 2, 100)]),
                    (2, A, S1, "2025-04-10", _onay("O", "10.04.2025 10:00:00"), "T-2", [(P1, 1, 110)])],
          [("T-1", S1, A, P1, 100, "2025-03-01"), ("T-1", S2, A, P1, 120, "2025-03-01")])
    r = admin_client.get(f"/api/yonetici/pazarlik/{S1}").json()
    assert r["tedarikci"] == {"id": S1, "ad": "Ted Bir"}
    for blok in ("fiyat_endeksi", "hacim", "teslim", "cuzdan_payi", "kardes", "teklifler"):
        assert blok in r, blok
    # aynı uçların yanıtıyla birebir (yeniden hesaplama yok)
    fe = admin_client.get(f"/api/suppliers/{S1}/fiyat-endeksi").json()
    assert r["fiyat_endeksi"] == {k: v for k, v in fe.items() if k != "supplier_id"}
    det = admin_client.get(f"/api/suppliers/{S1}").json()
    assert r["hacim"]["toplam_try"] == det["total_spend"] == 310.0
    assert r["hacim"]["yillik"] == det["spend_by_year"]
    sc = admin_client.get(f"/api/suppliers/{S1}/scorecard").json()
    assert r["teslim"] == {"scores": sc["scores"], "karne": sc["karne"], "basis": sc["basis"]}
    tk = admin_client.get(f"/api/suppliers/{S1}/teklifler", params={"page_size": 10}).json()
    assert r["teklifler"]["son"] == tk["data"] and r["teklifler"]["sayac"] == tk["sayac"]
    assert admin_client.get("/api/yonetici/pazarlik/999999").status_code == 404


# ═══ 6. Kategori paneli ═════════════════════════════════════════════════════════════════════════════════════════════

def test_kategori_paneli_agac_dahil(admin_client, db_path):
    _seed(db_path, [(1, A, S1, "2025-03-10", None, None, [(P1, 1, 300)]),     # kök kategori
                    (2, A, S2, "2025-03-11", None, None, [(P2, 1, 100)]),     # alt kategori (ağaçtan gelir)
                    (3, A, S2, "2025-04-11", None, None, [(P2, 1, 100)])])
    r = admin_client.get(f"/api/yonetici/kategori/{KAT_KOK}").json()
    assert r["status"] == "hesaplandi"
    assert r["kategori"]["ad"] == "Kat Kok" and r["kategori"]["alt_kategori_sayisi"] == 1
    assert r["harcama"]["tutar_try"] == 500.0 and r["harcama"]["kalem"] == 3
    assert r["tedarikci"]["sayi"] == 2
    # HHI: 300/500 = %60, 200/500 = %40 → 3600 + 1600
    assert r["hhi"]["deger"] == 5200.0 and r["hhi"]["yogun"] is True
    assert [a["id"] for a in r["alt_kategoriler"]] == [KAT_ALT]
    alt = admin_client.get(f"/api/yonetici/kategori/{KAT_ALT}").json()
    assert alt["harcama"]["tutar_try"] == 200.0 and alt["tedarikci"]["sayi"] == 1 and alt["hhi"]["deger"] == 10000.0
    assert "fiyat_egilimi" in r and "tasarruf" in r
    assert admin_client.get("/api/yonetici/kategori/999999").status_code == 404


def test_kategori_paneli_harcama_yok_veri_yok(admin_client, db_path):
    _seed(db_path, [(1, A, S1, "2025-03-10", None, None, [(P1, 1, 300)])])
    r = admin_client.get(f"/api/yonetici/kategori/{KAT_KOK}", params={"year": 2019}).json()
    assert r["status"] == "veri_yok" and r["harcama"]["tutar_try"] is None and r["hhi"]["deger"] is None


@pytest.mark.parametrize("anahtar", ["yonetici_birlestirme_pencere_gun", "yonetici_seri_onay_dakika",
                                     "yonetici_seri_onay_min_onay"])
def test_esikler_ayar_sisteminde(anahtar):
    from app.services.analytics import metrikler as M
    assert anahtar in M.AYARLAR


# ═══ 36-E2 (denetim düzeltmeleri) ══════════════════════════════════════════════════════════════════════════════════

def test_e2_kopya_gizli_ekrani_tasimaz(admin_client, db_path):
    """DENETIM-36E #1: kopya gizli ekranı (GIZLI_EKRANLAR) düşürür — Yönetici kopyası da, ekranı AÇIKÇA açılmış adlı
    profilin kopyası da. Gizli ekran yalnız açıkça açılırsa gelir (profil oluşturma gövdesi)."""
    yon = _yerlesik(admin_client, "yonetici")
    k = admin_client.post(f"/api/auth/profiller/{yon}/kopyala", json={"ad": "Ekip lideri"}).json()
    assert "yonetici" not in k["ekranlar"] and "raporlar" in k["ekranlar"]
    acik = _profil(admin_client, "Acik Mudur", None, ekranlar=["ozet", "yonetici"])
    assert "yonetici" in admin_client.get(f"/api/auth/profiller/{acik}").json()["ekranlar"]    # açıkça → gelir
    k2 = admin_client.post(f"/api/auth/profiller/{acik}/kopyala", json={}).json()
    assert k2["ekranlar"] == ["ozet"]
    c = sqlite3.connect(db_path)
    satir = c.execute("SELECT enabled FROM access_profile_screens WHERE profile_id IN (?, ?) AND screen_key='yonetici'",
                      (k["id"], k2["id"])).fetchall()
    c.close()
    assert satir == [(0,), (0,)]
    # kopyadaki kullanıcı ucu açamaz, katalogda da görmez
    _kullanici(admin_client, "lider", k["id"])
    lider = _istemci("lider")
    assert lider.get("/api/yonetici/birlestirme").status_code == 403
    assert "yonetici" not in [e["anahtar"] for e in lider.get("/api/auth/ekranlar").json()["ekranlar"]]


def test_e2_birlestirme_yil_siniri(admin_client, db_path):
    """DENETIM-36E #4: yıl süzgecinde grup yalnız dönemin siparişlerinden kurulur; ay = grubun ilk siparişinin dönem
    tarihi ayı (haftanın Pazartesi'si önceki yıla düşse de)."""
    _seed(db_path, [
        (1, A, S1, "2024-12-30", None, None, [(P1, 1, 100)]),    # Pazartesi, 2024
        (2, A, S1, "2025-01-02", None, None, [(P1, 1, 100)]),    # aynı takvim haftası, 2025
        (3, A, S2, "2025-01-01", None, None, [(P1, 1, 10)]),     # hafta Pazartesi'si 2024-12-30
        (4, A, S2, "2025-01-03", None, None, [(P1, 1, 10)]),
    ])
    r = admin_client.get("/api/yonetici/birlestirme", params={"year": 2025}).json()
    assert r["grup"] == 1 and [g["supplier_id"] for g in r["rows"]] == [S2]       # S1: 2025'te tek sipariş → grup yok
    assert [s["order_id"] for s in r["rows"][0]["siparisler"]] == [3, 4]
    assert [a["ay"] for a in r["aylik"]] == ["2025-01"]
    assert "2024-12" not in json.dumps(r["aylik"])
    r24 = admin_client.get("/api/yonetici/birlestirme", params={"year": 2024}).json()
    assert r24["grup"] == 0 and r24["aylik"] == []
    tum = admin_client.get("/api/yonetici/birlestirme").json()                    # süzgeçsiz: hafta bütün
    ay = {g["supplier_id"]: g for g in tum["rows"]}
    assert ay[S1]["siparis"] == 2 and {a["ay"]: a["grup"] for a in tum["aylik"]} == {"2024-12": 1, "2025-01": 1}


def test_e2_reddedilen_erisim_denetim_kaydina(admin_client, db_path):
    """Ekran kapısının `yonetici` uçlarında verdiği 403 mevcut denetim kaydına (`yonetici_goster_red`) düşer; 403
    gövdesi değişmez; başka ekranın 403'ü bu kayda düşmez."""
    _seed(db_path, [])
    _kullanici(admin_client, "izl", _yerlesik(admin_client, "izleyici"))
    izl = _istemci("izl")
    r = izl.get("/api/yonetici/birlestirme", params={"year": 2025})
    assert r.status_code == 403
    assert r.json() == {"detail": "Bu ekran profilinize açık değil", "ekran_kapali": True,
                        "gereken_ekranlar": ["yonetici"]}
    assert izl.get(f"/api/yonetici/pazarlik/{S1}").status_code == 403
    pid = _profil(admin_client, "Ekipsiz", None, ekranlar=["ozet"])
    _kullanici(admin_client, "ekipsiz", pid)
    assert _istemci("ekipsiz").get("/api/ekip/ozet").status_code == 403
    c = sqlite3.connect(db_path)
    rows = c.execute("SELECT username, target, ok, detail FROM audit_log WHERE action = 'yonetici_goster_red' "
                     "ORDER BY id").fetchall()
    basari = c.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'yonetici_goster'").fetchone()[0]
    c.close()
    assert [(u, t, ok) for u, t, ok, _d in rows] == [("izl", "birlestirme", 0), ("izl", "pazarlik", 0)]
    assert json.loads(rows[0][3])["year"] == 2025 and json.loads(rows[1][3])["supplier_id"] == S1
    assert basari == 0


def test_z5_yonetici_uclari_veri_tarihi(admin_client, db_path):
    """KAPI Z5-2: Yönetici uçları göreli tarih için `reference_date` taşır (Kişi deseni: ref_date_firma — firma
    kapsamına uyar, yıla uymaz); istemci Filtreli* tablolarına `refTarih` olarak geçer."""
    _seed(db_path, [(1, A, S1, "2025-03-10", _onay("O", "10.03.2025 10:00:00"), "T-1", [(P1, 2, 100)]),
                    (2, A, S1, "2025-04-10", _onay("O", "10.04.2025 10:00:00"), "T-2", [(P1, 1, 110)]),
                    (3, B, SB, "2025-06-20", None, None, [(PB, 1, 5)])])
    c = sqlite3.connect(db_path)
    a_tarih = c.execute(f"SELECT MAX(donem_tarihi) FROM purchase_orders WHERE company_id = {A}").fetchone()[0][:10]
    tum = c.execute("SELECT MAX(donem_tarihi) FROM purchase_orders").fetchone()[0][:10]
    c.close()
    assert a_tarih < tum
    uclar = ["/api/yonetici/birlestirme", "/api/yonetici/kural-disi", "/api/yonetici/seri-onay",
             f"/api/yonetici/pazarlik/{S1}", f"/api/yonetici/kategori/{KAT_KOK}"]
    for u in uclar:
        assert admin_client.get(u).json()["reference_date"] == tum, u
        for p in ({"company_id": A}, {"company_id": A, "year": 2019}):
            assert admin_client.get(u, params=p).json()["reference_date"] == a_tarih, (u, p)


# ── DOGRULAMA-60A Ş1 / Ş2: Yönetici ekranına bağlı Excel uçları da denetim kaydına (red + başarılı indirme) ─────────────
YONETICI_EXCEL = [("/api/export/yonetici.xlsx", "pano", {}),
                  (f"/api/export/yonetici/pazarlik/{S1}.xlsx", "pazarlik", {"supplier_id": S1}),
                  (f"/api/export/yonetici/kategori/{KAT_KOK}.xlsx", "kategori", {"category_id": KAT_KOK})]


def test_t60a3_excel_reddi_denetim_kaydina(admin_client, db_path):
    """Ş1 (KAPI kararı): Yönetici ekranı kapalı kullanıcının Yönetici Excel uçlarına isteği 403 (gövde ekran ucuyla
    aynı) VE `yonetici_goster_red` kaydına düşer (hedef `excel`, ayrıntıda kart + varlık + yıl); başka ekranın Excel
    reddi bu kayda düşmez; başarı kaydı yazılmaz."""
    _seed(db_path, [])
    _kullanici(admin_client, "izl", _yerlesik(admin_client, "izleyici"))
    izl = _istemci("izl")
    for url, _kart, _ek in YONETICI_EXCEL:
        r = izl.get(url, params={"year": 2025})
        assert r.status_code == 403, (url, r.status_code)
        j = r.json()
        assert (j["detail"], j["ekran_kapali"]) == ("Bu ekran profilinize açık değil", True), url
        assert "yonetici" in j["gereken_ekranlar"], (url, j)
    pid = _profil(admin_client, "Ozetsiz", None, ekranlar=["siparisler", "export.excel"])
    _kullanici(admin_client, "ozetsiz", pid)
    assert _istemci("ozetsiz").get("/api/export/ozet.xlsx").status_code == 403        # başka ekranın Excel reddi
    c = sqlite3.connect(db_path)
    rows = c.execute("SELECT username, target, ok, detail FROM audit_log WHERE action = 'yonetici_goster_red' "
                     "ORDER BY id").fetchall()
    basari = c.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'yonetici_goster'").fetchone()[0]
    c.close()
    assert [(u, t, ok) for u, t, ok, _d in rows] == [("izl", "excel", 0)] * 3
    for (_u, _t, _ok, d), (url, kart, ek) in zip(rows, YONETICI_EXCEL):
        d = json.loads(d)
        assert d["kart"] == kart and d["year"] == 2025 and "yonetici" in d["gereken_ekranlar"], (url, d)
        assert d["eksik_izinler"] == ["yonetici"], (url, d)          # DOGRULAMA-60A2 Ş2: eksik olan yalnız ekran
        assert all(d[k] == v for k, v in ek.items()), (url, d)
    assert basari == 0


def test_t60a3_excel_basarili_indirme_denetim_kaydina(admin_client, db_path):
    """Ş2: üç Yönetici Excel ucunun BAŞARILI indirmesi `yonetici_goster` kaydına düşer (hedef `excel`, ok=1, kart +
    varlık + süzgeç); `Y._denetle` silinirse bu test KIRMIZI."""
    _seed(db_path, [(1, A, S1, "2025-03-10", _onay("O", "10.03.2025 10:00:00"), "T-1", [(P1, 2, 100)])])
    for url, _kart, _ek in YONETICI_EXCEL:
        r = admin_client.get(url, params={"year": 2025, "company_id": A})
        assert r.status_code == 200, (url, r.text[:200])
    c = sqlite3.connect(db_path)
    rows = c.execute("SELECT username, target, ok, detail FROM audit_log WHERE action = 'yonetici_goster' "
                     "ORDER BY id").fetchall()
    red = c.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'yonetici_goster_red'").fetchone()[0]
    c.close()
    excel = [(u, t, ok, json.loads(d)) for u, t, ok, d in rows if t == "excel"]
    assert [(u, ok) for u, _t, ok, _d in excel] == [("admin", 1)] * 3, rows
    for (_u, _t, _ok, d), (url, kart, ek) in zip(excel, YONETICI_EXCEL):
        assert d["kart"] == kart and d["year"] == 2025 and d["company_id"] == A, (url, d)
        assert all(d[k] == v for k, v in ek.items()), (url, d)
    assert red == 0


def test_t60a4_excel_reddi_eksik_izin_kayitta(admin_client, db_path):
    """DOGRULAMA-60A2 Ş2: Yönetici ekranı AÇIK ama Excel izni KAPALI kullanıcının reddi kayıtta `eksik_izinler =
    ["export.excel"]` (gereken_ekranlar hangisinin eksik olduğunu söylemez); ekran ucu açık kalır."""
    _seed(db_path, [])
    mudur = _yonetici_profili(admin_client, "excelsiz", ekranlar=("yonetici",))
    assert mudur.get("/api/yonetici/birlestirme").status_code == 200
    for url, _kart, _ek in YONETICI_EXCEL:
        r = mudur.get(url)
        assert r.status_code == 403 and r.json()["ekran_kapali"] is True, (url, r.status_code)
    c = sqlite3.connect(db_path)
    rows = c.execute("SELECT target, ok, detail FROM audit_log WHERE action = 'yonetici_goster_red' ORDER BY id").fetchall()
    c.close()
    assert [(t, ok) for t, ok, _d in rows] == [("excel", 0)] * 3
    for (_t, _ok, d), (url, kart, _ek) in zip(rows, YONETICI_EXCEL):
        d = json.loads(d)
        assert d["kart"] == kart and d["eksik_izinler"] == ["export.excel"], (url, d)
