"""T16B (KAPI, karar 2026-09-29) — "Satınalma / Satınalma dışı (SA/SD)" sipariş ayrımı kalktı.

Tek veri türü `orders`; eski API/kayıt değerleri (`orders_sa`, `orders_sd`) geriye uyumlu → `orders`. Sipariş ayrımı
gerekiyorsa Sipariş Tipi (`order_type`, süzgeç `evrak_tipi`). Göç: eski 'SD' satırı 'SA'ya çevrilir; aynı firma+numara
SA'da da varsa çevrilmez → anahtarsız + `anahtar_cakisma=1` (silme/birleştirme YOK). Veri uydurma.
"""
import json
import sqlite3

import pytest

from app import database
from app.services.importer import DATA_TYPES, VERI_TURU_TAKMA, veri_turu

BASLIK = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme/Hizmet Adı", "Sipariş Tipi", "Tutar (KDV Hariç)"]
ESLEME = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "order_type": 4,
          "amount_excl_tax": 5}


def _metin(satirlar):
    return "\n".join("\t".join(str(v) for v in r) for r in [BASLIK] + satirlar)


def _yapistir(c, satirlar, data_type="orders"):
    r = c.post("/api/import/paste/apply", json={
        "metin": _metin(satirlar), "ilk_satir_baslik": True, "data_type": data_type, "mapping": ESLEME,
        "mode": "merge", "match_key": "order_no", "dry_run": False, "binlik_nokta": False})
    assert r.status_code == 200, r.text[:500]
    assert r.json()["errors"] == [], r.json()["errors"]
    return r.json()


def _db(db_path):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    return c


# ─── 1. Tek tür + eski adlar geriye uyumlu ────────────────────────────────────

def test_tek_siparis_turu_ve_takma_ad():
    assert "orders" in DATA_TYPES and "orders_sa" not in DATA_TYPES and "orders_sd" not in DATA_TYPES
    assert DATA_TYPES["orders"]["label"] == "Siparişler"
    assert VERI_TURU_TAKMA == {"orders_sa": "orders", "orders_sd": "orders"}
    assert [veri_turu(x) for x in ("orders_sa", "orders_sd", "orders", "quotes", None)] == \
        ["orders", "orders", "orders", "quotes", None]
    metin = json.dumps({k: v["label"] for k, v in DATA_TYPES.items()}, ensure_ascii=False)
    assert "Satınalma" not in metin and "(SA)" not in metin and "(SD)" not in metin


def test_data_types_ucu_tek_siparis_turu(admin_client):
    j = admin_client.get("/api/import/data-types").json()
    assert "orders" in j and not {"orders_sa", "orders_sd"} & set(j)


@pytest.mark.parametrize("eski", ["orders_sa", "orders_sd"])
def test_eski_istemci_yapistirma_ayni_siparise_yazar(admin_client, db_path, eski):
    _yapistir(admin_client, [["UYD-1", "01", "Uyd Ted", "Uyd Vida", "TIP-A", "100"]], data_type=eski)
    _yapistir(admin_client, [["UYD-1", "01", "Uyd Ted", "Uyd Vida", "TIP-A", "120"]])
    c = _db(db_path)
    try:
        po = [dict(r) for r in c.execute("SELECT source, order_type FROM purchase_orders WHERE order_no='UYD-1'")]
        turler = [r[0] for r in c.execute("SELECT data_type FROM import_runs ORDER BY id")]
    finally:
        c.close()
    assert po == [{"source": "SA", "order_type": "TIP-A"}]          # tek kayıt, eski istemci ayrı kayıt açmadı
    assert turler == ["orders", "orders"]
    runs = admin_client.get("/api/import/runs", params={"tur": eski}).json()
    assert runs["toplam"] == 2


def test_eski_ad_sablon_ve_kayitli_esleme(admin_client):
    yeni = admin_client.get("/api/import/template/orders")
    for eski in ("orders_sa", "orders_sd"):
        r = admin_client.get(f"/api/import/template/{eski}")
        assert r.status_code == 200 and r.headers["content-disposition"] == yeni.headers["content-disposition"]
    r = admin_client.post("/api/settings/templates", json={"name": "Uyd Profil", "data_type": "orders_sd",
                                                           "mapping": {"order_no": "SIP"}})
    assert r.status_code == 200, r.text
    lst = admin_client.get("/api/settings/templates").json()
    assert [(t["name"], t["data_type"]) for t in lst] == [("Uyd Profil", "orders")]


