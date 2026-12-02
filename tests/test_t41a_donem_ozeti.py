"""Tur 41 A — Dönem satınalma özeti (kullanıcının Q3 / PO001 raporu): seçilen HARİÇ diğer teklif ortalaması, ortalamaya göre
tasarruf (eksi olabilir), vade (sipariş vs diğer teklifler), ilk N, evrak tipi süzgeci, olası bağ ayrı, birim karışık →
boş + neden, malzeme/hizmet kapısı, kişi kırılımı (ekip.kisi), hazır rapor = uç; rapor motoru teklif ölçüleri.
Veriler uydurma."""
import json
import sqlite3

import pytest

from app.services.analytics import donem_ozeti as DO
from app.services.analytics import icgoru as I
from tests.test_hazir_raporlar import VERI, _kul

Q3 = {"bas": "2025-07-01", "bit": "2025-09-30", "f": "evrak_tipi:PO001"}

TOHUM = """
INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Firma A');
INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (1, 'Ted Bir', '1001', 'T1'), (2, 'Ted Iki', '1002', 'T2'),
    (3, 'Ted Uc', '1003', 'T3'), (4, 'Ted Dort', '1004', 'T4'), (5, 'Ted Bes', '1005', 'T5'), (6, 'Ted Alti', '1006', 'T6');
INSERT INTO product_categories(id, name, parent_id) VALUES (1, 'Hammadde', NULL), (2, 'Hizmetler', NULL),
    (3, 'Bakim', 2), (4, '*', NULL);
INSERT INTO products(id, code, name, unit, category_id) VALUES (1, 'X-1', 'Urun X', 'AD', 1),
    (2, 'Y-1', 'Urun Y', 'AD', 2), (3, 'Z-1', 'Urun Z', 'AD', NULL), (4, 'W-1', 'Urun W', 'AD', 3),
    (5, 'V-1', 'Urun V', 'AD', 1), (6, 'K-1', 'Urun K', 'AD', 4);
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source, internal_req_no, buyer, payment_terms) VALUES
    (1, 'S-1', 1, 1, '2025-07-10', '2025-07-10', 'PO001', 'TRY', 1.0, 'SA', 'T1', 'Alici Bir', '60 GÜN'),
    (2, 'S-2', 1, 2, '2025-07-15', '2025-07-15', 'PO001', 'TRY', 1.0, 'SA', NULL, 'Alici Bir', 'PEŞİN'),
    (3, 'S-3', 1, 1, '2025-08-01', '2025-08-01', 'PO001', 'TRY', 1.0, 'SA', 'T3', 'Alici Iki', '30 Gün'),
    (4, 'S-4', 1, 4, '2025-08-05', '2025-08-05', 'PO001', 'TRY', 1.0, 'SA', 'T4', 'Alici Iki', '45 GÜN'),
    (5, 'S-5', 1, 1, '2025-08-10', '2025-08-10', 'PO001', 'TRY', 1.0, 'SA', NULL, 'Alici Bir', '30 GÜN'),
    (6, 'S-6', 1, 3, '2025-09-01', '2025-09-01', 'PO001', 'TRY', 1.0, 'SA', 'T6', NULL, '30 GÜN'),
    (7, 'S-7', 1, 1, '2025-09-05', '2025-09-05', 'PO002', 'TRY', 1.0, 'SA', 'T1', 'Alici Bir', '60 GÜN'),
    (8, 'S-8', 1, 1, '2025-05-05', '2025-05-05', 'PO001', 'TRY', 1.0, 'SA', NULL, 'Alici Bir', '60 GÜN');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status, extra) VALUES
    (1, 1, 10, 'AD', 100.0, 1000.0, NULL, '{"tur": "Malzeme"}'),
    (1, 1, 1000, 'AD', 1.0, 1000.0, 'iptal', '{"tur": "Hizmet"}'),
    (2, 2, 5, 'AD', 20.0, 100.0, NULL, NULL),
    (3, 3, 2, 'AD', 50.0, 100.0, NULL, NULL),
    (4, 4, 3, 'AD', 70.0, 210.0, NULL, '{"tur": "Malzeme"}'),
    (5, 5, 4, 'AD', 10.0, 40.0, NULL, NULL),
    (5, 5, 2, 'KG', 30.0, 60.0, NULL, NULL),
    (6, 6, 1, 'AD', 200.0, 200.0, NULL, '{"tur": "Hizmet"}'),
    (7, 1, 100, 'AD', 100.0, 10000.0, NULL, NULL),
    (8, 1, 1, 'AD', 100.0, 100.0, NULL, NULL);
INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency,
    quote_date, odeme_kosulu) VALUES
    ('R1', 'T1', 1, 1, 1, 100.0, 1, 'AD', 'TRY', '2025-07-01', '60 GÜN'),
    ('R1', 'T1', 2, 1, 1, 90.0, 1, 'AD', 'TRY', '2025-07-01', '30 GÜN'),
    ('R1', 'T1', 2, 1, 1, 92.0, 1, 'AD', 'TRY', '2025-07-02', '90 GÜN'),
    ('R1', 'T1', 3, 1, 1, 120.0, 1, 'AD', 'TRY', '2025-07-01', 'PEŞİN'),
    ('RY', 'TY', 3, 1, 2, 18.0, 1, 'AD', 'TRY', '2025-07-10', '30 GÜN'),
    ('R3', 'T3', 1, 1, 3, 50.0, 1, 'AD', 'TRY', '2025-07-20', '30 GÜN'),
    ('R3', 'T3', 2, 1, 3, 40.0, 1, 'AD', 'TRY', '2025-07-20', '60 GÜN'),
    ('R4', 'T4', 5, 1, 4, 70.0, 1, 'AD', 'TRY', '2025-07-25', NULL),
    ('R4', 'T4', 6, 1, 4, 80.0, 1, 'AD', 'TRY', '2025-07-25', '30 GÜN'),
    ('R6', 'T6', 4, 1, 6, 200.0, 1, 'AD', 'TRY', '2025-08-20', '30 GÜN'),
    ('R6', 'T6', 5, 1, 6, 200.0, 1, 'AD', 'TRY', '2025-08-20', '30 GÜN');
"""


