"""Tur 36-D — sayfa çekmeceleri (Kişi · Bulgu · Teklif grubu · Yükleme) için sayfalı/genişleyen uçlar.
Uydurma fixture; gerçek veri YOK. Firma yetkisi: yeni uçlar tests/test_firma_yetki_detektor.py gezgininde (kanıt ucu her
kuralla, sayfalı uçlar 2. sayfayla) — burada ek olarak sayfalamanın sessiz kesmediği ve kapsamın `/` ile aynı olduğu sınanır.
"""
import pytest

from app.services import bulgular as B
from tests.test_bulgular import _seed as _seed_bulgular

URL = "/api/bulgular/"
KANIT = "/api/bulgular/kanit"


@pytest.fixture
def ortam(admin_client, db_path):
    _seed_bulgular(db_path)
    return admin_client


def _kanitli_kurallar(c, params=None):
    j = c.get(URL, params=params or {}).json()
    return [b for b in j["items"] if b["hesap"] == "bulgu" and b["kanit"]["toplam"]]


def test_kanit_ucu_ilk_sayfa_listedeki_ilk_satirlarla_ayni(ortam):
    kurallar = _kanitli_kurallar(ortam)
    assert kurallar, "fixture'da kanıtlı bulgu yok"
    for b in kurallar:
        r = ortam.get(KANIT, params={"kural": b["kural"], "sayfa": 1, "sayfa_boyu": B.KANIT_EN_COK})
        assert r.status_code == 200, r.text
        k = r.json()
        assert k["toplam"] == b["kanit"]["toplam"]                         # aynı hesap, aynı kapsam
        assert k["sutunlar"] == b["kanit"]["sutunlar"]
        assert k["satirlar"] == b["kanit"]["satirlar"]
        assert "_tum" not in b["kanit"]                                    # tam liste `/` yanıtına girmez


def test_kanit_sessiz_kesilmez_sayfalar_tum_listeyi_verir(ortam, monkeypatch):
    # `/` ilk KANIT_EN_COK satırı verir; Kayıtlar sekmesi kalanını sayfa sayfa almalı (ilk 20 sessiz kesme yok)
    monkeypatch.setattr(B, "KANIT_EN_COK", 1)
    from app.services.analytics import icgoru as I
    I.onbellek_temizle()
    kurallar = [b for b in _kanitli_kurallar(ortam) if b["kanit"].get("liste", 0) > 1]
    assert kurallar, "fixture'da 1'den çok kanıt satırlı kural yok"
    for b in kurallar:
        assert len(b["kanit"]["satirlar"]) == 1
        satirlar, sayfa = [], 1
        while True:
            k = ortam.get(KANIT, params={"kural": b["kural"], "sayfa": sayfa, "sayfa_boyu": 1}).json()
            if not k["satirlar"]:
                break
            satirlar += k["satirlar"]
            sayfa += 1
        assert len(satirlar) == b["kanit"]["liste"] == k["liste"]
        assert satirlar[0] == b["kanit"]["satirlar"][0]


def test_kanit_ucu_donem_ve_firma_kapsami_ile(ortam):
    for params in ({"year": 2025}, {"company_id": 1}):
        for b in _kanitli_kurallar(ortam, params):
            k = ortam.get(KANIT, params={"kural": b["kural"], **params}).json()
            assert k["toplam"] == b["kanit"]["toplam"] and k["satirlar"] == b["kanit"]["satirlar"][:20]


def test_kanit_ucu_bilinmeyen_kural_400_ve_sinir_422(ortam):
    assert ortam.get(KANIT, params={"kural": "yok-boyle"}).status_code == 400
    assert ortam.get(KANIT).status_code == 422
    kural = next(iter(B.KURALLAR))
    assert ortam.get(KANIT, params={"kural": kural, "sayfa_boyu": B.KANIT_SAYFA_EN_COK + 1}).status_code == 422
    assert ortam.get(KANIT, params={"kural": kural, "sayfa": 0}).status_code == 422


def test_kanit_ucu_veri_yok_kurali_bos_ve_toplam_sifir_degil_uydurulmaz(ortam):
    j = ortam.get(URL).json()
    for b in [x for x in j["items"] if x["hesap"] in ("veri_yok", "kilitli", "kapsam_disi")]:
        k = ortam.get(KANIT, params={"kural": b["kural"]}).json()
        assert k["satirlar"] == [] and k["hesap"] == b["hesap"]