def test_degistir_modu_tum_siparisleri_kapsar(admin_client, db_path):
    _yapistir(admin_client, [["UYD-1", "01", "Uyd Ted", "Uyd Vida", "TIP-A", "100"]])
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET source='SD'")          # eski kaynakla kalmış kayıt
    c.commit()
    c.close()
    r = admin_client.post("/api/import/paste/apply", json={
        "metin": _metin([["UYD-2", "01", "Uyd Ted", "Uyd Vida", "TIP-B", "5"]]), "ilk_satir_baslik": True,
        "data_type": "orders", "mapping": ESLEME, "mode": "replace", "replace_onay": True, "match_key": "order_no", "dry_run": False,
        "binlik_nokta": False})
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db_path)
    try:
        assert [x[0] for x in c.execute("SELECT order_no FROM purchase_orders")] == ["UYD-2"]
    finally:
        c.close()


# ─── 2. Sipariş tipi süzgeci (ayrım buradan) ─────────────────────────────────

def test_siparis_tipi_suzgeci_liste_ve_ozet(admin_client):
    _yapistir(admin_client, [["UYD-1", "01", "Uyd Ted", "Uyd Vida", "TIP-A", "100"],
                             ["UYD-2", "01", "Uyd Ted", "Uyd Vida", "TIP-B", "40"],
                             ["UYD-3", "01", "Uyd Ted", "Uyd Vida", "TIP-B", "60"]])
    tipler = {r["order_type"]: r["order_count"] for r in admin_client.get("/api/orders/types/list").json()}
    assert tipler == {"TIP-A": 1, "TIP-B": 2}                     # değerler veriden
    lst = admin_client.get("/api/orders/", params={"f": "evrak_tipi:TIP-B"}).json()
    assert lst["total"] == 2
    kpi = admin_client.get("/api/analytics/kpis", params={"f": "evrak_tipi:TIP-B"}).json()
    kpi_hepsi = admin_client.get("/api/analytics/kpis").json()
    assert kpi != kpi_hepsi


# ─── 3. Göç ───────────────────────────────────────────────────────────────────

def _eski_veri(db_path):
    """init_db sonrası ham SQL ile eski (T16B öncesi) durum: SA + SD siparişleri, eski tür adlı kayıtlar."""
    database.init_db()
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'U1','Uyd Firma 1'),(2,'U2','Uyd Firma 2')")
    po = "INSERT INTO purchase_orders(id, order_no, company_id, source, order_type) VALUES(?,?,?,?,?)"
    for r in [(10, 'PO-1', 1, 'SD', 'TIP-A'),     # aynı firma+numara SA'da da var → çevrilmez, işaretlenir
              (11, 'PO-1', 1, 'SA', 'TIP-A'),
              (12, 'PO-2', 1, 'SD', 'TIP-B'),     # tek → çevrilir
              (13, 'PO3', 1, 'SA', None),
              (14, 'PO 3', 1, 'SD', None),        # numara anahtarı (boşluksuz) SA ile aynı → çevrilmez, işaretlenir
              (15, 'PO-1', 2, 'SD', None)]:       # başka firmada aynı numara → çevrilir
        x(po, r)
    x("INSERT INTO import_templates(name, data_type, mapping) VALUES('Uyd P','orders_sa','{}'),"
      "('Uyd P','orders_sd','{}'),('Uyd Q','orders_sd','{}')")
    x("INSERT INTO import_runs(kaynak_tur, data_type, dry_run) VALUES('pano','orders_sa',0),('pano','orders_sd',1)")
    x("INSERT INTO ogrenilen_basliklar(baslik_anahtari, alan, veri_turu, olumlu) VALUES"
      "('sip no','order_no','orders_sa',1),('sip no','order_no','orders_sd',0),('belge','order_no','orders_sd',1)")
    c.commit()
    c.close()


def _dokum(db_path):
    c = sqlite3.connect(db_path)
    try:
        return {t: c.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall()
                for t in ("purchase_orders", "import_templates", "import_runs", "ogrenilen_basliklar", "settings")}
    finally:
        c.close()