@pytest.fixture
def c(admin_client, db_path):
    k = sqlite3.connect(db_path)
    k.executescript(TOHUM)
    # Tur 42 L1: bu dosya önceki teklif referansını SINAMAZ (detektörü tests/test_t42l1_onceki_teklif.py) — fikstürün
    # talepsiz kalemleri pencere (olası) yolunda kalsın diye önceki teklif penceresi 0 gün (yalnız aynı gün)
    k.execute("INSERT INTO settings(key, value) VALUES ('onceki_teklif_gun', '0')")
    k.commit()
    k.close()
    I.onbellek_temizle()
    return admin_client


def _oz(c, **p):
    r = c.get("/api/quotes/donem-ozeti", params={k: v for k, v in {**Q3, **p}.items() if v is not None})
    assert r.status_code == 200, r.text
    return r.json()


def _urun(b, kod):
    return next(u for u in b["urunler"] if u["product_code"] == kod)


def test_diger_teklif_secilen_haric_tedarikci_basina_en_iyi_ve_tasarruf(c):
    b = _oz(c)
    x = _urun(b, "X-1")
    # seçilen (Ted Bir 100) hariç: Ted Iki en iyi 90 (92'lik tekrar sayılmaz), Ted Uc 120 → ort. 105
    assert x["diger_fiyat"] == 105 and x["ort_birim_fiyat"] == 100 and x["miktar"] == 10 and x["birim"] == "AD"
    assert x["ort_tasarruf_try"] == 50                       # (105 − 100) × 10
    assert x["bizim_vade"] == 60 and x["teklif_vade"] == 15  # diğerleri: 30 gün (Ted Iki en iyi) ve peşin 0
    assert x["kalem"] == 1                                   # iptal kalem ve PO002 siparişi girmez


