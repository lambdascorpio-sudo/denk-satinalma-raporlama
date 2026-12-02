"""Tur 48-R — yeni hazır rapor konuları: Açık siparişler · Teslim durumları · Fatura fiyat sapması · Sipariş alışkanlığı.

  K  katalog: "Açık siparişler" ve "Sipariş alışkanlığı" konuları, yeni raporlar doğru konuda
  E  her yeni raporun TABLO hücreleri kaynak ucun satırlarıyla aynı (sayılar test_hazir_raporlar E testinde)
  T  kırılım satırlarının toplamı Açık siparişler özetinin kuyruk sayacına eşit (tek tanım)
  Y  yetki: Açık siparişler ekranı kapalı → açık/fatura sapması raporları YOK + 403; satınalmacı kırılımı ekip.kisi
  A  sipariş alışkanlığı ucu: medyan aralık, beklenen sonraki, en sık gün/ay; az veri = null (0 değil); iptal hariç
  D  teslim durumu ucu: tam / eksik / fazla / gelmedi / sürüyor sınıfları; payda 0 → null
  F  firma kapsamı dışından değer sızmaz
Veriler uydurma; firma/tedarikçi/kişi adları gerçek değildir."""
import sqlite3

import pytest

from app import yetki_profili as YP
from app.services import hazir_raporlar as H
from app.services.analytics import icgoru as I
from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil

A, B = 1, 2
GIZLI = "GIZLIB"
VERI = list(YP.VERI_EKRANLARI) + [YP.SATINALMACI_ADI]   # Tur 53-P5: satınalmacı adı açık (açık liste = bugünkü davranış)

TOHUM = f"""
INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Firma A'), ({B}, 'B02', '{GIZLI}-FIRMA');
INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (1, 'Ted Bir', '1001', 'T1'), (2, 'Ted Iki', '1002', 'T2'),
    (9, '{GIZLI}-TED', '9999', 'TB');
INSERT INTO products(id, code, name, unit) VALUES (1, 'U-1', 'Urun Bir', 'AD'), (2, 'U-2', 'Urun Iki', 'KG'),
    (9, '{GIZLI}-U', '{GIZLI}-URUN', 'AD');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source, buyer) VALUES
    (1, 'S-1', {A}, 1, '2025-01-06', '2025-01-06', 'PO001', 'TRY', 1.0, 'SA', 'Alici Bir'),
    (2, 'S-2', {A}, 1, '2025-01-20', '2025-01-20', 'PO001', 'TRY', 1.0, 'SA', 'Alici Bir'),
    (3, 'S-3', {A}, 1, '2025-02-07', '2025-02-07', 'PO001', 'TRY', 1.0, 'SA', 'Alici Iki'),
    (4, 'S-4', {A}, 2, '2025-02-10', '2025-02-10', 'PO001', 'EUR', 30.0, 'SA', 'Alici Iki'),
    (5, 'S-5', {A}, 2, '2025-06-30', '2025-06-30', 'PO001', 'TRY', 1.0, 'SA', NULL),
    (9, '{GIZLI}-S9', {B}, 9, '2025-01-11', '2025-01-11', 'PO001', 'TRY', 1.0, 'SA', '{GIZLI}-ALICI');
INSERT INTO order_items(id, order_id, product_id, quantity, received_qty, unit, unit_price, amount_excl_tax,
    delivery_status, stock_entry_date, promised_date, invoice_status, invoice_unit_price, invoice_no, invoice_date,
    line_status) VALUES
    (11, 1, 1, 10, 10,   'AD', 100.0, 1000.0, 'OK',     '2025-01-15', '2025-01-20', 'OK',  120.0, 'F-1, F-2', '2025-01-18', NULL),
    (12, 2, 1, 20, 10,   'AD', 100.0, 2000.0, 'Kısmen', '2025-01-25', '2025-01-30', 'Hiç', NULL,  NULL,       NULL,         'kapandi'),
    (13, 3, 1, 30, NULL, 'AD', 100.0, 3000.0, NULL,     NULL,         '2025-03-01', NULL,  NULL,  NULL,       NULL,         NULL),
    (14, 4, 2, 5,  8,    'KG', 20.0,  100.0,  'Fazla',  '2025-02-20', '2025-02-15', 'OK',  2000.0, 'F-9',    '2025-02-21', NULL),
    (15, 5, 2, 4,  1,    'KG', 50.0,  200.0,  'Kısmen', '2025-06-30', '2025-07-05', 'Hiç', NULL,  NULL,       NULL,         NULL),
    (16, 5, 1, 2,  NULL, 'AD', 100.0, 200.0,  NULL,     NULL,         '2025-06-01', NULL,  NULL,  NULL,       NULL,         'iptal'),
    (91, 9, 9, 7,  0,    'AD', 777777.0, 5444439.0, 'Kısmen', NULL,   '2025-01-20', 'Hiç', NULL,  NULL,       NULL,         NULL);
"""
YENI = {"acik": ["acik-tedarikci", "acik-firma", "acik-satinalmaci", "acik-gecikme", "acik-yaklasan"],
        "aliskanlik": ["siparis-aliskanligi", "siparis-aliskanligi-tedarikci"],
        "teslim": ["teslim-durumu", "teslim-durumu-ay"], "fatura": ["fatura-fiyat-sapmasi"]}


