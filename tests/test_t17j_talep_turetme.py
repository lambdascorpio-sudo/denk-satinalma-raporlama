"""T17J — talep tarihi / talep eden sipariş dosyasında yoksa talep dökümünden (Talep No bağı, aynı firma).

karar 2026-09-30: Canias sipariş raporuna bu kolonlar eklenmez; analizler değeri talep kaydından alır. Kural
(app.filters.TALEP_TURETME_KURALI): dosya değeri doluysa O kazanır; boşsa bağlı taleplerin en erken tarihi / en çok
kalemi olan talep eden (eşitse ilk kalem); bağlı talep yoksa veri yok. Okuma anında türetilir → yükleme sırası önemsiz.
Veri uydurma.

Kurgu (U1 = firma 1, U2 = firma 2; onay 2026-02-10):
- S1 (U1): dosyada talep tarihi/eden YOK; kalemler T-1, T-2, T-2, (talepsiz) → tarih 2026-01-20 (T-1, en erken),
  eden 'Uyd Kisi B' (T-2, 2 kalem) → talep→onay 21 gün
- S2 (U1): dosyada 2026-02-01 / 'Uyd Kisi D', kalem T-1 → DOSYA kazanır: 9 gün, 'Uyd Kisi D'
- S3 (U2): dosyada yok, kalem T-9; T-9 yalnız U1'de → firma farklı, bağlanmaz → veri yok
- S4 (U1): dosyada yok, kalemin talep no'su yok → veri yok
"""
import sqlite3

import pytest

from app.database import get_db
from tests.test_firma_yetki_detektor import _kural_ver  # Tur 35-A: eski PUT /veri-yetkisi yerine profil düzenlemesi


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _siparisler(db_path):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'U1','Uydurma Firma 1'),(2,'U2','Uydurma Firma 2')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'Uyd Ted 1')")
    x("INSERT INTO products(id, code, name) VALUES(10,'UYD-10','Uydurma Vida')")
    # Tur 47 A (T5): "Talep→Sipariş" = sipariş tarihi − talep (eskiden onay − talep) → sipariş tarihi onayla aynı gün
    # verilir; beklenen talep → sipariş süreleri değişmez (bu dosya talep tarihi TÜRETMESİNİ sınar)
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, request_date, "
          "requestor, currency, exchange_rate, source) VALUES(?,?,?,1,'2026-02-10','2026-02-10',?,?,'TRY',1.0,'SA')")
    oi = ("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, req_no, "
          "stock_entry_date) VALUES(?,10,1,'ADET',10,10,?,'2026-02-20')")
    x(po, (1, 'UYD-S1', 1, None, None))
    for t in ('T-1', 'T-2', 'T-2', None):
        x(oi, (1, t))
    x(po, (2, 'UYD-S2', 1, '2026-02-01', 'Uyd Kisi D'))
    x(oi, (2, 'T-1'))
    x(po, (3, 'UYD-S3', 2, None, '  '))
    x(oi, (3, 'T-9'))
    x(po, (4, 'UYD-S4', 1, '', None))
    x(oi, (4, None))
    c.commit()
    c.close()


def _talepler(db_path):
    c = sqlite3.connect(db_path)
    rq = ("INSERT INTO requisitions(req_no, company_id, product_id, quantity, unit, request_date, requestor) "
          "VALUES(?,?,10,1,'ADET',?,?)")
    c.execute(rq, ('T-1', 1, '2026-01-20', 'Uyd Kisi A'))
    c.execute(rq, ('T-2', 1, '2026-01-25', 'Uyd Kisi B'))
    c.execute(rq, ('T-9', 1, '2026-01-01', 'Uyd Kisi Z'))     # yalnız U1'de — U2'nin S3'ü bağlanmamalı
    c.commit()
    c.close()


@pytest.fixture
def kur(admin_client, db_path):
    _siparisler(db_path)
    _talepler(db_path)
    return admin_client


def _lead(client):
    return client.get("/api/analytics/lead-time").json()


def test_talep_tarihi_talep_dokumunden_ve_dosya_kazanir(kur):
    d = _lead(kur)
    r2o = sorted((r["req_to_order"], r["request_date"]) for r in d["data"] if r["req_to_order"] is not None)
    # S1: 4 kalem × 21 gün (sipariş düzeyi değer), S2: 1 kalem × 9 gün (dosya kazanır); S3/S4 veri yok
    assert r2o == [(9, '2026-02-01')] + [(21, '2026-01-20')] * 4
    b = d["basis"]["talep_kaynagi"]["talep_tarihi"]
    assert (b["dosyadan_kalem"], b["talep_dokumunden_kalem"], b["veri_yok_kalem"]) == (1, 4, 2)


