"""Tur 23-A — çekmece İçgörü listesi açıldığı kapsama (yıl + firma) göre hesaplanır: "pano yalan söylemez".

Tur 22-D çekmece sayılarını kapsamlı yaptı ama içgörüler tüm veri üzerinden kaldı (çipte "Tüm dönem: içgörüler").
Burada: içgörü uçları `year`/`company_id` alır (sayfalarla aynı ad/anlam, firma yetkisi firma_kapsami); kapsamı
uygulanan içgörü süzgeçten geçer, uygulanmayan satır `kapsam_uygulandi=False` + `kapsam_notu` ile açıkça söyler;
parametre yoksa yanıt AYNEN eskisi (geri uyum: kapsam alanları hiç eklenmez).
"""
import sqlite3

import pytest
from fastapi.testclient import TestClient

A, B = 1, 2
SUP_X, SUP_Y = 1, 2
URUN_P, URUN_Q = 1, 2


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _seed(db_path):
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Firma A'), ({B}, 'B02', 'Firma B');
        INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES ({SUP_X}, 'Ted X', '1', 'TX'), ({SUP_Y}, 'Ted Y', '2', 'TY');
        INSERT INTO products(id, code, name, unit) VALUES ({URUN_P}, 'P-1', 'Urun P', 'AD'), ({URUN_Q}, 'Q-1', 'Urun Q', 'AD');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) VALUES
            (1, 'S-1', {A}, {SUP_X}, '2024-01-10', 'TRY', 1.0),
            (2, 'S-2', {A}, {SUP_X}, '2024-06-10', 'TRY', 1.0),
            (3, 'S-3', {A}, {SUP_X}, '2024-09-10', 'USD', 30.0),
            (4, 'S-4', {B}, {SUP_X}, '2024-03-10', 'TRY', 1.0),
            (5, 'S-5', {A}, {SUP_X}, '2025-02-10', 'TRY', 1.0),
            (6, 'S-6', {A}, {SUP_Y}, '2024-05-01', 'TRY', 1.0);
        INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, delivery_status,
                                promised_date, stock_entry_date) VALUES
            (1, {URUN_P}, 10, 'AD', 10, 100, 'OK', '2024-01-20', '2024-01-15'),
            (2, {URUN_P}, 10, 'AD', 12, 120, 'OK', '2024-06-15', '2024-06-25'),
            (3, {URUN_Q}, 1, 'AD', 10, 10, 'Bekliyor', '2024-09-20', NULL),
            (4, {URUN_P}, 10, 'AD', 20, 200, 'OK', '2024-03-20', '2024-03-18'),
            (5, {URUN_P}, 10, 'AD', 15, 150, 'OK', '2025-02-20', '2025-03-02'),
            (6, {URUN_P}, 1, 'AD', 11, 11, 'OK', NULL, NULL);
        INSERT INTO ledger_balances(supplier_id, company_id, cari_code, balance, currency, balance_tl, period) VALUES
            ({SUP_X}, {A}, 'CA', 5, 'TRY', 5, 'latest'), ({SUP_X}, {B}, 'CB', 50, 'TRY', 50, 'latest');
    """)
    c.commit()
    c.close()


@pytest.fixture
def adm(admin_client, db_path):
    _seed(db_path)
    return admin_client


KAPSAMLAR = [{}, {"year": 2024}, {"company_id": A}, {"year": 2024, "company_id": A}, {"year": 2025, "company_id": B}]


def _satir(d, key):
    return next(x for x in d["items"] if x["key"] == key)


def _icgoru(cl, tur, kimlik, **q):
    r = cl.get(f"/api/icgoru/{tur}/{kimlik}", params=q)
    assert r.status_code == 200, r.text
    return r.json()


def _liste_sup(cl, sid, **q):
    rows = cl.get("/api/suppliers/", params={**q, "page_size": 500}).json()["data"]
    return next((r for r in rows if r["id"] == sid), {"total_spend": None})


# ─── tedarikçi: kapsamlı sayı = sayfa sayısı ─────────────────────────────────────────────────────

@pytest.mark.parametrize("q", KAPSAMLAR)
def test_tedarikci_harcama_icgorusu_sayfayla_ayni(adm, q):
    d = _icgoru(adm, "tedarikci", SUP_X, **q)
    h = _satir(d, "harcama")
    sayfa = _liste_sup(adm, SUP_X, **q)["total_spend"]
    if sayfa is None:
        assert h["status"] == "hesaplanamaz" and h["value"] is None        # kapsamda sipariş yok → 0 yazılmaz
    else:
        assert h["value"] == pytest.approx(sayfa)


@pytest.mark.parametrize("q", KAPSAMLAR)
def test_tedarikci_otif_icgorusu_karneyle_ayni(adm, q):
    d = _icgoru(adm, "tedarikci", SUP_X, **q)
    karne = adm.get(f"/api/suppliers/{SUP_X}/scorecard", params=q).json().get("karne") or {}
    # karne 'Zamanında' (zamaninda_pct) = TEK OTIF tanımı (termin_ozeti); kapsamda kalemi yoksa satır hiç yok
    otif = next((x for x in d["items"] if x["key"] == "gercek_otif"), {"status": "yok"})
    if otif["status"] == "hesaplandi":
        assert otif["value"] == pytest.approx(karne.get("zamaninda_pct"))
    else:
        assert karne.get("zamaninda_pct") is None


def test_tedarikci_kapsamli_degerler(adm):
    k = _icgoru(adm, "tedarikci", SUP_X, year=2024, company_id=A)
    assert _satir(k, "harcama")["value"] == pytest.approx(520)          # 100 + 120 + 300 (USD 10 × 30)
    assert _satir(k, "doviz_payi")["value"] == pytest.approx(300 / 520 * 100, abs=1e-4)
    assert _satir(k, "acik_teslim")["value"] == pytest.approx(300)
    assert _satir(k, "gercek_otif")["value"] == pytest.approx(33.33, abs=0.01)
    g = _satir(k, "gecikme_gunu")
    assert g["basis"]["records"] == 3 and g["value"] == pytest.approx((10 + 143) / 2)   # veri tarihi A: 2025-02-10
    assert _satir(k, "fiyat_artis_hizi")["value"] == pytest.approx(((12 / 10) ** (30.4375 / 152) - 1) * 100, abs=1e-4)
    # tüm dönem (parametresiz) farklı — kapsam gerçekten uygulanıyor
    t = _icgoru(adm, "tedarikci", SUP_X)
    assert _satir(t, "harcama")["value"] == pytest.approx(870)
    assert _satir(t, "doviz_payi")["value"] == pytest.approx(300 / 870 * 100, abs=1e-4)


def test_tedarikci_kapsam_isaretleri(adm):
    k = _icgoru(adm, "tedarikci", SUP_X, year=2024, company_id=A)
    assert k["basis"]["kapsam"]["year"] == 2024 and k["basis"]["kapsam"]["company_id"] == A
    for x in k["items"]:
        assert isinstance(x["kapsam_uygulandi"], bool), x["key"]
        if not x["kapsam_uygulandi"]:
            assert x["kapsam_notu"], x["key"]                              # dürüst not: neden uygulanmadı
    uygulanan = {x["key"] for x in k["items"] if x["kapsam_uygulandi"]}
    assert {"harcama", "fiyat_artis_hizi", "teslim_dagilimi", "vade_dagilimi", "vade_firma_farki", "doviz_payi",
            "acik_teslim", "faturasiz", "gercek_otif", "gecikme_gunu", "teslim_guvenilirligi"} <= uygulanan
    # cari bakiye anlık durum: yıl uygulanmaz → kapsam_disi listesinde, notu var
    cari = _satir(k, "cari_bakiye")
    assert cari["kapsam_uygulandi"] is False and "yıl" in cari["kapsam_notu"]
    assert {x["key"] for x in k["basis"]["kapsam_disi"]} == {x["key"] for x in k["items"] if not x["kapsam_uygulandi"]}
    # yalnız firma kapsamında cari bakiye firma süzgeciyle uygulanır (5, B'nin 50'si girmez)
    f = _icgoru(adm, "tedarikci", SUP_X, company_id=A)
    assert _satir(f, "cari_bakiye")["value"] == pytest.approx(5) and _satir(f, "cari_bakiye")["kapsam_uygulandi"] is True


def test_parametresiz_yanit_aynen(adm):
    """Geri uyum: parametre yoksa kapsam alanları eklenmez (yanıt eskisiyle birebir)."""
    for tur, kimlik in (("tedarikci", SUP_X), ("urun", URUN_P), ("siparis", 1)):
        d = _icgoru(adm, tur, kimlik)
        assert "kapsam" not in d["basis"] and "kapsam_disi" not in d["basis"], tur
        assert all("kapsam_uygulandi" not in x for x in d["items"]), tur


# ─── ürün ────────────────────────────────────────────────────────────────────────────────────────

def test_urun_fiyat_egilimi_kapsamli(adm):
    k = _icgoru(adm, "urun", URUN_P, year=2024, company_id=A)
    e = _satir(k, "fiyat_egilimi")
    assert e["value"] == pytest.approx(20) and e["kapsam_uygulandi"] is True    # 10 → 12 (2024, A)
    t = _icgoru(adm, "urun", URUN_P)
    assert _satir(t, "fiyat_egilimi")["value"] == pytest.approx(50)            # 10 → 15 (tüm dönem)
    # tek kaynak kendi penceresiyle (veri tarihinden geriye N ay) → kapsam dışı, notlu
    tk = _satir(k, "tek_kaynak")
    assert tk["kapsam_uygulandi"] is False and tk["kapsam_notu"]
    # firma kapsamında firma karşılaştırması tek firmaya düşer → hesaplanamaz (uydurma sayı yok)
    assert _satir(k, "firma_fiyat")["status"] == "hesaplanamaz"


def test_siparis_kapsam_parametresi_kabul_edilir(adm):
    k = _icgoru(adm, "siparis", 2, year=2024, company_id=A)
    assert k["basis"]["kapsam"]["year"] == 2024
    assert all(isinstance(x["kapsam_uygulandi"], bool) for x in k["items"])


# ─── yetki ───────────────────────────────────────────────────────────────────────────────────────

def test_yetkisiz_firma_kapsami_403(adm):
    r = adm.post("/api/auth/users", json={"username": "izle_a", "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in adm.get("/api/auth/users").json() if u["username"] == "izle_a")
    _firma_ver(adm, uid, [A], tum=False)
    from app.main import app
    iz = TestClient(app)
    assert iz.post("/api/auth/login", json={"username": "izle_a", "password": "Gecici-1234"}).status_code == 200
    assert iz.post("/api/auth/change-password",
                   json={"old_password": "Gecici-1234", "new_password": "Izleyici-A-2026"}).status_code == 200
    for url in (f"/api/icgoru/tedarikci/{SUP_X}", f"/api/icgoru/urun/{URUN_P}", "/api/icgoru/siparis/1"):
        assert iz.get(url, params={"company_id": B}).status_code == 403, url
    # izinli kapsam (yalnız yıl): B'nin 200'ü harcamaya girmez
    k = _icgoru(iz, "tedarikci", SUP_X, year=2024)
    assert _satir(k, "harcama")["value"] == pytest.approx(520)


# ─── DENETİM-23 eki ──────────────────────────────────────────────────────────────────────────────

def test_onbellek_kapsamlari_karistirmaz(adm):
    """Bulgu 1: kapsamlı dizin önbellek anahtarı bozulursa (ör. kapsam anahtara girmezse) sıcak önbellek önceki kapsamın
    verisini döndürür. Sıra kapsamsız → 2024 → firma A → kapsamsız (+ birleşik kapsamlar): sıcak yanıt = soğuk yanıt."""
    import json
    from app.services.analytics import icgoru as I
    ent = [("tedarikci", SUP_X), ("urun", URUN_P), ("siparis", 2)]
    sira = [{}, {"year": 2024}, {"company_id": A}, {}, {"year": 2024, "company_id": A}, {"year": 2025, "company_id": B},
            {"company_id": A}, {}]
    js = lambda t, k, q: json.dumps(_icgoru(adm, t, k, **q), sort_keys=True, ensure_ascii=False)
    I.onbellek_temizle()
    sicak = [(t, k, q, js(t, k, q)) for q in sira for t, k in ent]
    for t, k, q, s in sicak:
        I.onbellek_temizle()
        assert js(t, k, q) == s, (t, k, q)
    # kapsamlar gerçekten ayrışıyor (anahtar karışsaydı farklı kapsam aynı yanıtı verirdi)
    I.onbellek_temizle()
    vs = {js("tedarikci", SUP_X, q) for q in ({}, {"year": 2024}, {"company_id": A}, {"year": 2024, "company_id": A})}
    assert len(vs) == 4


def _teklif_ekle(db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO quotes(internal_req_no, supplier_id, company_id, product_id, price, currency, quote_date) "
              f"VALUES('T-9', {SUP_X}, {A}, {URUN_P}, 9.5, 'TRY', '2025-01-05')")
    c.commit()
    c.close()


def test_teklif_kazanim_yil_kapsami_teklif_sayimina_uygulanir(adm, db_path):
    """Bulgu 2: kapsam yılında teklifi olmayan tedarikçi 'talep no'su yok' DEMEZ; tüm yılların tekliflerini SAYMAZ."""
    _teklif_ekle(db_path)
    k = _satir(_icgoru(adm, "tedarikci", SUP_X, year=2024), "teklif_kazanim")
    assert k["status"] == "hesaplanamaz"
    assert "bu dönemde" in k["reason"] and "talep no" not in k["reason"], k["reason"]
    assert k["basis"]["records"] == 0
    # firma kapsamı (B'nin teklifi yok) aynı kural
    assert "bu dönemde" in _satir(_icgoru(adm, "tedarikci", SUP_X, company_id=B), "teklif_kazanim")["reason"]
    # kapsamın yılında teklif var → sayım kapsamdan (1 satır), gerekçe kapsamdaki tekliflerle
    k25 = _satir(_icgoru(adm, "tedarikci", SUP_X, year=2025), "teklif_kazanim")
    assert "bu dönemde" not in (k25["reason"] or ""), k25
    assert "1 teklif satırı" in k25["basis"]["text"], k25["basis"]          # sayım kapsamdan (tüm yıllar değil)


