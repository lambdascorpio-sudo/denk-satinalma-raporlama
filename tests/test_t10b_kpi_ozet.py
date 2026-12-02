"""Tur 10 T10B — KPI şeridi özetleri (`?ozet=true`): Siparişler ve Tedarikçiler liste uçları.
Uydurma fixture test_m1_api._seed (gerçek veri YOK). Firma A (company_id=1):
  tutar = 30+30+40(USD×40)+70+1+90+90+60 bin = 411.000 TL · P4 kur 1,0 = kur yok (tutara girmez, sayılır)
  teslim: P3 'Hiç', diğer 8 kalem 'OK' → 8 / 9 · tek kaynak u1 (X, 60.000).
"""
import sqlite3

from fastapi.testclient import TestClient

from tests.test_m1_api import _seed


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _oz(c, q):
    return c.get(f"/api/orders/?page_size=1&ozet=true&{q}").json()["ozet"]


def test_siparis_ozeti_tam_kume_ve_kur_kurali(admin_client, db_path):
    _seed(db_path)
    o = _oz(admin_client, "company_id=1")
    assert (o["siparis"], o["kalem"], o["tedarikci"]) == (9, 9, 3)
    assert o["tutar_try"] == 411000                      # kursuz P4 tutara girmez
    assert o["kur_yok_kalem"] == 1                       # ... ama sayılır
    assert (o["teslim_ok_kalem"], o["teslim_bilinen_kalem"]) == (8, 9)
    assert o["teslim_pay_pct"] == round(8 / 9 * 100, 2)
    ay = {a["ay"]: a["tutar_try"] for a in o["aylik"]}
    assert ay["2025-06"] == 131000 and ay["2023-01"] == 90000
    assert ay["2025-05"] is None                         # o ayın tek kalemi kursuz → None, 0 değil
    assert "kur" in o["basis"]["tutar_try"]


def test_siparis_ozeti_sekme_suzgecini_izler(admin_client, db_path):
    _seed(db_path)
    o = _oz(admin_client, "company_id=1&gecikmis=true")
    assert (o["siparis"], o["kalem"], o["tutar_try"]) == (1, 1, 40000)
    body = admin_client.get("/api/orders/?page_size=1&ozet=true&company_id=1&gecikmis=true").json()
    assert body["total"] == o["siparis"]                 # sayaç ve kart aynı küme (PUAN karar 6)


def test_siparis_ozeti_veri_yokken_null(admin_client, db_path):
    _seed(db_path)
    o = _oz(admin_client, "year=1990")
    assert (o["kalem"], o["tutar_try"], o["teslim_pay_pct"], o["aylik"]) == (0, None, None, [])


def test_siparis_ozeti_istenmezse_yok(admin_client, db_path):
    _seed(db_path)
    assert "ozet" not in admin_client.get("/api/orders/?page_size=1").json()


def test_tedarikci_ozeti(admin_client, db_path):
    _seed(db_path)
    o = admin_client.get("/api/suppliers/?page_size=1&ozet=true&company_id=1").json()["ozet"]
    assert o["aktif_tedarikci"] == 3
    assert (o["ilk_n_try"], o["toplam_try"], o["ilk_n_pay_pct"], o["ilk_n_tedarikci"]) == (411000, 411000, 100.0, 3)
    assert o["tek_kaynak"] == {"urun": 1, "tedarikci": 1, "tutar_try": 60000, "kur_yok_kalem": 0}
    assert o["kur_yok_kalem"] == 1                                # P4 (USD, kur 1,0): paya girmez, sayılır
    # yönetici, firma seçmeden: B'nin Z siparişi u1'e ikinci kaynak → tek kaynak yok
    o2 = admin_client.get("/api/suppliers/?page_size=1&ozet=true").json()["ozet"]
    assert o2["tek_kaynak"] == {"urun": 0, "tedarikci": 0, "tutar_try": None, "kur_yok_kalem": 0}
    assert o2["toplam_try"] == 416000


def test_tedarikci_ozeti_veri_yokken_null(admin_client, db_path):
    _seed(db_path)
    o = admin_client.get("/api/suppliers/?page_size=1&ozet=true&year=1990").json()["ozet"]
    assert (o["aktif_tedarikci"], o["ilk_n_pay_pct"], o["toplam_try"], o["ilk_n_try"]) == (0, None, None, None)