@pytest.fixture
def veri(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript(TOHUM)
    c.commit()
    c.close()
    I.onbellek_temizle()
    return admin_client


def _kul(admin, ad, ekranlar, firmalar=None):
    pid = _profil(admin, f"P {ad}", firmalar, ekranlar=list(ekranlar))
    _kullanici(admin, ad, pid)
    return _istemci(ad)


def _katalog(c):
    r = c.get("/api/raporlar/katalog")
    assert r.status_code == 200, r.text
    return {k["anahtar"]: [x["id"] for x in k["raporlar"]] for k in r.json()["konular"]}


def _get(c, yol, **p):
    r = c.get(yol, params=p)
    assert r.status_code == 200, (yol, r.text)
    return r.json()


def _rapor(c, rid, **p):
    return _get(c, f"/api/raporlar/hazir/{rid}", **p)


# ═══ K — katalog ═══════════════════════════════════════════════════════════════════════════════════════════════

def test_k_yeni_konular_ve_raporlar_dogru_konuda(veri):
    kat = _katalog(veri)
    konular = list(kat)
    assert konular.index("urun") < konular.index("aliskanlik") < konular.index("teklif")
    assert konular.index("onay") < konular.index("acik") < konular.index("teslim")
    for konu, ids in YENI.items():
        assert set(ids) <= set(kat[konu]), (konu, kat[konu])
    adlar = {k["anahtar"]: k["ad"] for k in veri.get("/api/raporlar/katalog").json()["konular"]}
    assert adlar["acik"] == "Açık siparişler" and adlar["aliskanlik"] == "Sipariş alışkanlığı"


# ═══ T — kırılım toplamı = özet sayacı ════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("kapsam", [{}, {"year": 2025, "company_id": A}])
@pytest.mark.parametrize("kirilim", ["firma", "tedarikci", "satinalmaci"])
def test_t_kirilim_toplami_ozet_sayacina_esit(veri, kirilim, kapsam):
    oz = _get(veri, "/api/acik-siparisler/", **kapsam)["kuyruklar"]
    kr = _get(veri, "/api/acik-siparisler/kirilim", kirilim=kirilim, **kapsam)
    sat, top = kr["satirlar"], kr["toplam"]
    beklenen = {"gecikmis_kalem": oz["gecikmis"]["sayi"], "gelecek_kalem": oz["gelecek"]["sayi"],
                "faturasiz_kalem": oz["fatura"]["alt"]["faturasiz"]["sayi"],
                "fiyat_kalem": oz["fatura"]["alt"]["fiyat"]["sayi"], "baglanti_kalem": oz["baglanti"]["ayrik_kalem"]}
    for alan, v in beklenen.items():
        assert top[alan] == v == sum(s[alan] for s in sat), (alan, top[alan], v)
    assert top["gecikmis_try"] == oz["gecikmis"]["tutar_try"]
    assert top["fiyat_net_try"] == oz["fatura"]["alt"]["fiyat"]["tutar_try"]
    assert sum(s[b] for s in sat for b in ("g_1_7", "g_8_30", "g_31_90", "g_90_ustu")) == top["gecikmis_kalem"]
    # tohum doğrulaması: kırılım körlemesine geçmesin
    assert top["gecikmis_kalem"] >= 1 and top["fiyat_kalem"] == 1 and top["gelecek_kalem"] == 1


def test_t_firma_a_gecikme_bandi_ve_satinalmaci_bos_satiri(veri):
    kr = _get(veri, "/api/acik-siparisler/kirilim", kirilim="tedarikci", year=2025, company_id=A)
    ted = {s["ad"]: s for s in kr["satirlar"]}
    assert ted["Ted Bir"]["gecikmis_kalem"] == 1 and ted["Ted Bir"]["g_90_ustu"] == 1     # termin 01.03 → 121 gün
    assert ted["Ted Bir"]["en_uzun_gecikme"] == 121 and ted["Ted Bir"]["gecikmis_try"] == 3000.0
    assert ted["Ted Iki"]["gecikmis_kalem"] == 0 and ted["Ted Iki"]["gelecek_kalem"] == 1
    sat = {s["ad"] for s in _get(veri, "/api/acik-siparisler/kirilim", kirilim="satinalmaci", company_id=A)["satirlar"]}
    assert "(satınalmacı yok)" in sat                              # S-5 satınalmacısız: ayrı satır, kaybolmaz


def test_t_termin_yoksa_kuyruk_null_sifir_degil(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript(TOHUM.replace("'2025-01-20', 'OK'", "NULL, 'OK'"))
    c.execute("UPDATE order_items SET promised_date = NULL")
    c.commit()
    c.close()
    kr = _get(admin_client, "/api/acik-siparisler/kirilim", kirilim="tedarikci")
    assert kr["durumlar"]["gecikmis"] and kr["toplam"]["gecikmis_kalem"] is None
    assert all(s["gecikmis_kalem"] is None and s["gelecek_kalem"] is None for s in kr["satirlar"])
    assert kr["toplam"]["fiyat_kalem"] == 1                         # fatura kuyruğu yine hesaplanır


# ═══ E — tablo hücreleri = uç satırları ═══════════════════════════════════════════════════════════════════════

def _yanittaki_sutunlar(rapor_id, b):
    """Rapor tanımının yanıta giren sütunları: kapılı sütun (Tesis) kapı kapalıyken `H.calistir`da süzülür. Kapısız sütun
    burada düşmez: yanıtta yoksa `_hucreler` KeyError ile kırmızı kalır."""
    yanit = {c["anahtar"] for c in b["tablo"]["sutunlar"]}
    return [c for c in H.RAPOR[rapor_id].tablo.sutunlar if not c.kapili or c.anahtar in yanit]


def _hucreler(rapor_id, b, ham_satirlar):
    etk = H._etiketler()
    for x, s in zip(ham_satirlar, b["tablo"]["satirlar"]):
        for c in _yanittaki_sutunlar(rapor_id, b):
            v = H.al(x, c.yol)
            if c.etiket and isinstance(v, str):
                v = etk[c.etiket].get(v, v)
            assert s[c.anahtar] == v, (rapor_id, c.anahtar, s[c.anahtar], v)


@pytest.mark.parametrize("rid,uc,p,yol", [
    ("acik-tedarikci", "/api/acik-siparisler/kirilim", {"kirilim": "tedarikci"}, ("satirlar",)),
    ("acik-firma", "/api/acik-siparisler/kirilim", {"kirilim": "firma"}, ("satirlar",)),
    ("acik-yaklasan", "/api/acik-siparisler/liste", {"kuyruk": "gelecek", "limit": 50, "offset": 0}, ("satirlar",)),
    ("fatura-fiyat-sapmasi", "/api/acik-siparisler/liste", {"kuyruk": "fatura", "alt": "fiyat", "limit": 50,
                                                             "offset": 0}, ("satirlar",)),
    ("teslim-durumu", "/api/analytics/teslim-durumu", {}, ("tedarikci",)),
    ("teslim-durumu-ay", "/api/analytics/teslim-durumu", {}, ("aylik",)),
    ("siparis-aliskanligi", "/api/analytics/siparis-aliskanligi", {"kirilim": "urun", "limit": 50}, ("satirlar",)),
    ("siparis-aliskanligi-tedarikci", "/api/analytics/siparis-aliskanligi", {"kirilim": "urun_tedarikci", "limit": 50},
     ("satirlar",)),
])
@pytest.mark.parametrize("kapsam", [{}, {"year": 2025, "company_id": A}])
def test_e_tablo_hucreleri_uc_satirlariyla_ayni(veri, rid, uc, p, yol, kapsam):
    b = _rapor(veri, rid, **kapsam)
    ham = H.al(_get(veri, uc, **p, **kapsam), H.Y(*yol))
    assert ham, (rid, "tohum boş — eşitlik körlemesine geçmesin")
    assert len(b["tablo"]["satirlar"]) == len(ham)
    _hucreler(rid, b, ham)


def test_e_gecikme_raporu_yalniz_gecikmesi_olan_tedarikciler(veri):
    b = _rapor(veri, "acik-gecikme", year=2025, company_id=A)
    ham = [x for x in _get(veri, "/api/acik-siparisler/kirilim", kirilim="tedarikci", year=2025,
                           company_id=A)["satirlar"] if x["gecikmis_kalem"]]
    assert [s["tedarikci"] for s in b["tablo"]["satirlar"]] == [x["ad"] for x in ham] == ["Ted Bir"]
    s = {x["anahtar"]: x["deger"] for x in b["sayilar"]}
    assert s["gecikmis"] == 1 and s["doksan"] == 1 and s["en_uzun"] == 121 and s["ort"] == 121.0


def test_e_fatura_fiyat_sapmasi_sutun_sirasi_fatura_no_ve_supheli_ayri(veri):
    b = _rapor(veri, "fatura-fiyat-sapmasi", year=2025, company_id=A)
    assert [c["baslik"] for c in b["tablo"]["sutunlar"]] == [
        "Sipariş no", "Sipariş tarihi", "Fatura no", "Fatura tarihi", "Tedarikçi", "Ürün", "Sipariş br", "Fatura br",
        "PB", "Fatura PB", "KDV", "Kur", "Fiyat sınıfı", "Fark TL",     # Tur 48-L: Fatura PB + KDV
        # Tur 90-B: fatura günü kuru + ayrılan kur farkı YENİ sütun (fiyat farkına girmez) — Fark TL'den sonra eklenir;
        # fatura no ve şüpheli ayrı sözleşmesi aşağıda aynen korunur
        "Fatura kuru", "Kur farkı TL"]
    liste = _get(veri, "/api/acik-siparisler/liste", kuyruk="fatura", alt="fiyat", year=2025, company_id=A)
    sat = b["tablo"]["satirlar"]
    assert [x["fatura_no"] for x in sat] == [x["invoice_no"] for x in liste["satirlar"]] == ["F-1, F-2"]
    assert sat[0]["fark"] == 200.0 and sat[0]["kur"] == 1.0 and sat[0]["sinif"] == "Aynı PB"
    s = {x["anahtar"]: x["deger"] for x in b["sayilar"]}
    assert s["kalem"] == 1 and s["net"] == 200.0 and s["supheli"] == 1      # şüpheli (oran 100) ayrı, listede yok
    assert all(x["siparis"] != "S-4" for x in sat)


# ═══ Y — yetki ════════════════════════════════════════════════════════════════════════════════════════════════

def test_y_acik_siparisler_kapali_rapor_ve_konu_yok(veri):
    ekranlar = [e for e in VERI if e != "acik_siparisler"] + ["ekip.kisi"]
    c = _kul(veri, "u_aciksiz", ekranlar)
    kat = _katalog(c)
    assert "acik" not in kat
    assert "fatura-fiyat-sapmasi" not in kat.get("fatura", [])
    assert {"teslim-durumu", "siparis-aliskanligi"} <= {x for ids in kat.values() for x in ids}
    for rid in YENI["acik"] + ["fatura-fiyat-sapmasi"]:
        r = c.get(f"/api/raporlar/hazir/{rid}")
        assert r.status_code == 403 and r.json().get("ekran_kapali") is True, (rid, r.text)
        assert "acik_siparisler" in r.json()["gereken_ekranlar"]
    assert c.get("/api/acik-siparisler/kirilim").status_code == 403


def test_y_satinalmaci_kirilimi_kisi_izni_ister(veri):
    izinsiz = _kul(veri, "u_kisisiz", VERI)
    assert "acik-satinalmaci" not in _katalog(izinsiz)["acik"]
    assert izinsiz.get("/api/raporlar/hazir/acik-satinalmaci").status_code == 403
    r = izinsiz.get("/api/acik-siparisler/kirilim", params={"kirilim": "satinalmaci"})
    assert r.status_code == 403 and "Kişi" in r.json()["detail"]
    assert izinsiz.get("/api/acik-siparisler/kirilim", params={"kirilim": "tedarikci"}).status_code == 200
    izinli = _kul(veri, "u_kisili", VERI + ["ekip.kisi"])
    assert "acik-satinalmaci" in _katalog(izinli)["acik"]
    assert izinli.get("/api/raporlar/hazir/acik-satinalmaci").status_code == 200


def test_y_aliskanlik_ucu_parcali_alim_kapisini_ister(veri):
    # Tur 48-S (KAPI B1): ürün + tedarikçi adı döndürür → parcali-alim ile aynı kapı; yalnız Raporlar yetmez
    assert YP.ESLEME["GET /api/analytics/siparis-aliskanligi"] == YP.ESLEME["GET /api/analytics/parcali-alim"]
    c = _kul(veri, "u_oarsiz", [e for e in VERI if e not in ("ozet", "analizler", "risk")])
    r = c.get("/api/analytics/siparis-aliskanligi")
    assert r.status_code == 403 and r.json().get("ekran_kapali") is True


def test_y_gecersiz_kirilim_400(veri):
    assert veri.get("/api/acik-siparisler/kirilim", params={"kirilim": "urun"}).status_code == 400
    assert veri.get("/api/analytics/siparis-aliskanligi", params={"kirilim": "firma"}).status_code == 400
    assert veri.get("/api/analytics/siparis-aliskanligi", params={"limit": 0}).status_code == 400


# ═══ A — sipariş alışkanlığı ══════════════════════════════════════════════════════════════════════════════════

def test_a_medyan_aralik_beklenen_sonraki_en_sik_gun_ay(veri):
    d = _get(veri, "/api/analytics/siparis-aliskanligi", year=2025, company_id=A)
    u1 = next(x for x in d["satirlar"] if x["product_id"] == 1)
    # S-1 06.01 (Pzt), S-2 20.01 (Pzt), S-3 07.02 (Cum); S-5'teki iptal kalem girmez → aralıklar 14, 18 → medyan 16
    assert u1["siparis"] == 3 and u1["siparis_gunu"] == 3 and u1["birim"] == "AD"
    assert u1["aralik_medyan_gun"] == 16.0 and u1["beklenen_sonraki"] == "2025-02-23"
    assert u1["son_siparis"] == "2025-02-07" and u1["ilk_siparis"] == "2025-01-06"
    assert (u1["miktar_ort"], u1["miktar_medyan"]) == (20.0, 20.0)
    assert (u1["en_sik_gun"], u1["en_sik_gun_pct"], u1["en_sik_ay"], u1["en_sik_ay_pct"]) == \
        ("Pazartesi", 66.7, "Ocak", 66.7)
    assert u1["veri_yeterli"] is True and u1["neden"] is None


def test_a_az_veri_null_ve_neden_sifir_degil(veri):
    d = _get(veri, "/api/analytics/siparis-aliskanligi", year=2025, company_id=A)
    u2 = next(x for x in d["satirlar"] if x["product_id"] == 2)
    assert u2["siparis"] == 2 and u2["veri_yeterli"] is False
    for alan in ("aralik_medyan_gun", "beklenen_sonraki", "en_sik_gun", "en_sik_ay"):
        assert u2[alan] is None, alan
    assert "veri yok" in u2["neden"] and u2["son_siparis"] == "2025-06-30" and u2["miktar_ort"] == 4.5
    assert d["ozet"] == {"grup": 2, "veri_yeterli_grup": 1, "az_veri_grup": 1, "urun": 2, "siparis": 5,
                         "aralik_medyan_gun": 16.0}
    b = _rapor(veri, "siparis-aliskanligi", year=2025, company_id=A)
    s = {x["anahtar"]: x for x in b["sayilar"]}
    assert s["az"]["deger"] == 1 and s["aralik"]["deger"] == 16.0


def test_a_urun_tedarikci_kirilimi_ve_bos_kapsam(veri):
    d = _get(veri, "/api/analytics/siparis-aliskanligi", kirilim="urun_tedarikci", company_id=A)
    assert {(x["product_id"], x["supplier_id"]) for x in d["satirlar"]} == {(1, 1), (2, 2)}
    bos = _get(veri, "/api/analytics/siparis-aliskanligi", year=2031)
    assert bos["satirlar"] == [] and bos["ozet"]["aralik_medyan_gun"] is None
    b = _rapor(veri, "siparis-aliskanligi", year=2031)
    assert next(x for x in b["sayilar"] if x["anahtar"] == "aralik")["deger"] is None


def test_a_aralik_tarih_araligini_uygular(veri):
    d = _get(veri, "/api/analytics/siparis-aliskanligi", bas="2025-01-01", bit="2025-01-31", company_id=A)
    u1 = next(x for x in d["satirlar"] if x["product_id"] == 1)
    assert u1["siparis"] == 2 and u1["aralik_medyan_gun"] is None
    assert H.RAPOR["siparis-aliskanligi"].aralikli()


# ═══ D — teslim durumu ════════════════════════════════════════════════════════════════════════════════════════

def test_d_teslim_siniflari_tek_tanim(veri):
    d = _get(veri, "/api/analytics/teslim-durumu", year=2025, company_id=A)
    o = d["ozet"]
    # 11 tam · 12 eksik (kapandı, 10/20) · 13 hiç gelmedi · 14 fazla (8/5) · 15 sürüyor (Kısmen) · 16 iptal hariç
    assert (o["tam"], o["eksik"], o["fazla"], o["teslim_edilmedi"], o["suruyor"], o["siniflanmaz"]) == (1, 1, 1, 1, 1, 0)
    assert o["kalem"] == 5 and o["tamamlanan"] == 3 and o["tam_pct"] == 33.3
    assert d["dayanak"]["iptal_kalem"] == 1
    ay = {x["ay"]: x for x in d["aylik"]}
    assert (ay["2025-01"]["tam"], ay["2025-01"]["eksik"], ay["2025-02"]["fazla"], ay["2025-06"]["suruyor"]) == (1, 1, 1, 1)
    assert ay["2025-06"]["tam_pct"] is None                        # teslimi tamamlanan yok → null, 0 değil
    assert sum(x["kalem"] for x in d["tedarikci"]) == sum(x["kalem"] for x in d["aylik"]) == o["kalem"]


def test_d_tolerans_ayardan(veri):
    r = veri.put("/api/settings/miktar_toleransi_yuzde", json={"value": "70"})
    assert r.status_code == 200, r.text
    I.onbellek_temizle()
    o = _get(veri, "/api/analytics/teslim-durumu", year=2025, company_id=A)["ozet"]
    assert (o["tam"], o["eksik"], o["fazla"]) == (3, 0, 0)          # %50 ve %60 sapma %70 toleransta tam


# ═══ F — firma kapsamı ════════════════════════════════════════════════════════════════════════════════════════

def test_f_firma_kapsami_disindan_sizmaz(veri):
    c = _kul(veri, "u_firmaA", VERI + ["ekip.kisi", "export.excel"], firmalar=[A])
    for ids in YENI.values():
        for rid in ids:
            r = c.get(f"/api/raporlar/hazir/{rid}")
            assert r.status_code == 200, (rid, r.text)
            assert GIZLI not in r.text and "777777" not in r.text, rid
            x = c.get(f"/api/raporlar/hazir/{rid}.xlsx")
            assert x.status_code == 200 and GIZLI.encode() not in x.content, rid
    for k in ("firma", "tedarikci", "satinalmaci"):
        assert GIZLI not in c.get("/api/acik-siparisler/kirilim", params={"kirilim": k}).text
