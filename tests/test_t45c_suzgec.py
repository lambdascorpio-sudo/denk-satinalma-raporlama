"""Tur 45-C — global alan süzgecinin genişlemesi: yeni alanlar (satınalmacı, ürün, teklif no, talep no, sipariş tarihi,
tutar) ve koşullu biçim `?f=alan~koşul:değer` (geri uyumlu: `alan:a|b` aynen).

Kurallar: süzgeç yetkiyi yalnız DARALTIR (ek VE); değerler `?` parametresi; koşul anlamı tablo filtresinin tek kuralı.
"""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.test_firma_yetki_detektor import _giris, _izleyici_ac, _kisi_iznini_ac

A, B = 1, 2


def _seed(db_path):
    """A: 1 Ali (2 kalem 100 + 20.000 TL), 2 Veli (USD 1.000 × 30), 3 eski yükleme extra.satinalmaci=Ali (45.000),
    4 satınalmacısız kalemsiz. B: 5 Ali (60.000)."""
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Firma A'), ({B}, 'B02', 'Firma B');
        INSERT INTO suppliers(id, name) VALUES (1, 'Ted 1'), (2, 'Ted 2');
        INSERT INTO product_categories(id, name) VALUES (1, 'Kat 1');
        INSERT INTO products(id, code, name, category_id) VALUES (1, 'U1', 'Urun 1', 1), (2, 'U2', 'Urun 2', NULL);
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_type, currency,
                                    exchange_rate, buyer, rfq_no, extra) VALUES
            (1, 'A-1', {A}, 1, '2026-01-10', 'PO001', 'TRY', 1.0,  'Ali',  'TK-1', NULL),
            (2, 'A-2', {A}, 2, '2026-02-10', 'PO001', 'USD', 30.0, 'Veli', 'TK-2', NULL),
            (3, 'A-3', {A}, 1, '2026-03-10', 'PO002', 'TRY', 1.0,  NULL,   NULL,   '{{"satinalmaci":"Ali"}}'),
            (4, 'A-4', {A}, 2, '2026-04-10', 'PO002', 'TRY', 1.0,  '  ',   ' ',    NULL),
            (5, 'B-1', {B}, 1, '2026-05-10', 'PO001', 'TRY', 1.0,  'Ali',  NULL,   NULL);
        INSERT INTO order_items(id, order_id, product_id, amount_excl_tax, req_no) VALUES
            (1, 1, 1, 100,   'TL-1'),
            (2, 1, 2, 20000, 'TL-2'),
            (3, 2, 1, 1000,  'TL-1'),
            (4, 3, 2, 45000, NULL),
            (5, 5, 1, 60000, NULL);
    """)
    c.commit()
    c.close()


@pytest.fixture
def ac(admin_client, db_path):
    _seed(db_path)
    return admin_client


@pytest.fixture
def kisitli(ac):
    """Yalnız A firması + kişi izni (ekip.kisi) açık izleyici."""
    _izleyici_ac(ac, "izle_a", [A])
    _kisi_iznini_ac(ac)
    from app.main import app
    iz = TestClient(app)
    _giris(iz, "izle_a", "Gecici-1234", "Izleyici-A-2026")
    return iz


@pytest.fixture
def izinsiz(ac):
    """Tüm firmalar, kişi izni YOK (varsayılan izleyici profili)."""
    _izleyici_ac(ac, "izle_k", tum=True)
    from app.main import app
    iz = TestClient(app)
    _giris(iz, "izle_k", "Gecici-1234", "Izleyici-K-2026")
    return iz


def _ids(client, f, **params):
    r = client.get("/api/orders/", params={**params, "f": f, "page_size": 1000})
    assert r.status_code == 200, r.text
    return sorted(d["id"] for d in r.json()["data"])


def _kpi(client, **params):
    r = client.get("/api/analytics/kpis", params=params)
    assert r.status_code == 200, r.text
    return r.json()


# ── Yeni alanlar ───────────────────────────────────────────────────────────────

def test_satinalmaci_buyer_ve_eski_extra_anahtari(ac):
    assert _ids(ac, "satinalmaci:Ali") == [1, 3, 5]           # 3: buyer boş, extra.satinalmaci (hesap.BUYER_SQL)
    assert _ids(ac, "satinalmaci:Veli") == [2]
    assert _ids(ac, "satinalmaci:") == [4]                    # boşluk = (boş)
    assert _ids(ac, ["satinalmaci:Ali", "satinalmaci:Veli"]) == [1, 2, 3, 5]   # aynı alan: VEYA (eski kural)


def test_satinalmaci_deger_listesi_ve_alan_listesi(ac):
    r = ac.get("/api/filters/values", params={"field": "satinalmaci"}).json()
    assert {v["value"]: v["count"] for v in r["values"]} == {"Ali": 3, "Veli": 1}
    assert r["empty"]["count"] == 1
    fl = ac.get("/api/filters/fields").json()
    alanlar = {x["field"] for x in fl["fields"]}
    assert {"satinalmaci", "urun", "teklif_no", "talep_no"} <= alanlar
    # Tur 46-A: para/tarih türü artık menüde (Mesaj 34 paneli) — `tur` işaretiyle; sözdizimiyle de çalışır
    gorunen = alanlar | {x["field"] for x in fl["hidden_empty"]}
    assert {"tutar", "donem_tarihi"} <= gorunen
    assert _ids(ac, "tutar~arasinda:10000|50000") == [1, 2, 3] and _ids(ac, "donem_tarihi~bu_ay:") == [5]
    u = ac.get("/api/filters/values", params={"field": "urun"}).json()
    assert {v["value"]: v["label"] for v in u["values"]} == {"1": "U1 · Urun 1", "2": "U2 · Urun 2"}


def test_teklif_no_talep_no_urun(ac):
    assert _ids(ac, "teklif_no:TK-1") == [1]
    assert _ids(ac, "teklif_no:") == [3, 4, 5]
    assert _ids(ac, "talep_no:TL-1") == [1, 2]               # kalem düzeyi: eşleşen kalemi olan sipariş
    assert _ids(ac, "talep_no:TL-2") == [1]
    assert _ids(ac, "urun:1") == [1, 2, 5]
    assert _ids(ac, "urun:2") == [1, 3]
    r = ac.get("/api/orders/", params={"f": "urun:abc"})
    assert r.status_code == 400                               # kimlik alanı: tamsayı


# ── Koşullar ───────────────────────────────────────────────────────────────────

def test_nin_haric_bos_kovasi_kurali(ac):
    assert _ids(ac, "satinalmaci~nin:Ali") == [2, 4]          # boş değer listede değil → kalır
    assert _ids(ac, "satinalmaci~nin:Ali|") == [2]            # (boş) da hariç
    assert _ids(ac, "satinalmaci~nin:") == [1, 2, 3, 5]
    # kalem alanı: hariç tutulmayan en az bir kalemi olan sipariş; kalemsiz sipariş boş kovası gibi kalır
    assert _ids(ac, "urun~nin:1") == [1, 3, 4]
    assert _ids(ac, "talep_no~nin:TL-1") == [1, 3, 4, 5]


def test_metin_icerir_baslar_esit_turkce_katlama(ac):
    assert _ids(ac, "satinalmaci~icerir:li") == [1, 2, 3, 5]
    assert _ids(ac, "satinalmaci~baslar:VEL") == [2]          # büyük/küçük harf duyarsız (arama katlaması)
    assert _ids(ac, "satinalmaci~esit:ali") == [1, 3, 5]
    assert _ids(ac, "satinalmaci~esit_degil:ali") == [2, 4]   # tablo filtresi: boş değer ≠ koşuluna uyar
    assert _ids(ac, "teklif_no~baslar:tk") == [1, 2]


def test_bos_dolu(ac):
    assert _ids(ac, "teklif_no~dolu:") == [1, 2]
    assert _ids(ac, "teklif_no~bos:") == [3, 4, 5]
    assert _ids(ac, "talep_no~bos:") == [3, 4, 5]             # 4 kalemsiz: boş kovası
    assert _ids(ac, "urun~dolu:") == [1, 2, 3, 5]


def test_tutar_sayi_kosullari_ve_kalem_kapsami(ac):
    assert _ids(ac, "tutar~arasinda:10000|50000") == [1, 2, 3]       # 20.000 · 30.000 (USD×30) · 45.000
    assert _ids(ac, "tutar~arasinda:50000|10000") == [1, 2, 3]       # uçlar sıralanır
    assert _ids(ac, "tutar~gt:50000") == [5]
    assert _ids(ac, "tutar~le:100") == [1]
    assert _ids(ac, "tutar~esit:30000") == [2]
    # Özet kalem kapsamlı: yalnız eşleşen kalemler (sipariş 1'in 100 TL'lik kalemi girmez)
    assert _kpi(ac, f="tutar~arasinda:10000|50000")["total_spend"] == pytest.approx(95000)


def test_tarih_kosullari_ve_goreli_tarih_veri_tarihine_gore(ac):
    assert _ids(ac, "donem_tarihi~arasinda:2026-01-01|2026-02-28") == [1, 2]
    assert _ids(ac, "donem_tarihi~ge:2026-04-10") == [4, 5]
    assert _ids(ac, "donem_tarihi~bu_yil:") == [1, 2, 3, 4, 5]
    assert _ids(ac, "donem_tarihi~gecen_yil:") == []
    assert _ids(ac, "donem_tarihi~bu_ceyrek:") == [4, 5]             # veri tarihi 2026-05-10 → 2. çeyrek
    assert _ids(ac, "donem_tarihi~bu_ay:") == [5]
    assert _ids(ac, "donem_tarihi~bu_ay:", company_id=A) == [4]      # firma A'nın veri tarihi 2026-04-10


def test_geriye_uyum_eski_bicim_aynen(ac):
    assert _ids(ac, "evrak_tipi:PO002") == [3, 4]
    assert _ids(ac, "evrak_tipi~in:PO002") == [3, 4]
    assert _ids(ac, ["evrak_tipi:PO001", "satinalmaci~nin:Ali"]) == [2]          # alanlar arası VE
    assert _ids(ac, ["tutar~ge:10000", "tutar~le:30000"]) == [1, 2]             # aynı alanda iki koşul: VE
    from app.filters import f_ayristir
    assert f_ayristir(["evrak_tipi:PO001|", "satinalmaci~nin:Ali"]) == [
        ("evrak_tipi", ["PO001", ""]), ("satinalmaci~nin", ["Ali"])]
    from app.filters import VERI_YETKISI_STANDART
    assert VERI_YETKISI_STANDART == ("evrak_tipi", "odeme_yontemi", "odeme_kosulu", "para_birimi", "talep_eden")


def test_ozet_metni_okunur_turkce(ac, db_path):
    from app.filters import alan_suzgec_ozeti, alan_suzgecleri_coz
    c = sqlite3.connect(db_path)
    try:
        al = alan_suzgecleri_coz(c, ["satinalmaci~nin:Ali", "tutar~arasinda:10000|50000", "teklif_no~icerir:TK",
                                     "donem_tarihi~bu_ay:", "talep_no~bos:", "evrak_tipi:PO001|"],
                                 ref="2026-05-10", kisi=True)
    finally:
        c.close()
    oz = alan_suzgec_ozeti(al)
    assert oz["süzgeç: Satınalmacı"] == "Ali hariç"
    assert oz["süzgeç: Tutar (KDV hariç TL)"] == "10.000–50.000 TL"
    assert oz["süzgeç: Teklif no"] == "“TK” içerir"
    assert oz["süzgeç: Sipariş tarihi"] == "bu ay (01.05.2026–31.05.2026)"
    assert oz["süzgeç: Talep no"] == "(boş)"
    assert oz["süzgeç: Sipariş tipi"] == "PO001 veya (boş)"
    r = ac.get("/api/filters/count", params={"f": ["tutar~gt:1234.5", "tutar~le:50000"]}).json()
    assert r["orders"] == 3


# ── Güvenlik ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("f", [
    "satinalmaci~in) OR 1=1:x", "satinalmaci~DROP:x", "satinalmaci~:x", "satinalmaci~nin~nin:x",
    "tedarikci~icerir:1", "tutar~icerir:1", "tutar~gt:abc", "tutar~gt:1|2", "tutar~arasinda:1",
    "donem_tarihi~gt:2026-13-01", "donem_tarihi~bu_ay:2026", "satinalmaci~bos:x", "satinalmaci~icerir:",
    "kategori_agaci~nin:1", "urun~nin:1 OR 1=1", "satinalmaci~termin_gecmis:", "alan:yok~nin:x",
])
def test_gecersiz_kosul_400(ac, f):
    assert ac.get("/api/orders/", params={"f": f}).status_code == 400, f
    assert ac.get("/api/analytics/kpis", params={"f": f}).status_code == 400, f


@pytest.mark.parametrize("deger", ["x' OR '1'='1", "Ali') OR 1=1 --", "'; DROP TABLE purchase_orders; --", "%", "_"])
def test_degerde_enjeksiyon_parametre(ac, deger):
    from app.filters import alan_suzgec_sql, alan_suzgecleri_coz, deger_kacir
    v = deger_kacir(deger)
    for f in (f"satinalmaci~icerir:{v}", f"satinalmaci~nin:{v}", f"teklif_no~baslar:{v}", f"talep_no~esit:{v}"):
        r = ac.get("/api/orders/", params={"f": f, "page_size": 1000})
        if deger in ("%", "_") and "~nin" not in f:
            # metin koşulu arama katlamasıyla karşılaştırır (tablo filtresi): yalnız noktalama = boş değer → 400
            assert r.status_code == 400, f
            continue
        assert r.status_code == 200, (f, r.text)
        n = len(r.json()["data"])
        assert n == (5 if "~nin" in f else 0), f       # hariç: hiçbir değer eşleşmez → 5 siparişin hepsi
    import app.database as database
    c = sqlite3.connect(database.DB_PATH)
    try:
        al = alan_suzgecleri_coz(c, [f"satinalmaci~nin:{v}"] + ([] if deger in ("%", "_") else
                                                               [f"satinalmaci~icerir:{v}"]), kisi=True)
    finally:
        c.close()
    sql, params = alan_suzgec_sql(al)
    assert (len(deger) < 3 or deger not in sql) and sql.count("?") == len(params)
    assert deger in params


def test_kisitli_kullanici_suzgecle_izinsiz_firmayi_acamaz(kisitli):
    assert _ids(kisitli, "satinalmaci:Ali") == [1, 3]                   # B'nin Ali siparişi (5) görünmez
    assert _ids(kisitli, "satinalmaci~nin:Kimse") == [1, 2, 3, 4]
    assert _ids(kisitli, "firma_kodu~nin:A01") == []                    # "A hariç" B'yi açmaz
    assert _ids(kisitli, "firma_kodu~icerir:B") == []
    assert _ids(kisitli, "tutar~gt:50000") == []
    assert _kpi(kisitli, f="satinalmaci:Ali")["total_spend"] == pytest.approx(65100)
    v = kisitli.get("/api/filters/values", params={"field": "satinalmaci"}).json()
    assert {x["value"]: x["count"] for x in v["values"]} == {"Ali": 2, "Veli": 1}


def test_satinalmaci_suzgeci_ozet_toplami_o_kisinin_siparisleri(ac, db_path):
    suz = _kpi(ac, f="satinalmaci:Ali")
    sec = _kpi(ac, secim="siparis:1|3|5")                                 # bağımsız yol: sipariş seçimi
    assert suz["total_spend"] == pytest.approx(sec["total_spend"]) == pytest.approx(125100)
    assert suz["order_count"] == sec["order_count"] == 3
    # ekip hesabının satınalmacı ifadesiyle (BUYER_SQL) doğrudan toplam
    from app.services.ekip.hesap import BUYER_SQL
    c = sqlite3.connect(db_path)
    try:
        n = c.execute(f"SELECT COUNT(*) FROM purchase_orders po WHERE {BUYER_SQL} = 'Ali'").fetchone()[0]
    finally:
        c.close()
    assert n == 3


def test_bulgu_kapsami_kosulu_ayirir_eski_bicim_aynen():
    from app.filters import AlanSuzgeci, alanlari_ayarla
    from app.services.bulgular import kapsam
    alanlari_ayarla([AlanSuzgeci("satinalmaci", ("Ali",), False, "siparis")])
    eski = kapsam(None, None)
    assert eski["f"] == [["satinalmaci", ["Ali"], False]]
    alanlari_ayarla([AlanSuzgeci("satinalmaci", ("Ali",), False, "siparis", op="nin")])
    assert kapsam(None, None)["f"] != eski["f"]
    alanlari_ayarla(())


def test_gorunum_urun_kimligini_urun_koduyla_saklar(ac, db_path):
    from app.routers.views import _kimlik_kodu, _koddan_kimlik
    c = sqlite3.connect(db_path)
    try:
        kod = _kimlik_kodu(c, "urun", 2)
        assert kod == {"kod": "U2", "ad": "Urun 2"}
        assert _koddan_kimlik(c, "urun", kod) == [2]
    finally:
        c.close()


# ── Kişi alanı izni (KAPI 45-C devam): satınalmacı yalnız `ekip.kisi` ile ─────────────────────────────────────────

def test_kisi_izni_olmayan_satinalmaci_goremez(izinsiz):
    fl = izinsiz.get("/api/filters/fields").json()
    hepsi = {x["field"] for x in fl["fields"]} | {x["field"] for x in fl["hidden_empty"]}
    assert "satinalmaci" not in hepsi and "teklif_no" in hepsi           # yalnız kişi alanı gizli
    assert izinsiz.get("/api/filters/values", params={"field": "satinalmaci"}).status_code == 403
    for f in ("satinalmaci:Ali", "satinalmaci~nin:Ali", "satinalmaci:", ["evrak_tipi:PO001", "satinalmaci~icerir:a"]):
        assert izinsiz.get("/api/orders/", params={"f": f}).status_code == 403, f
        assert izinsiz.get("/api/analytics/kpis", params={"f": f}).status_code == 403, f
        assert izinsiz.get("/api/filters/count", params={"f": f}).status_code == 403, f
    assert _ids(izinsiz, "teklif_no:TK-1") == [1]                        # diğer süzgeçler çalışır


def test_kisi_izni_olan_satinalmaci_kullanir(kisitli):
    fl = kisitli.get("/api/filters/fields").json()
    assert "satinalmaci" in {x["field"] for x in fl["fields"]}
    assert kisitli.get("/api/filters/values", params={"field": "satinalmaci"}).status_code == 200
    assert _ids(kisitli, "satinalmaci~nin:Veli") == [1, 3, 4]


def test_gorunum_kisi_alani_izinsize_acilmaz(ac, izinsiz):
    def gor(client, **kw):
        body = {"name": "Ali", "screen": "siparisler", "state": {"f": ["satinalmaci:Ali", "evrak_tipi:PO001"]},
                "shared": True}
        body.update(kw)
        return client.post("/api/views", json=body)
    # izinsiz kaydedemez (veri ucuyla aynı ret)
    assert gor(izinsiz).status_code == 403
    # izinlinin paylaştığı görünüm izinsize satınalmacı süzgeçsiz gelir + "uygulanmadı" notu (sessiz düşmez)
    r = gor(ac)
    assert r.status_code == 200, r.text
    v = next(x for x in izinsiz.get("/api/views", params={"screen": "siparisler"}).json() if x["name"] == "Ali")
    assert v["state"]["f"] == ["evrak_tipi:PO001"] and v["dropped"] == 1
    assert v["warnings"] == ["Yetkiniz dışındaki ya da bulunamayan 1 süzgeç uygulanmadı"]
    # sahibine aynen
    v = next(x for x in ac.get("/api/views", params={"screen": "siparisler"}).json() if x["name"] == "Ali")
    assert v["state"]["f"] == ["satinalmaci:Ali", "evrak_tipi:PO001"] and v["dropped"] == 0


def test_rapor_paylasimi_kisi_alanini_izinsize_acmaz():
    from types import SimpleNamespace
    from app.services.rapor_paylasim import BosYetki, hesapla
    e = SimpleNamespace(firmalar=None, kurallar=(), acik=frozenset({"raporlar"}), yonetici=False,
                        siparis_adlari=lambda: None, tesisler=None)  # Tur 53-P6: Etkin.siparis_adlari (None = tümü) · Tur 77: Etkin.tesisler (None = kısıtsız)
    with pytest.raises(BosYetki) as hata:
        hesapla({"hazir_id": "yok"}, e, {"id": 1}, None, None, ["satinalmaci:Ali"])
    assert hata.value.args == ("suzgec",)
    from app.filters import alan_suzgecleri_coz, KisiIzniYok, kisi_izni
    assert kisi_izni() is False                                           # varsayılan KAPALI (fail-closed)
    with pytest.raises(KisiIzniYok):
        alan_suzgecleri_coz(None, ["satinalmaci:Ali"])


# ── Tur 45 doğrulama test açıkları (M11, M12) + serbest kişi sütunu ───────────────────────────────────────────────

def test_kayitli_raporun_kendi_kisi_suzgeci_izinsiz_aliciya_acilmaz(ac, db_path):
    """M11: kayıtlı raporun TANIMINDAKİ satınalmacı süzgeci alıcının izniyle çözülür: kişi izni yoksa süzgeç UYGULANMAZ
    (kişiye ait toplam görünmez) ve rapor bunu uyarıyla söyler (kayıtlı görünümle aynı ilke: sessiz düşmez)."""
    import json
    from types import SimpleNamespace
    from app.services.rapor_paylasim import hesapla
    c = sqlite3.connect(db_path)
    uid = c.execute("SELECT id FROM users WHERE username='admin'").fetchone()[0]
    rid = c.execute("INSERT INTO saved_reports(user_id, name, base, definition, shared) VALUES (?,?,?,?,?)",
                    (uid, "Ali'nin", "firma", json.dumps({"taban": "firma", "olculer": ["harcama"],
                                                         "suzgec": {"f": ["satinalmaci:Ali"]}}), 1)).lastrowid
    c.commit()
    c.close()
    izinsiz = SimpleNamespace(firmalar=None, kurallar=(), acik=frozenset({"raporlar", "siparisler", "ozet"}), yonetici=False,
                        siparis_adlari=lambda: None, tesisler=None)  # Tur 53-P6: Etkin.siparis_adlari (None = tümü) · Tur 77: Etkin.tesisler (None = kısıtsız)
    izinli = SimpleNamespace(firmalar=None, kurallar=(), acik=frozenset({"raporlar", "siparisler", "ozet", "ekip.kisi", "kisi.satinalmaci_adi"}),
                             yonetici=False,
                        siparis_adlari=lambda: None, tesisler=None)  # Tur 53-P6: Etkin.siparis_adlari (None = tümü) · Tur 77: Etkin.tesisler (None = kısıtsız)
    o_izinsiz = hesapla({"rapor_id": rid}, izinsiz, {"id": uid}, None, None, [])["out"]
    o_izinli = hesapla({"rapor_id": rid}, izinli, {"id": uid}, None, None, [])["out"]
    assert any("Satınalmacı süzgeci" in u and "uygulanmadı" in u for u in o_izinsiz["uyarilar"])
    assert not o_izinli["uyarilar"]
    assert o_izinsiz["toplam"]["degerler"]["harcama"] != o_izinli["toplam"]["degerler"]["harcama"]   # Ali'ye ait değil


@pytest.mark.parametrize("op", ["icerir", "baslar", "esit", "esit_degil", "nin", "in"])
def test_kosul_sql_metni_degerden_bagimsiz(op):
    """M12: değer SQL metnine ASLA girmez — iki farklı değerle üretilen SQL metni birebir aynı, yalnız parametre değişir."""
    from app.filters import alan_suzgec_sql, alan_suzgecleri_coz
    def sql(v):
        return alan_suzgec_sql(alan_suzgecleri_coz(None, [f"teklif_no~{op}:{v}", f"satinalmaci~{op}:{v}"], kisi=True))
    (s1, p1), (s2, p2) = sql("abcdef"), sql("xyzqwe")
    assert s1 == s2 and p1 != p2


def test_serbest_satinalmaci_sutunu_kisi_alani():
    from app.filters import kisi_alani_mi
    assert kisi_alani_mi("alan:satinalmaci") and kisi_alani_mi("alan:buyer") and kisi_alani_mi("satinalmaci")
    assert not kisi_alani_mi("alan:proje_kodu") and not kisi_alani_mi("talep_eden")   # talep eden: kararyla açık