def test_eksi_tasarruf_oldugu_gibi_ve_fiyat_ortusmesiyle_secilen(c, db_path):
    b = _oz(c)
    z = _urun(b, "Z-1")
    assert z["diger_fiyat"] == 40 and z["ort_tasarruf_try"] == -20     # diğerinden pahalı aldık: eksi kalır
    # Tur 42 KAPI (fiyat parmak izi): sipariş tedarikçisi (Ted Dort) teklif verenlerde kimlik/VKN ile yok; talepteki tek
    # kalemde sipariş fiyatını (70) yalnız Ted Bes tutar → kazananın teklifi (farklı kayıt, güven düşük), o hariç: 80
    w = _urun(b, "W-1")
    assert w["diger_fiyat"] == 80 and w["ort_tasarruf_try"] == 30 and w["teklif_vade"] == 30
    assert w["kazanan_teklif_vermemis_kalem"] == 0 and DO.KAZANAN_TEKLIF_VERMEMIS not in w["neden"]
    assert DO.PARMAK_IZI.format("Ted Bes", DO.GUVEN_ADI["dusuk"]) in w["neden"]
    # fiyat örtüşmesi yalnız kazanan BİLİNMİYORSA (siparişte tedarikçi yok): 70 yalnız Ted Bes ile örtüşür → o hariç
    _ek(db_path, "UPDATE purchase_orders SET supplier_id = NULL WHERE id = 4;")
    w = _urun(_oz(c), "W-1")
    assert w["diger_fiyat"] == 80 and w["ort_tasarruf_try"] == 30 and w["teklif_vade"] == 30


def test_secilen_belirsizse_ortalama_yok_ve_sayilir(c, db_path):
    _ek(db_path, "UPDATE purchase_orders SET supplier_id = NULL WHERE id = 6;")   # Tur 42: belirsiz yalnız kazanan bilinmezken
    b = _oz(c)
    k = _urun(b, "K-1")       # 200 fiyatı iki tedarikçiyle örtüşüyor → kazanan bilinmez
    assert k["diger_fiyat"] is None and k["ort_tasarruf_try"] is None
    assert b["dayanak"]["secilen_belirsiz"] == 1


def test_olasi_bag_ayri_sayilir_hesaba_girmez(c):
    b = _oz(c)
    y = _urun(b, "Y-1")       # talep bağı yok, yalnız pencerede teklif → olası
    assert y["olasi_kalem"] == 1 and y["diger_fiyat"] is None and y["ort_tasarruf_try"] is None
    assert b["dayanak"]["olasi_bag_kalem"] == 1 and b["dayanak"]["teklif_kesin_kalem"] == 4


def test_toplam_tasarruf_ilk_n_ve_para_birimi_basina(c):
    b = _oz(c)
    assert [u["product_code"] for u in b["urunler"]] == ["X-1", "W-1", "K-1", "Y-1", "Z-1", "V-1"]
    # Tur 42 KAPI fiyat parmak izi: W'de Ted Bes kazananın teklifi (+30); K'de iki firma tutar → belirsiz (hesap yok)
    # Tur 42 M42 (KAPI 3): W'nin parmak izi TEK ortak kalem (güven düşük) → satırda +30, başlık toplamına GİRMEZ (ayrı)
    assert b["tasarruf_ilk_n"]["tl"] == 30 and b["tasarruf_ilk_n"]["kalem"] == 2
    assert b["tasarruf_ilk_n"]["para_birimleri"] == [{"para_birimi": "TL", "tutar": 30.0, "kalem": 2}]
    assert (b["tasarruf_ilk_n"]["dusuk_guven"]["tl"], b["tasarruf_ilk_n"]["dusuk_guven"]["kalem"]) == (30, 1)
    assert next(u for u in b["urunler"] if u["product_code"] == "W-1")["ort_tasarruf_try"] == 30
    iki = _oz(c, n=2)
    assert [u["product_code"] for u in iki["urunler"]] == ["X-1", "W-1"] and iki["tasarruf_ilk_n"]["tl"] == 50
    assert iki["tasarruf_tum"]["tl"] == 30 and iki["urun_sayisi"] == 6