def test_ozetler_firma_yetkisine_uyar(admin_client, db_path):
    _seed(db_path)
    r = admin_client.post("/api/auth/users", json={"username": "iz_t10b", "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200
    uid = next(u["id"] for u in admin_client.get("/api/auth/users").json() if u["username"] == "iz_t10b")
    _firma_ver(admin_client, uid, [1], tum=False)
    from app.main import app
    iz = TestClient(app)
    iz.post("/api/auth/login", json={"username": "iz_t10b", "password": "Gecici-1234"})
    iz.post("/api/auth/change-password", json={"old_password": "Gecici-1234", "new_password": "Izleyici-T10b-2026"})
    o = _oz(iz, "")
    assert (o["siparis"], o["tutar_try"]) == (9, 411000)          # B'nin P10'u (5.000) yok
    t = iz.get("/api/suppliers/?page_size=1&ozet=true").json()["ozet"]
    assert t["toplam_try"] == 411000
    assert t["tek_kaynak"]["urun"] == 1                          # izleyici için u1 tek kaynak


def test_teklif_ozeti_siparise_baglanamayan_grup(admin_client, db_path):
    from tests.test_teklif import _seed as teklif_seed
    teklif_seed(db_path)
    s = admin_client.get("/api/quotes/summary").json()
    liste = admin_client.get("/api/quotes/comparisons", params={"page_size": 500}).json()["data"]
    beklenen = sum(1 for g in liste if g["link_status"] == "no_order")
    assert beklenen >= 1                                          # G4 (F2, T1): siparişi yok
    assert s["groups_no_order"] == beklenen
    s25 = admin_client.get("/api/quotes/summary", params={"year": 2025}).json()
    l25 = admin_client.get("/api/quotes/comparisons", params={"page_size": 500, "year": 2025}).json()["data"]
    assert s25["groups_no_order"] == sum(1 for g in l25 if g["link_status"] == "no_order")


# ── Tur 10 T10B3 — taze göz denetimi (DENETIM-T10B) bulguları ─────────────────────────────────────────────────
OI = ("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status, "
      "invoice_status, stock_entry_date) VALUES(?,?,?,?,?,?,?,?)")
PO = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
      "source) VALUES(?,?,?,?,?,?,?,'SA')")


def _ek(db_path, pos=(), items=()):
    c = sqlite3.connect(db_path)
    for r in pos:
        c.execute(PO, r)
    for r in items:
        c.execute(OI, r)
    c.commit()
    c.close()


def test_faturasiz_tutari_risk_gec_faturalama_ile_ayni_kume(admin_client, db_path):
    """B1: kartın tutarı faturasız siparişin TÜM kalemleri değil, yalnız faturası gelmemiş kalemleri (Risk tanımı)."""
    _seed(db_path)
    # P2'ye faturalı ikinci kalem (5.000) — eski hesap bunu da toplardı; P4'e (USD, kur yok) faturasız kalem
    _ek(db_path, items=[(2, 3, 1, 5000, 5000, 'OK', 'OK', '2025-03-20'), (4, 2, 1, 700, 700, 'OK', 'Hiç', '2025-05-10')])
    for q in ("company_id=1", ""):
        o = _oz(admin_client, f"faturasiz=true&{q}")
        risk = admin_client.get(f"/api/analytics/risk?{q}").json()
        li_top, li = risk["totals"]["late_invoice_suppliers"], risk["basis"]["late_invoice_suppliers"]
        f = o["faturasiz"]
        assert f["kalem"] == li_top["item_count"] == li["item_count"]
        assert f["tutar_try"] == li_top["amount"] == li["total_amount"]
        assert f["kur_yok_kalem"] == li["missing_rate"]
        assert o["siparis"] == admin_client.get(f"/api/orders/?page_size=1&faturasiz=true&{q}").json()["total"]
    o = _oz(admin_client, "faturasiz=true&company_id=1")
    assert (o["faturasiz"]["kalem"], o["faturasiz"]["tutar_try"], o["faturasiz"]["kur_yok_kalem"]) == (3, 31000, 1)
    assert o["tutar_try"] == 36000                        # siparişlerin tüm kalemleri — kart artık bunu yazmaz
    assert "Geç faturalama" in o["basis"]["faturasiz"] or "faturası gelmemiş" in o["basis"]["faturasiz"]


def test_faturasiz_tutari_veri_yokken_null(admin_client, db_path):
    _seed(db_path)
    f = _oz(admin_client, "faturasiz=true&year=1990")["faturasiz"]
    assert f == {"kalem": 0, "tutar_try": None, "kur_yok_kalem": 0}


def test_teslim_payi_paydasi_durumu_bos_kalemi_disarda_birakir(admin_client, db_path):
    """B4/M3: durumu boş kalem ne pay ne paydadır — payda 'tüm kalem' olursa KIRMIZI."""
    _seed(db_path)
    _ek(db_path, items=[(1, 2, 1, 100, 100, None, 'OK', None)])
    o = _oz(admin_client, "company_id=1")
    assert (o["kalem"], o["teslim_ok_kalem"], o["teslim_bilinen_kalem"]) == (10, 8, 9)
    assert o["teslim_pay_pct"] == round(8 / 9 * 100, 2)


def test_ilk_n_paydasi_tedarikcisi_bos_kalemi_icerir(admin_client, db_path):
    """B4/M5: pay paydası = tüm kur çevrimli harcama (tedarikçisi boş kalem dahil)."""
    _seed(db_path)
    _ek(db_path, pos=[(11, 'P11', 1, None, '2025-06-10', 'TRY', 1.0)], items=[(11, 2, 1, 9000, 9000, 'OK', 'OK', None)])
    o = admin_client.get("/api/suppliers/?page_size=1&ozet=true&company_id=1").json()["ozet"]
    assert (o["ilk_n_try"], o["toplam_try"], o["aktif_tedarikci"]) == (411000, 420000, 3)
    assert o["ilk_n_pay_pct"] == round(411000 / 420000 * 100, 2)


def test_tedarikci_ozeti_kur_yok_sayar(admin_client, db_path):
    """B3: ilk N / toplam / tek kaynak tutarı kursuz kalemi dışlar → 'kur yok N' döner (ORTAK-KURALLAR para kuralı)."""
    _seed(db_path)
    # u1'e X'ten kursuz (USD, kur boş) üçüncü sipariş: u1 hâlâ tek kaynak, tutarı 60.000 kalır, 1 kalem kur yok
    _ek(db_path, pos=[(12, 'P12', 1, 1, '2025-06-10', 'USD', None)], items=[(12, 1, 1, 500, 500, 'OK', 'OK', None)])
    o = admin_client.get("/api/suppliers/?page_size=1&ozet=true&company_id=1").json()["ozet"]
    assert o["kur_yok_kalem"] == 2                                 # P4 + P12
    assert o["tek_kaynak"] == {"urun": 1, "tedarikci": 1, "tutar_try": 60000, "kur_yok_kalem": 1}
    assert o["toplam_try"] == 411000
    bos = admin_client.get("/api/suppliers/?page_size=1&ozet=true&year=1990").json()["ozet"]
    assert bos["kur_yok_kalem"] == 0


def test_teklif_ozeti_bolunmus_siparis_baglanamadi_sayilmaz(admin_client, db_path):
    """B4/M10: bölünmüş siparişli (iki tedarikçiye) grup bağlı sayılır; 'siparişe bağlanamadı'ya girmez."""
    from tests.test_teklif import _seed as teklif_seed
    teklif_seed(db_path)
    once = admin_client.get("/api/quotes/summary").json()
    c = sqlite3.connect(db_path)
    for sup, price in ((1, 10), (2, 11)):
        c.execute("INSERT INTO quotes(company_id, internal_req_no, product_id, supplier_id, price, quantity, currency, "
                  "quote_date) VALUES(1,'T9',10,?,?,1,'TL','2025-08-01')", (sup, price))
    for oid, sup in ((91, 1), (92, 2)):
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
                  "internal_req_no) VALUES(?,?,1,?,'2025-08-05','TL','T9')", (oid, f"S{oid}", sup))
        c.execute("INSERT INTO order_items(order_id, product_id, unit_price, quantity, amount_excl_tax) "
                  "VALUES(?,10,10,1,10)", (oid,))
    c.commit()
    c.close()
    liste = admin_client.get("/api/quotes/comparisons", params={"page_size": 500}).json()["data"]
    assert [g["link_status"] for g in liste if g["internal_req_no"] == "T9"] == ["split_order"]
    sonra = admin_client.get("/api/quotes/summary").json()
    assert sonra["total_groups"] == once["total_groups"] + 1
    assert sonra["groups_no_order"] == once["groups_no_order"]