def _iptal_siparis_ekle(db_path):
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate)
            VALUES (7, 'S-7', {A}, {SUP_X}, '2024-08-01', 'TRY', 1.0);
        INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, delivery_status,
            line_status) VALUES (7, {URUN_P}, 1, 'AD', 0, 0, 'OK', 'iptal');
    """)
    c.commit()
    c.close()


@pytest.mark.parametrize("q", KAPSAMLAR)
def test_harcama_siparis_sayisi_iptal_haric_sayfayla_ayni(adm, db_path, q):
    """Bulgu 3: harcama cümlesindeki sipariş sayısı 22-D tanımıyla (iptal kalem dışı; yalnız iptal kalemli sipariş
    sayılmaz) — tedarikçi listesinin order_count'u ile aynı. Parametresiz çağrı da bu tanımda."""
    import re
    _iptal_siparis_ekle(db_path)
    h = _satir(_icgoru(adm, "tedarikci", SUP_X, **q), "harcama")
    rows = adm.get("/api/suppliers/", params={**q, "page_size": 500}).json()["data"]
    sayfa = next((r["order_count"] for r in rows if r["id"] == SUP_X), None)
    if h["status"] != "hesaplandi":
        assert not sayfa
        return
    assert int(re.search(r": (\d+) sipariş", h["sentence"]).group(1)) == sayfa