def test_evrak_tipi_ve_donem_suzgeci(c):
    tum = _oz(c, f=None, bas=None, bit=None)
    assert _urun(tum, "X-1")["kalem"] == 3                 # PO002 + Mayıs siparişi süzgeçsiz girer
    assert _urun(_oz(c, f=None), "X-1")["kalem"] == 2       # dönem Mayıs'ı atar, PO002 kalır
    assert _urun(_oz(c), "X-1")["kalem"] == 1


def test_birim_karisik_toplanmaz_neden_yazilir(c):
    v = _urun(_oz(c), "V-1")
    assert v["miktar"] is None and v["birim"] is None and v["ort_birim_fiyat"] is None
    assert DO.BIRIM_KARISIK in v["neden"] and v["harcama_try"] == 100


def test_malzeme_hizmet_urun_grubundan_ve_grupsuz_ayri(c):
    b = _oz(c)
    assert b["malzeme_hizmet"]["veri_yok"] is True and b["malzeme_hizmet"]["neden"] == DO.HIZMET_SECILMEDI
    assert b["dayanak"]["grupsuz_kalem"] == 2 and b["dayanak"]["grupsuz_pct"] == 28.57   # Z (grup yok) + K ('*')
    a = _oz(c, hizmet=2)["malzeme_hizmet"]                   # Hizmetler → alt grubu Bakim (W) de hizmet
    assert a["veri_yok"] is False and a["hizmet_gruplari"] == ["Bakim", "Hizmetler"]
    s = {x["deger"]: x for x in a["satirlar"]}
    assert (s["Malzeme"]["pay_pct"], s["Hizmet"]["pay_pct"], s["Grubu yok"]["pay_pct"]) == (64.33, 18.13, 17.54)
    assert (s["Malzeme"]["kalem"], s["Hizmet"]["kalem"], s["Grubu yok"]["kalem"]) == (3, 2, 2)  # iptal kalem yok
    assert s["Hizmet"]["kalem_pct"] == 28.57
    assert c.get("/api/quotes/donem-ozeti", params={**Q3, "hizmet": 999}).status_code == 400


def test_kisi_kirilimi_ve_izin(c):
    b = _oz(c)
    ks = {k["ad"]: k for k in b["kisiler"]["satirlar"]}
    assert ks["Alici Bir"]["siparis"] == 3 and ks["Alici Bir"]["kalem"] == 4 and ks["Alici Bir"]["harcama_try"] == 1200
    assert ks["Alici Iki"]["siparis"] == 2 and ks["Alici Iki"]["harcama_try"] == 310
    assert b["kisiler"]["satinalmacisiz_siparis"] == 1
    izinsiz = _kul(c, "u_t41a", VERI)                        # ekip.kisi yok
    y = izinsiz.get("/api/quotes/donem-ozeti", params=Q3).json()
    assert y["kisiler"] is None and y["kisi_izni"] is False and "Alici" not in json.dumps(y)


def test_t88e_harcama_toplami_listenin_tumunden_bilinmeyen_sayilir(c, db_path):
    """Tur 88-E (yönetici özeti Harcama kutusu): ilk N harcama toplamı listenin TÜMÜnden — sayfalı hazır yanıtta da aynı;
    harcaması bilinmeyen (kur yok) ürün toplama girmez, sessizce atlanmaz: sayısı ayrı döner."""
    k = sqlite3.connect(db_path)
    k.execute("INSERT INTO products(id, code, name, unit, category_id) VALUES (7, 'U-1', 'Urun U', 'AD', 1)")
    k.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, "
              "currency, exchange_rate, source) VALUES (9, 'S-9', 1, 1, '2025-08-12', '2025-08-12', 'PO001', 'USD', NULL, 'SA')")
    k.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax) "
              "VALUES (9, 7, 1, 'AD', 5.0, 5.0)")
    k.commit()
    k.close()
    I.onbellek_temizle()
    uc = _oz(c)
    assert [u["product_code"] for u in uc["urunler"] if u["harcama_try"] is None] == ["U-1"]
    assert uc["harcama_ilk_n_bos"] == 1
    bilinen = [u["harcama_try"] for u in uc["urunler"] if u["harcama_try"] is not None]
    assert uc["harcama_ilk_n_try"] == round(sum(bilinen), 2) and len(bilinen) == len(uc["urunler"]) - 1
    tam = c.get("/api/raporlar/hazir/donem-ozeti", params=Q3).json()["tablo"]
    assert tam["toplam"] == {"harcama": uc["harcama_ilk_n_try"], "harcama_bos": 1}
    sayfa = c.get("/api/raporlar/hazir/donem-ozeti", params={**Q3, "offset": 0, "limit": 2}).json()["tablo"]
    assert len(sayfa["satirlar"]) == 2 and sayfa["sayfa"]["satir"] == len(uc["urunler"])
    assert sayfa["toplam"] == tam["toplam"]                     # sayfa değişince toplam değişmez