def test_talep_eden_en_cok_kalem_firma_icinde(kur):
    te = kur.get("/api/analytics/uyum").json()["talep_eden"]
    adlar = sorted((r["talep_eden"], r["company_id"], r["siparis"]) for r in te["rows"])
    assert adlar == [("Uyd Kisi B", 1, 1), ("Uyd Kisi D", 1, 1)]    # S3 (U2) T-9'a bağlanmaz
    assert te["basis"]["bos_alan_siparis"] == 2
    k = te["basis"]["talep_kaynagi"]
    assert (k["dosyadan_kalem"], k["talep_dokumunden_kalem"], k["veri_yok_kalem"]) == (1, 4, 2)


def test_esitlikte_ilk_kalemin_talebi(admin_client, db_path):
    _siparisler(db_path)
    _talepler(db_path)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET req_no='T-1' WHERE order_id=1 AND req_no IS NULL")   # T-1 ve T-2 ikişer kalem
    c.commit()
    c.close()
    conn = get_db()
    try:
        from app.filters import talep_eden_sql
        v = conn.execute(f"SELECT {talep_eden_sql()} FROM purchase_orders po WHERE po.id=1").fetchone()[0]
    finally:
        conn.close()
    assert v == "Uyd Kisi A"     # eşitlik: ilk kalemin (T-1) talebi


def test_talepler_sonra_yuklenince_de_calisir(admin_client, db_path):
    _siparisler(db_path)
    once = _lead(admin_client)
    assert [r["req_to_order"] for r in once["data"] if r["req_to_order"] is not None] == [9]   # yalnız dosyalı S2
    assert once["basis"]["talep_kaynagi"]["talep_tarihi"]["veri_yok_kalem"] == 6
    _talepler(db_path)                       # talepler SİPARİŞTEN SONRA (önbellek veri sürümüyle düşmeli)
    sonra = _lead(admin_client)
    assert sorted(r["req_to_order"] for r in sonra["data"] if r["req_to_order"] is not None) == [9, 21, 21, 21, 21]


def test_kapsam_olcumu_talep_dokumunu_sayar_analiz_kilidi_acilir(kur):
    conn = get_db()
    try:
        from app.services import capabilities as C
        std, _ = C._measure_standard(conn, None, None)
        kat = C.katalog(conn)
    finally:
        conn.close()
    assert (std["siparis.talep_tarihi"]["filled"], std["siparis.talep_tarihi"]["total"]) == (2, 4)
    assert (std["siparis.talep_eden"]["filled"], std["siparis.talep_eden"]["total"]) == (2, 4)
    sutun = kat["sutunlar"]
    sutun = {c["key"]: c for c in sutun} if isinstance(sutun, list) else sutun
    assert sutun["talep_tarihi"]["filled"] == 2 and sutun["talep_eden"]["filled"] == 2


def test_siparis_sureci_ve_karsilastir_ayni_turetme(kur):
    conn = get_db()
    try:
        from app.services.analytics import icgoru as I
        s1, s4 = I.siparis_sureci(conn, 1), I.siparis_sureci(conn, 4)
    finally:
        conn.close()
    talep = next(a for a in s1["adimlar"] if a["key"] == "talep")
    assert (talep["durum"], talep["tarih"]) == ("var", "2026-01-20")
    ara = next(a for a in s1["araliklar"] if a["key"] == "talep_onay")
    assert ara["gun"] == 21
    assert next(a for a in s4["adimlar"] if a["key"] == "talep")["durum"] == "veri_yok"
    k = kur.get("/api/karsilastir/kalem", params=[("id", 1), ("id", 5)]).json()
    to = next(r for r in k["satirlar"] if r.get("anahtar") == "talep_onay_gun")
    assert [h["deger"] for h in to["degerler"]] == [21, 9]