# ── Kişi çekmecesi: 12 ay ekip medyanı + Portföy tedarikçileri tam liste (ilk 10 sessiz kesme yok) ──────────────────
from tests.test_t31a_ekip import _ayar, _kisi, _ozet, _tohum  # noqa: E402


def test_kisi_ekip_trendi_aylarla_hizali_ve_medyan(admin_client, db_path):
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    d = _ozet(admin_client, "satinalmaci", company_id=1)
    ay = _kisi(d, "ayşe")
    k = admin_client.get(f"/api/ekip/kisi/{ay['kisi_id']}", params={"rol": "satinalmaci", "company_id": 1}).json()
    o = k["ozet"]
    assert [x["ay"] for x in o["ekip_trend"]] == o["sparkline_aylari"] == [x["ay"] for x in o["trend"]]
    # Ayşe ve Mehmet: her ay medyan, iki kişinin o ayki adetinin medyanı (elle)
    me = _kisi(d, "mehmet")
    km = admin_client.get(f"/api/ekip/kisi/{me['kisi_id']}", params={"rol": "satinalmaci", "company_id": 1}).json()
    for i, x in enumerate(o["ekip_trend"]):
        beklenen = (o["trend"][i]["adet"] + km["ozet"]["trend"][i]["adet"]) / 2
        assert x["adet"] == beklenen


def test_kisi_portfoy_tedarikcileri_tam_ve_toplamli(admin_client, db_path):
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    # Ayşe'ye 12 farklı tedarikçiden sipariş daha: eski uç ilk 10'u verip kalanı SESSİZ kesiyordu
    import sqlite3
    c = sqlite3.connect(db_path)
    for i in range(1, 13):
        c.execute("INSERT INTO suppliers(id, name, vkn) VALUES (?, ?, ?)", (100 + i, f"Uyd Ek Tedarikci {i:02d}", f"77{i:02d}"))
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, currency, exchange_rate, "
                  "buyer) VALUES (?, ?, 1, ?, '2026-01-15', 'TRY', 1, 'Uyd Ayşe Demir')", (100 + i, f"UYD-EK-{i}", 100 + i))
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status) "
                  "VALUES (?, 1, 1, ?, ?, 'OK')", (100 + i, 10 + i, 10 + i))
    c.commit()
    c.close()
    d = _ozet(admin_client, "satinalmaci", company_id=1)
    ay = _kisi(d, "ayşe")
    k = admin_client.get(f"/api/ekip/kisi/{ay['kisi_id']}", params={"rol": "satinalmaci", "company_id": 1}).json()
    p = k["portfoy"]
    assert p["tedarikci_toplam"] == len(p["tedarikciler"]) and p["tedarikci_toplam"] > 10


def test_kisi_izni_kurali_degismedi(admin_client, db_path):
    # ekip.kisi izni kapalı izleyici kişi ucunu 403 alır (Tur 31-C kuralı; 36-D değiştirmez) — detektörde ayrıca
    from tests.test_t31a_ekip import test_yetki_kisi_izni_yoksa_ekip_toplami_ve_kilit as eski
    eski(admin_client, db_path)


# ── Tur 36-D2 (DENETIM-36D düzeltmeleri) ─────────────────────────────────────────────────────────────────────────────

def test_d2_b1_ekip_trendi_ekip_esigi_altinda_medyan_yok_ve_neden(admin_client, db_path):
    # B1: yeterli verili kişi sayısı ekip_esik'in altında → ekip medyanı YOK (EKIP-API.md: medyanlar null); 12 ay
    # sekmesindeki kesikli çizgi de aynı kurala uyar (Özet "medyan yok" derken 12 ay çizmesin)
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=99)
    d = _ozet(admin_client, "satinalmaci", company_id=1)
    ay = _kisi(d, "ayşe")
    o = admin_client.get(f"/api/ekip/kisi/{ay['kisi_id']}", params={"rol": "satinalmaci", "company_id": 1}).json()["ozet"]
    assert o["medyan_cizgisi"] is False
    assert len(o["ekip_trend"]) == len(o["sparkline_aylari"])
    assert all(x["adet"] is None and x["tutar_tl"] is None for x in o["ekip_trend"])
    assert o["ekip_trend_neden"] and "eşi" in o["ekip_trend_neden"]