def test_hazir_rapor_sayilari_uc_ile_ayni_ve_n_parametresi(c):
    uc = _oz(c)
    r = c.get("/api/raporlar/hazir/donem-ozeti", params=Q3)
    assert r.status_code == 200, r.text
    s = {x["anahtar"]: x for x in r.json()["sayilar"]}
    assert uc["tasarruf_ilk_n"]["tl"] == 30                                       # M42: W düşük güven → başlık dışı
    # Tur 88-P: 1. kutu oran (aynı kalem kümesi), tutar cevap cümlesinde
    assert "30 TL tasarruf ettik" in r.json()["cevap"]
    o = uc["tasarruf_ilk_n"]
    assert s["tasarruf_oran"]["deger"] == o["oran_pct"] == round(30 / o["oran_taban_tl"] * 100, 1)
    # Tur 83: kıyas sayısı tutarla aynı kapsamdan (ilk ürünler, 2); dönemin tamamındaki 3 yalnız dayanak notunda
    assert s["olasi"]["deger"] == 1 and s["teklifli"]["deger"] == uc["tasarruf_ilk_n"]["kalem"] == 2
    assert uc["dayanak"]["diger_teklifli_kalem"] == 3
    # Tur 87: ürün ve kalem ayrı — listelenen ürün, kıyası olan ürün (kalemle aynı küme), kıyaslanan kalem
    ku = uc["tasarruf_ilk_n"]["urun"]
    assert 1 <= ku <= 2 and ku <= len(uc["urunler"])
    assert f"({len(uc['urunler'])} ürün listelendi; {ku} üründe, 2 kalemde kıyas)" in r.json()["cevap"]
    assert any("dönemin tamamında 3 kalemde" in m for m in r.json()["dayanak"]["notlar"])
    assert s["malzeme_hizmet"]["deger"] is None and s["malzeme_hizmet"]["neden"] == DO.HIZMET_SECILMEDI
    t = r.json()["tablo"]
    assert [x["kod"] for x in t["satirlar"]] == [u["product_code"] for u in uc["urunler"]]
    assert t["satirlar"][0]["kayit"] == {"tur": "urun", "id": 1}
    assert s["grupsuz"]["deger"] == 28.57
    r2 = c.get("/api/raporlar/hazir/donem-ozeti", params={**Q3, "n": 2, "hizmet": [2]}).json()
    assert len(r2["tablo"]["satirlar"]) == 2
    mh = next(x for x in r2["sayilar"] if x["anahtar"] == "malzeme_hizmet")["deger"]
    assert mh.startswith("Malzeme %82,6 (1 kalem)") and "Hizmet %17,4" in mh      # n=2: X (1000) + W (210)
    assert c.get("/api/raporlar/hazir/donem-ozeti", params={**Q3, "hizmet": "x"}).status_code == 400
    assert c.get("/api/raporlar/hazir/donem-ozeti", params={**Q3, "n": 0}).status_code == 400
    k = c.get("/api/raporlar/hazir/donem-ozeti-kisi", params=Q3).json()
    assert {x["kisi"] for x in k["tablo"]["satirlar"]} == {"Alici Bir", "Alici Iki"}
    x = c.get("/api/raporlar/hazir/donem-ozeti.xlsx", params=Q3)
    assert x.status_code == 200 and x.content[:2] == b"PK"