def test_skaler_ve_toplu_bicim_ayni(admin_client, db_path):
    """Tek kural iki biçim: skaler (tek siparişlik sorgu) = toplu (talep_bag_join) — eşitlik ve karışık talep dahil."""
    _siparisler(db_path)
    _talepler(db_path)
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
              "source) VALUES(5,'UYD-S5',1,1,'2026-02-10','TRY',1.0,'SA')")
    for t in ('T-2', 'T-1', 'T-1', 'T-2'):          # eşitlik: ilk kalem T-2 → 'Uyd Kisi B'
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, req_no) VALUES(5,10,1,?)", (t,))
    c.commit()
    c.close()
    from app.filters import talep_bag_join, talep_eden_sql, talep_tarihi_sql
    conn = get_db()
    try:
        skaler = conn.execute(f"SELECT po.id, {talep_tarihi_sql()}, {talep_eden_sql()} FROM purchase_orders po "
                              "ORDER BY po.id").fetchall()
        toplu = conn.execute(f"SELECT po.id, {talep_tarihi_sql(tj='tj')}, {talep_eden_sql(tj='tj')} "
                             f"FROM purchase_orders po {talep_bag_join()} ORDER BY po.id").fetchall()
    finally:
        conn.close()
    assert [tuple(r) for r in skaler] == [tuple(r) for r in toplu]
    assert tuple(toplu[4]) == (5, '2026-01-20', 'Uyd Kisi B')


# ── T17J ek (KAPI): alan süzgeci + sipariş listesi/CSV aynı türetmeyi kullanır; sütun yetkisi genişlemez ──────────
def _liste(client, **q):
    r = client.get("/api/orders/", params={"limit": 100, **q})
    assert r.status_code == 200, r.text
    return {x["order_no"]: (x["request_date"], x["requestor"]) for x in r.json()["data"]}


def test_suzgec_turetilmis_talep_eden_ile_suzer(kur):
    assert set(_liste(kur, f="talep_eden:Uyd Kisi B")) == {"UYD-S1"}          # yalnız dökümden gelen değer
    assert set(_liste(kur, f="talep_eden:Uyd Kisi D")) == {"UYD-S2"}          # dosya değeri
    assert set(_liste(kur, f="talep_eden:Uyd Kisi A")) == set()               # S2'nin talebi A ama dosya D kazanır
    assert set(_liste(kur, f="talep_eden:|")) == {"UYD-S3", "UYD-S4"}         # "(boş)" kovası = veri yok
    d = kur.get("/api/analytics/lead-time", params={"f": "talep_eden:Uyd Kisi B"}).json()
    assert sorted(r["req_to_order"] for r in d["data"]) == [21] * 4


def test_liste_ve_csv_turetilmis_deger_dosya_once(kur):
    assert _liste(kur) == {"UYD-S1": ("2026-01-20", "Uyd Kisi B"), "UYD-S2": ("2026-02-01", "Uyd Kisi D"),
                           "UYD-S3": (None, None), "UYD-S4": (None, None)}   # S3 boşluk = veri yok
    csv = kur.get("/api/orders/export/csv").content.decode("utf-8-sig")
    s1 = next(l for l in csv.splitlines() if l.startswith('"UYD-S1"'))
    assert '"2026-01-20"' in s1 and s1.endswith('"Uyd Kisi B"')
    s2 = next(l for l in csv.splitlines() if l.startswith('"UYD-S2"'))
    assert '"2026-02-01"' in s2 and s2.endswith('"Uyd Kisi D"')