def test_d2_b1_esik_ustunde_neden_bos(admin_client, db_path):
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    d = _ozet(admin_client, "satinalmaci", company_id=1)
    o = admin_client.get(f"/api/ekip/kisi/{_kisi(d, 'ayşe')['kisi_id']}",
                         params={"rol": "satinalmaci", "company_id": 1}).json()["ozet"]
    assert o["medyan_cizgisi"] is True and o["ekip_trend_neden"] is None
    assert any(x["adet"] is not None for x in o["ekip_trend"])


def _bulgular_onbellek_girdileri():
    from app.services.analytics import icgoru as I
    return [v for k, v in I._ONBELLEK.items() if k[0] == "bulgular"]


def test_d2_b2_bulgular_onbellegi_tam_kanit_listesini_tutmaz(ortam):
    # B2: önbellekteki bulgular girdisi yalnız özet (ilk KANIT_EN_COK satır) tutar; tam liste ayrı, bayt tavanlı önbellekte
    from app.services.analytics import icgoru as I
    I.onbellek_temizle()
    ortam.get(URL)
    girdiler = _bulgular_onbellek_girdileri()
    assert girdiler
    for g in girdiler:
        for b in g:
            assert "_tum" not in b["kanit"]
            assert len(b["kanit"].get("satirlar") or []) <= B.KANIT_EN_COK


def test_d2_b2_kanit_onbellegi_bayt_tavanini_asmaz_ve_dusunce_yeniden_hesaplar(ortam, monkeypatch):
    from app.services.analytics import icgoru as I
    I.onbellek_temizle()
    kurallar = _kanitli_kurallar(ortam)
    beklenen = {b["kural"]: ortam.get(KANIT, params={"kural": b["kural"], "sayfa_boyu": 200}).json() for b in kurallar}
    monkeypatch.setattr(I, "BUYUK_ONBELLEK_BAYT", 1)        # hiçbir tam liste sığmaz → her sayfa yeniden hesaplanır
    I.onbellek_temizle()
    for kural, k in beklenen.items():
        assert ortam.get(KANIT, params={"kural": kural, "sayfa_boyu": 200}).json() == k   # yanıt birebir aynı
    assert I.buyuk_onbellek_bayt() <= 1


def test_d2_b4_hep_en_ucuz_ve_kardes_kanit_tam_ya_da_kesik_nedenli(ortam, monkeypatch):
    # B4: iki Fiyat kuralı Fiyat ekranının ilk-N listesini değil TAM listeyi kanıt yapar (sessiz kesme yok)
    from app.routers import analiz_ekranlari as A
    from app.services.analytics import icgoru as I
    monkeypatch.setattr(A, "FIRSAT_ILK", 0)
    monkeypatch.setattr(A, "KARDES_ILK", 0)
    I.onbellek_temizle()
    j = ortam.get(URL).json()
    bak = [b for b in j["items"] if b["kural"] in ("hep-en-ucuz", "kardes-firma") and b["hesap"] == "bulgu"]
    assert bak, "fixture'da hep-en-ucuz / kardes-firma bulgusu yok"
    for b in bak:
        k = ortam.get(KANIT, params={"kural": b["kural"], "sayfa_boyu": 200}).json()
        assert k["liste"] == k["toplam"] == b["kanit"]["toplam"] or k["kesik"], b["kural"]
        assert len(k["satirlar"]) == min(k["liste"], 200)


def test_d2_b3_teklif_grubu_notu_gonderilir(admin_client, db_path):
    import sqlite3
    from tests.test_teklif import _seed as _seed_teklif
    _seed_teklif(db_path)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE quotes SET notes='Uyd teslim hızı nedeniyle seçildi' WHERE company_id=1 AND internal_req_no='T1' "
              "AND supplier_id=2 AND price=120")
    c.commit()
    c.close()
    d = admin_client.get("/api/quotes/comparisons/1_T1_10").json()
    notlar = {q["id"]: q["notes"] for q in d["quotes"]}
    assert "Uyd teslim hızı nedeniyle seçildi" in notlar.values()
    assert sum(1 for v in notlar.values() if v is None) == len(notlar) - 1     # boş not = null ("veri yok"), "" değil


# ── Ş2: yükleme "Yeni" / "Yeni tedarikçiler" (salt-okur, damgadan) ────────────────────────────────────────────────────