def test_hazir_kisi_raporu_izinsiz_yok(c):
    izinsiz = _kul(c, "u_t41b", VERI)
    assert izinsiz.get("/api/raporlar/hazir/donem-ozeti-kisi", params=Q3).status_code == 403
    assert izinsiz.get("/api/raporlar/hazir/donem-ozeti", params=Q3).status_code == 200


# ═══ Rapor motoru: teklif ölçüleri (kalem düzeyi) ════════════════════════════════════════════════════════════════

OLCULER = ["diger_teklif_fiyat", "ortalama_tasarruf", "teklif_ort_vade", "siparis_vadesi"]
DG = "ortalama_tasarruf_dusuk_guven"            # O42 (motor 1–4 sayı sınırı: ayrı çağrıda)


def _motor(c, **t):
    tanim = {"taban": "urun", "olculer": OLCULER, "suzgec": {"firma": None, "yil": None, "f": ["evrak_tipi:PO001"]},
             "donem": {"bas": "2025-07-01", "bit": "2025-09-30"}, "limit": 100, **t}
    r = c.get("/api/raporlar/calistir", params={"tanim": json.dumps(tanim)})
    assert r.status_code == 200, r.text
    return r.json()


def test_motor_teklif_olculeri_hazir_raporla_ayni(c):
    m = _motor(c)
    satir = {s["hucreler"]["urun_kodu"]: s for s in m["satirlar"]}
    x = satir["X-1"]["degerler"]
    assert x == {"diger_teklif_fiyat": 105, "ortalama_tasarruf": 50, "teklif_ort_vade": 15, "siparis_vadesi": 60}
    assert satir["Z-1"]["degerler"]["ortalama_tasarruf"] == -20            # eksi olduğu gibi
    assert satir["Y-1"]["degerler"]["diger_teklif_fiyat"] is None          # olası bağ değer üretmez
    assert satir["Y-1"]["degerler"]["siparis_vadesi"] == 0                 # peşin = 0 gün
    # O42: motor dönem özetiyle AYNI kural (DO.dusuk_guvenli) — düşük güvenli kalem (W, 30) toplama girmez, ayrı ölçüde
    oz = _oz(c)["tasarruf_tum"]
    assert m["toplam"]["degerler"]["ortalama_tasarruf"] == oz["tl"] == 30
    assert satir["W-1"]["degerler"]["ortalama_tasarruf"] is None
    assert m["dayanak"]["dusuk_guven_notu"] == DO.DUSUK_GUVEN_NOTU
    d = _motor(c, olculer=["ortalama_tasarruf", DG])
    dsat = {s["hucreler"]["urun_kodu"]: s["degerler"] for s in d["satirlar"]}
    assert d["toplam"]["degerler"][DG] == oz["dusuk_guven"]["tl"] == 30
    assert dsat["W-1"][DG] == 30 and dsat["X-1"][DG] is None
    assert m["toplam"]["degerler"]["diger_teklif_fiyat"] is None           # farklı ürünler ortalanmaz
    assert m["toplam"]["n"]["diger_teklif_fiyat"] == 3                     # Tur 42: K-1 belirsiz (parmak izi 2 firma)
    assert "teklif_olcu_kurali" in m["dayanak"]


def test_motor_teklif_olculeri_katalogda_ve_teklif_tabaninda_400(c):
    k = c.get("/api/raporlar/katalog").json()
    adlar = {o["key"]: o for o in k["olculer"]}
    assert set(OLCULER) <= set(adlar) and adlar["ortalama_tasarruf"]["bicim"] == "para"
    assert adlar[DG]["bicim"] == "para" and adlar[DG]["title"].startswith("Düşük güvenli tasarruf")
    t = {"taban": "teklif", "olculer": ["ortalama_tasarruf"], "suzgec": {"firma": None, "yil": None, "f": []}}
    assert c.get("/api/raporlar/calistir", params={"tanim": json.dumps(t)}).status_code == 400