def _izleyici(admin_client, kurallar):
    from fastapi.testclient import TestClient
    from app.main import app
    r = admin_client.post("/api/auth/users", json={"username": "izle_j", "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in admin_client.get("/api/auth/users").json() if u["username"] == "izle_j")
    _firma_ver(admin_client, uid, [], tum=True)
    _kural_ver(admin_client, uid, kurallar)
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": "izle_j", "password": "Gecici-1234"}).status_code == 200
    assert c.post("/api/auth/change-password", json={"old_password": "Gecici-1234",
                                                     "new_password": "Izle-J-Sifre-26"}).status_code == 200
    return c


def test_sutun_kurali_turetmeyle_genislemez(kur):
    """Kural talep_eden ∈ {Kisi B}: B yalnız talep dökümünde (S1'in türetilmiş değeri) → kural HAM değere bakar,
    izleyici hiçbir sipariş görmez (türetme yetkiyi genişletmez)."""
    c = _izleyici(kur, [{"field": "talep_eden", "values": ["Uyd Kisi B"]}])
    assert _liste(c) == {}
    assert _liste(c, f="talep_eden:Uyd Kisi B") == {}


def test_sutun_kurali_altinda_turetilmis_deger_sizmaz(kapali_tablolar, kur, db_path):
    """Başka alanda kural (evrak tipi): siparişler görünür ama talepler kapsam dışı → türetilmiş talep tarihi/eden
    ne yanıtta ne süzgeçte görünür; dosya değeri (S2) aynen görünür."""
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    c0 = sqlite3.connect(db_path)
    c0.execute("UPDATE purchase_orders SET order_type='PO001'")
    c0.commit()
    c0.close()
    c = _izleyici(kur, [{"field": "evrak_tipi", "values": ["PO001"]}])
    liste = _liste(c)
    assert liste["UYD-S1"] == (None, None) and liste["UYD-S2"] == ("2026-02-01", "Uyd Kisi D")
    assert _liste(c, f="talep_eden:Uyd Kisi B") == {}
    lt = c.get("/api/analytics/lead-time").json()
    assert sorted(r["req_to_order"] for r in lt["data"] if r["req_to_order"] is not None) == [9]
    csv = c.get("/api/orders/export/csv").content.decode("utf-8-sig")
    assert "Uyd Kisi B" not in csv and "2026-01-20" not in csv


def test_liste_yanit_sutunlari_degismedi(kur):
    """Dış sorgu (türetme yalnız çıkan satırda) iç sorgunun TÜM sütunlarını aynen taşır."""
    from app.routers.orders import ORDERS_FROM, ORDERS_SELECT
    conn = get_db()
    try:
        ham = [d[0] for d in conn.execute(f"{ORDERS_SELECT} {ORDERS_FROM} WHERE 0 GROUP BY po.id").description]
    finally:
        conn.close()
    r = kur.get("/api/orders/", params={"limit": 100}).json()["data"]
    # Mesaj 30 (KAPI kararı 1): satır katalog sütunlarını EK alan olarak taşır — mevcut alanlar aynı sırayla önde
    assert list(r[0].keys())[:len(ham)] == ham
    assert ham[-1] == "acik_items"     # Tur 47 I: açık kalem sayısı (metrikler.ACIK_KALEM) iç ve dış sorguda son sütun

# ── T17K: sipariş çekmecesi (GET /api/orders/{id}) liste ile AYNI türetmeyi kullanır; sütun yetkisi genişlemez ──────
def _cekmece(client, oid):
    r = client.get(f"/api/orders/{oid}")
    assert r.status_code == 200, r.text
    o = r.json()["order"]
    return o["request_date"], o["requestor"]


def test_cekmece_turetilmis_deger_dosya_once_liste_ile_ayni(kur):
    assert _cekmece(kur, 1) == ("2026-01-20", "Uyd Kisi B")      # dosyada yok → talep dökümü
    assert _cekmece(kur, 2) == ("2026-02-01", "Uyd Kisi D")      # dosya değeri kazanır
    assert _cekmece(kur, 3) == (None, None)                      # boşluk + başka firmanın talebi = veri yok
    assert _cekmece(kur, 4) == (None, None)                      # talep no yok = veri yok
    liste = _liste(kur)
    no = {1: "UYD-S1", 2: "UYD-S2", 3: "UYD-S3", 4: "UYD-S4"}
    assert {no[i]: _cekmece(kur, i) for i in no} == liste        # çekmece = liste (tek kural)


def test_cekmece_sutun_kurali_altinda_turetilmis_deger_sizmaz(kapali_tablolar, kur, db_path):
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    c0 = sqlite3.connect(db_path)
    c0.execute("UPDATE purchase_orders SET order_type='PO001'")
    c0.commit()
    c0.close()
    c = _izleyici(kur, [{"field": "evrak_tipi", "values": ["PO001"]}])
    assert _cekmece(c, 1) == (None, None)
    assert _cekmece(c, 2) == ("2026-02-01", "Uyd Kisi D")
    metin = c.get("/api/orders/1").text
    assert "Uyd Kisi B" not in metin and "2026-01-20" not in metin


def test_cekmece_talep_eden_kurali_disindaki_siparis_gorunmez(kur):
    c = _izleyici(kur, [{"field": "talep_eden", "values": ["Uyd Kisi B"]}])
    assert c.get("/api/orders/1").status_code == 404                  # kural HAM değere bakar