def test_siparis_ozeti_sayilar_iptal_disi_ozet_ile_ayni(admin_client, db_path):
    """Tam veri denetimi H1 (2026-10-02): şerit sipariş/kalem/tedarikçi/teslim payı iptal kalemi saymaz — Özet'le tek
    tanım (M.siparis_sayisi_sql / kalem_sayisi_sql). Yalnız iptal kalemli sipariş hiç sayılmaz."""
    _seed(db_path)
    once = _oz(admin_client, "company_id=1")
    c = sqlite3.connect(db_path)
    oid, sid = c.execute("SELECT id, supplier_id FROM purchase_orders WHERE company_id=1 ORDER BY id LIMIT 1").fetchone()
    c.execute("INSERT INTO purchase_orders(order_no, company_id, supplier_id, approval_date, currency, exchange_rate,"
              " source, order_key) VALUES('IPT-1', 1, 999, '2025-06-10', 'TRY', 1.0, 'SA', 'IPT-1')")
    yeni = c.execute("SELECT id FROM purchase_orders WHERE order_no='IPT-1'").fetchone()[0]
    c.execute("INSERT INTO suppliers(id, name) VALUES(999, 'Uyd Iptal Ted')")
    for o in (oid, yeni):
        c.execute("INSERT INTO order_items(order_id, quantity, unit_price, amount_excl_tax, delivery_status, line_status)"
                  " VALUES(?, 1, 5, 5, 'Hiç', 'iptal')", (o,))
    c.commit()
    c.close()
    o = _oz(admin_client, "company_id=1")
    assert (o["siparis"], o["kalem"], o["tedarikci"]) == (once["siparis"], once["kalem"], once["tedarikci"])
    assert (o["teslim_ok_kalem"], o["teslim_bilinen_kalem"], o["kur_yok_kalem"]) == \
        (once["teslim_ok_kalem"], once["teslim_bilinen_kalem"], once["kur_yok_kalem"])