def test_motor_teklif_olcusu_grupla_ve_karsilastirmada(c):
    m = _motor(c, taban="kalem", gruplar=["tedarikci"], olculer=["ortalama_tasarruf", DG])
    grup = {s["etiket"]: s["degerler"] for s in m["satirlar"] if s["tur"] == "grup"}
    assert grup["Ted Bir"]["ortalama_tasarruf"] == 30                      # X +50, Z −20
    # W +30 Tur 42 parmak izi (tek ortak kalem, düşük güven) → toplamda yok, ayrı ölçüde (O42)
    assert grup["Ted Dort"]["ortalama_tasarruf"] is None and grup["Ted Dort"][DG] == 30
    kk = _motor(c, olculer=["harcama"], donem=None,
                karsilastirma={"c1": {"bas": "2025-01-01", "bit": "2025-06-30"},
                               "c2": {"bas": "2025-07-01", "bit": "2025-09-30"}, "olcu": "ortalama_tasarruf"})
    assert kk["karsilastirma"]["toplam"]["c2"] == 30                       # düşük güvenli W (30) hariç


# ─── Denetim T41: vade paydası (M16) · TEK birim kuralı (bulgu 4 + ş1) · dayanakta sayılan kör noktalar (ş2) ─────

def _ek(db_path, sql):
    k = sqlite3.connect(db_path)
    k.executescript(sql)
    k.commit()
    k.close()
    I.onbellek_temizle()


def test_diger_vade_okunamayan_teklif_paydaya_girmez(c, db_path):
    """M16: W'nin diğer tekliflerine Ödeme koşulu okunamayan bir tedarikçi eklenir → diğer vade yalnız okunabilenlerin
    ortalaması (30), okunamayan payda olmaz (15 değil); fiyat ortalamasına girer (sayılır)."""
    _ek(db_path, """INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity,
        unit, currency, quote_date, odeme_kosulu) VALUES ('R4', 'T4', 2, 1, 4, 90.0, 1, 'AD', 'TRY', '2025-07-25',
        'ÖZEL ANLAŞMA');""")
    w = _urun(_oz(c), "W-1")
    assert w["diger_fiyat"] == 85 and w["teklif_vade"] == 30       # Tur 42 parmak izi: Ted Bes kazanan → (80 + 90) / 2


BIRIM_EK = """
INSERT INTO products(id, code, name, unit, category_id) VALUES (7, 'U-1', 'Urun U', NULL, 1), (8, 'U-2', 'Urun U2', 'AD', 1);
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source, internal_req_no, buyer, payment_terms) VALUES
    (9, 'S-9', 1, 1, '2025-07-20', '2025-07-20', 'PO001', 'TRY', 1.0, 'SA', 'T9', 'Alici Bir', '30 GÜN'),
    (10, 'S-10', 1, 1, '2025-07-21', '2025-07-21', 'PO001', 'TRY', 1.0, 'SA', 'T10', 'Alici Bir', '30 GÜN');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status, extra) VALUES
    (9, 7, 4, '', 10.0, 40.0, NULL, NULL),
    (10, 8, 2, 'AD', 10.0, 20.0, NULL, NULL);
INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency,
    quote_date, odeme_kosulu) VALUES
    ('R9', 'T9', 1, 1, 7, 10.0, 1, 'AD', 'TRY', '2025-07-15', '30 GÜN'),
    ('R9', 'T9', 2, 1, 7, 12.0, 1, 'KG', 'TRY', '2025-07-15', '30 GÜN'),
    ('R9', 'T9', 3, 1, 7, 8.0, 1, 'AD', 'TRY', '2025-07-15', '30 GÜN'),
    ('R10', 'T10', 1, 1, 8, 10.0, 1, 'AD', 'TRY', '2025-07-15', '30 GÜN'),
    ('R10', 'T10', 2, 1, 8, 12.0, 1, '', 'TRY', '2025-07-15', '30 GÜN'),
    ('R10', 'T10', 3, 1, 8, 14.0, 1, 'AD', 'TRY', '2025-07-15', '30 GÜN');
"""