def test_goc_sd_cevirir_cakisani_isaretler_idempotent(db_path, admin_client):
    _eski_veri(db_path)
    database.init_db()                                         # göç
    c = _db(db_path)
    try:
        po = {r["id"]: (r["source"], r["order_key"], r["anahtar_cakisma"]) for r in c.execute(
            "SELECT id, source, order_key, anahtar_cakisma FROM purchase_orders")}
        ozet = json.loads(c.execute("SELECT value FROM settings WHERE key='goc_t16b'").fetchone()[0])
        sablon = sorted(tuple(r) for r in c.execute("SELECT name, data_type FROM import_templates"))
        runs = [r[0] for r in c.execute("SELECT data_type FROM import_runs ORDER BY id")]
        ogr = sorted(tuple(r) for r in c.execute("SELECT baslik_anahtari, veri_turu, olumlu FROM ogrenilen_basliklar"))
        assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert database.anahtar_uyumsuz_say(c) == 0
    finally:
        c.close()
    assert po[11] == ("SA", "PO-1", 0) and po[10] == ("SD", None, 1)        # SA kaydı anahtarı korur
    assert po[12] == ("SA", "PO-2", 0) and po[15] == ("SA", "PO-1", 0)
    assert po[13] == ("SA", "PO3", 0) and po[14] == ("SD", None, 1)
    assert ozet == {"cevrilen": 2, "isaretlenen": 2}
    # UNIQUE(name, data_type): aynı adlı ikinci profil eski adla kalır — okurken 'orders'a çevrilir
    assert sablon == [("Uyd P", "orders"), ("Uyd P", "orders_sd"), ("Uyd Q", "orders")]
    assert runs == ["orders", "orders"]
    assert ogr == [("belge", "orders", 1), ("sip no", "orders", 1), ("sip no", "orders_sd", 0)]
    lst = admin_client.get("/api/settings/templates").json()
    assert {t["data_type"] for t in lst} == {"orders"}
    from app.services.tanima import ogrenme
    c = sqlite3.connect(db_path)
    try:
        assert ogrenme.yukle(c, "orders")["orders"]["sip no"] == {"order_no": 1}      # güncel ad kazanır
    finally:
        c.close()
    # işaretli kayıt Ayarlar'daki çakışma listesinde, sahibi SA kaydı
    cak = admin_client.get("/api/settings/anahtar-cakisma").json()
    sahip = {k["id"]: k["sahip_id"] for k in cak["kayitlar"] if k["tablo"] == "purchase_orders"}
    assert sahip == {10: 11, 14: 13}
    # idempotent: ikinci koşu hiçbir şeyi değiştirmez
    once = _dokum(db_path)
    database.init_db()
    assert _dokum(db_path) == once


def test_goc_bos_veritabaninda_iz_birakmaz(db_path):
    database.init_db()
    database.init_db()
    c = sqlite3.connect(db_path)
    try:
        assert c.execute("SELECT value FROM settings WHERE key='goc_t16b'").fetchone() is None
    finally:
        c.close()


def test_t25a_alan_kaynagi_geri_uyumlu_ek_anahtar(admin_client):
    """T25A EK: her alan `kaynak` taşır (dosya|baska_rapor|hesaplanir); etiket sunucudan; mevcut anahtarlar aynen."""
    j = admin_client.get("/api/import/data-types").json()
    for dt in j.values():
        for f in dt["fields"].values():
            assert f["kaynak"] in {"dosya", "baska_rapor", "hesaplanir"} and "label" in f and "required" in f
            assert (f["kaynak"] == "dosya") == ("kaynak_notu" not in f)
    o = j["orders"]["fields"]
    # fatura alanları sipariş raporunun KENDİSİNE eklenmesi istenen kolonlar (karar 2026-10-02): "bu raporda beklenen"
    assert {k for k, f in o.items() if f["kaynak"] == "baska_rapor"} == {"request_date", "requestor"}
    assert all(o[k]["kaynak"] == "dosya" for k in ("invoice_date", "waybill_no", "fatura_no", "fatura_tutari"))
    assert {k for k, f in o.items() if f["kaynak"] == "hesaplanir"} == {"approval_to_order_days"}
    assert o["request_date"]["baska_rapor_turu"] == "requisitions" and "Talep dökümü" in o["requestor"]["kaynak_notu"]
    assert not any(f["required"] for f in o.values() if f["kaynak"] != "dosya")   # zorunlu alan hep beklenen grupta
    assert all(f["kaynak"] == "dosya" for f in j["requisitions"]["fields"].values())