def _yukleme_tohum(db_path):
    import sqlite3
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Uyd Firma A'), (2, 'B02', 'GIZLI-B-FIRMA');
        INSERT INTO suppliers(id, name) VALUES (1, 'Uyd Eski Ted'), (2, 'Uyd Yeni Ted'), (3, 'GIZLI-B-TED');
        INSERT INTO import_runs(id, kaynak_tur, data_type, eklenen) VALUES (1, 'excel', 'orders', 1),
                                                                           (2, 'excel', 'orders', 2);
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, import_run_id)
            VALUES (1, 'UYD-ESKI-1', 1, 1, '2026-01-02', 1),
                   (2, 'UYD-GUNCEL-0', 1, 1, '2026-01-03', 2),
                   (3, 'UYD-YENI-1', 1, 2, '2026-02-01', 2),
                   (4, 'B-SIPARIS-9999', 2, 3, '2026-02-02', 2);
    """)
    # 2 numaralı sipariş yükleme 1'de doğdu, yükleme 2 güncelledi (damga son yazana geçer): YENİ değil
    c.execute("UPDATE purchase_orders SET import_run_id=1 WHERE id=2")
    c.execute("INSERT INTO import_runs(id, kaynak_tur, data_type) VALUES (3, 'excel', 'orders')")
    c.execute("UPDATE purchase_orders SET import_run_id=2 WHERE id=2")
    c.commit()
    c.close()


YENI = "/api/import/runs/{}/yeniler"


def test_d2_s2_yukleme_yenileri_ilk_kez_gorulen_kayit_ve_tedarikci(admin_client, db_path):
    _yukleme_tohum(db_path)
    r = admin_client.get(YENI.format(2), params={"tur": "kayit"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert [x["no"] for x in j["satirlar"]] == ["UYD-YENI-1", "B-SIPARIS-9999"] or \
        sorted(x["no"] for x in j["satirlar"]) == ["B-SIPARIS-9999", "UYD-YENI-1"]
    assert j["toplam"] == 2 and j["tablo"] == "purchase_orders"
    t = admin_client.get(YENI.format(2), params={"tur": "tedarikci"}).json()
    assert sorted(x["ad"] for x in t["satirlar"]) == ["GIZLI-B-TED", "Uyd Yeni Ted"] and t["toplam"] == 2
    t1 = admin_client.get(YENI.format(1), params={"tur": "tedarikci"}).json()
    assert [x["ad"] for x in t1["satirlar"]] == ["Uyd Eski Ted"]
    assert admin_client.get(YENI.format(999), params={"tur": "kayit"}).status_code == 404
    assert admin_client.get(YENI.format(2), params={"tur": "yok"}).status_code == 422
    sayfa2 = admin_client.get(YENI.format(2), params={"tur": "kayit", "sayfa": 2, "sayfa_boyu": 1}).json()
    assert len(sayfa2["satirlar"]) == 1 and sayfa2["toplam"] == 2


def test_d2_s2_yukleme_yenileri_izleyiciye_kapali_ve_firma_kapsamli(admin_client, db_path):
    from tests.test_t31a_ekip import _izleyici
    _yukleme_tohum(db_path)
    v = _izleyici(admin_client, "izle_yukleme", [1])
    assert v.get(YENI.format(2), params={"tur": "kayit"}).status_code == 403      # yükleme geçmişi ekranıyla aynı kapı
    # firma kapsamı: yönetici profili bugün tüm firmalar (firma kısıtı 409) — kapsam yine de uygulanır (savunma): A'ya
    # sınırlı kapsamda B kaydı da, yalnız B'de görülen tedarikçi de ne listede ne sayıda
    from app.database import get_db
    from app.routers.import_ import yukleme_yenileri
    conn = get_db()
    try:
        k = yukleme_yenileri(conn, 2, "kayit", frozenset({1}), 1, 50)
        t = yukleme_yenileri(conn, 2, "tedarikci", frozenset({1}), 1, 50)
        bos = yukleme_yenileri(conn, 2, "kayit", frozenset(), 1, 50)
    finally:
        conn.close()
    assert [x["no"] for x in k["satirlar"]] == ["UYD-YENI-1"] and k["toplam"] == 1
    assert [x["ad"] for x in t["satirlar"]] == ["Uyd Yeni Ted"] and "GIZLI" not in str(t)
    assert bos["satirlar"] == [] and bos["toplam"] == 0