def test_siparis_birimi_bossa_diger_teklif_ortalamasi_veri_yok_ve_sayilir(c, db_path):
    """Bulgu 4: sipariş kaleminin birimi boşsa KG ve AD teklifleri karışık ortalanmaz — diğer teklif "birim bilinmiyor →
    veri yok" ve dayanakta sayılır (sessiz düşmez). Ş1: tüm kalemlerde birim boş → adet/ortalama da veri yok (motor
    kuralı)."""
    _ek(db_path, BIRIM_EK)
    b = _oz(c, n=50)
    u = _urun(b, "U-1")
    assert u["diger_fiyat"] is None and u["ort_tasarruf_try"] is None and u["teklif_vade"] is None
    assert u["miktar"] is None and u["ort_birim_fiyat"] is None and u["birim"] is None
    assert DO.BIRIM_YOK in u["neden"]
    assert b["dayanak"]["diger_birim_yok"] == 1 and b["dayanak"]["diger_teklif_yok"] == 0


def test_birimi_bos_teklif_birimli_siparisle_eslesmez(c, db_path):
    """Bulgu 4: birimi boş teklif (12) AD siparişin diğer teklif ortalamasına girmez → yalnız AD teklif (14)."""
    _ek(db_path, BIRIM_EK)
    u2 = _urun(_oz(c, n=50), "U-2")
    assert u2["diger_fiyat"] == 14 and u2["ort_tasarruf_try"] == 8          # (14 − 10) × 2


def test_birimi_bos_kalem_varsa_adet_toplanmaz_motorla_ayni_kural(c, db_path):
    """Ş1: ürünün bir kalemi AD, biri birimsiz → "birim bilinmiyor" (karışık değil) — motorun birim_yok kuralı."""
    from app.services.analytics import metrikler as M
    _ek(db_path, """INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax,
        line_status) VALUES (3, 3, 5, NULL, 50.0, 250.0, NULL);""")
    z = _urun(_oz(c), "Z-1")
    assert z["miktar"] is None and z["ort_birim_fiyat"] is None and DO.BIRIM_YOK in z["neden"]
    assert DO.BIRIM_KARISIK not in z["neden"]
    assert M.birimler_nedeni(["AD", ""]) == "birim_yok" and M.birimler_nedeni(["", ""]) == "birim_yok"
    assert M.birimler_nedeni(["AD", "KG"]) == "birim_karisik" and M.birimler_nedeni(["AD", "AD"]) is None


def test_hazir_rapor_dayanakta_secilen_bulunamadi_ve_belirsiz_sayilari(c, db_path):
    """Ş2: hazır rapor Dayanak'ı seçilen teklifi bulunamayan ve belirsiz kalem sayılarını ekranda VE Excel'de yazar."""
    import io

    import openpyxl
    _ek(db_path, BIRIM_EK)
    _ek(db_path, "UPDATE purchase_orders SET supplier_id = NULL WHERE id = 6;")   # Tur 42: belirsiz yalnız kazanan bilinmezken
    uc = _oz(c)["dayanak"]
    r = c.get("/api/raporlar/hazir/donem-ozeti", params=Q3)
    assert r.status_code == 200, r.text
    notlar = r.json()["dayanak"]["notlar"]
    beklenen = [f"Seçilen tedarikçinin teklifi bulunamayan kalem: {uc['secilen_teklifi_yok']} kalem",
                f"Seçilen belirsiz kalem: {uc['secilen_belirsiz']} kalem",
                # Tur 43 T2 (KAPI ek işi): kullanıcı metninde "ölçü birimi" → "birim"; Dayanak etiketi "Birimi bilinmeyen kalem"
                f"Birimi bilinmeyen kalem: {uc['diger_birim_yok']} kalem"]
    assert uc["secilen_belirsiz"] == 1 and uc["diger_birim_yok"] == 1
    for b in beklenen:
        assert any(n.startswith(b) for n in notlar), (b, notlar)
    x = c.get("/api/raporlar/hazir/donem-ozeti.xlsx", params=Q3)
    assert x.status_code == 200, x.text
    ws = openpyxl.load_workbook(io.BytesIO(x.content))["Dayanak"]
    hucre = [str(v) for row in ws.iter_rows(values_only=True) for v in row if v is not None]
    for b in beklenen:
        assert any(h.startswith(b) for h in hucre), b
