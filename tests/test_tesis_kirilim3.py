"""Tur 77 P5: yönetici kural dışı + pazarlık kırılımları, uyum satırlarının tesis alanları. Tohum uydurma (`_seed`):
sipariş 1 karışık (A1 100 + A2 900000), 2 A2 800000, 3 atanmamış 700000, 5 B1 600000; A1/A2 firma A, B1 firma B."""
import sqlite3

import pytest

from app import yetki_profili as YP
from tests.test_firma_yetki_detektor import A
from tests.test_tesis_yetki_cekirdek import A1, A2, B1, _govde, _kisitli, _seed

KURAL = "/api/yonetici/kural-disi"
PAZARLIK = "/api/yonetici/pazarlik/1"
UYUM = "/api/analytics/uyum"
GERCEK_ONAY = "1 - O / 10.01.2025 10:00:00"


def _al(istemci, yol):
    r = istemci.get(yol)
    assert r.status_code == 200, r.text[:300]
    return r.json()


def _yaz(db_path, sql, *parametre):
    c = sqlite3.connect(db_path)
    c.execute(sql, parametre)
    c.commit()
    c.close()


def _kapi_kapat(db_path):
    _yaz(db_path, "UPDATE settings SET value = 'kapali' WHERE key = 'tesis_boyutu'")


def _kurallari_doldur(db_path):
    """Her sipariş onaylı, teklif penceresinden önce ve talep numaralı: kalemlerin tümü `teklifsiz` parçası."""
    _yaz(db_path, "UPDATE purchase_orders SET approval_info = ?, approval_date = '2025-01-15', internal_req_no = 'T-' || id",
         GERCEK_ONAY)
    _yaz(db_path, "UPDATE order_items SET req_no = 'T-' || order_id")
    # Teklif kilidi açılsın: en az bir kalem dökümdeki teklife bağlı. Sipariş 7 teklifli ve onaylı, kural dışına girmez.
    _yaz(db_path, "INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_type, currency, "
                  "exchange_rate, source, approval_info, internal_req_no) VALUES(7, 'UYD-7', ?, 1, '2025-03-10', 'PO001', 'TRY', 1.0, "
                  "'SA', ?, 'T-7')", A, GERCEK_ONAY)
    _yaz(db_path, "INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
                  "tesis_id, req_no) VALUES(7, 1, 1, 'AD', 10, 10, 10, ?, 'T-7')", A1)
    _yaz(db_path, "INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, "
                  "currency, quote_date, tesis_id) VALUES('RFQ-T7', 'T-7', 1, ?, 1, 10, 1, 'AD', 'TRY', '2025-03-01', ?)", A, A1)


def _kisitli_a1(admin):
    iz, _uid, pid = _kisitli(admin, "kisitli_k3", [A], tesisler=[A1], tesis_firmalari=[])
    g = _govde(admin, pid, tum_tesisler=False, tesisler=[A1], tesis_firmalari=[])
    g["ekranlar"] = sorted(set(g["ekranlar"]) | YP.GIZLI_EKRANLAR)
    r = admin.put(f"/api/auth/profiller/{pid}", json=g)
    assert r.status_code == 200, r.text
    return iz


def _kimlikler(satirlar):
    return {x["tesis_id"] for x in satirlar}


# ─── kural dışı ───────────────────────────────────────────────────────────────────────────────────────────────────────

def _kural_satirlari(istemci):
    r = _al(istemci, KURAL)
    assert r["status"] == "hesaplandi", r
    assert r["rows"], "bos liste gecti sayilmaz"
    return {x["order_id"]: x for x in r["rows"]}


def test_kural_disi_kirilim_toplami_satira_esit(admin_client, db_path):
    _seed(db_path)
    _kurallari_doldur(db_path)
    rows = _kural_satirlari(admin_client)
    for x in rows.values():
        assert sum(t["tutar_try"] for t in x["tesis_kirilimi"]) == pytest.approx(x["tutar_try"], abs=0.01)
        assert sum(t["kalem"] for t in x["tesis_kirilimi"]) == x["kalem"]
    assert {t["tesis_id"]: t["tutar_try"] for t in rows[1]["tesis_kirilimi"]} == {A1: 100.0, A2: 900000.0}
    assert [(t["tesis_id"], t["tesis"]) for t in rows[3]["tesis_kirilimi"]] == [(None, "Tesis atanmamış")]
    assert all(" / " in t["tesis"] for t in rows[1]["tesis_kirilimi"])


def test_kural_disi_kapi_kapali_kirilim_bos_sayi_birebir(admin_client, db_path):
    _seed(db_path)
    _kurallari_doldur(db_path)
    acik = _al(admin_client, KURAL)
    _kapi_kapat(db_path)
    kapali = _al(admin_client, KURAL)
    assert kapali["rows"] and all(x["tesis_kirilimi"] == [] for x in kapali["rows"])
    temiz = [{k: v for k, v in x.items() if k != "tesis_kirilimi"} for x in acik["rows"]]
    assert [{k: v for k, v in x.items() if k != "tesis_kirilimi"} for x in kapali["rows"]] == temiz
    for alan in ("teklifsiz", "onaysiz", "ikisi_yok", "toplam", "pay_pct"):
        assert kapali[alan] == acik[alan], alan


def test_kural_disi_kisitli_kullanici_obur_tesisi_gormez(admin_client, db_path):
    _seed(db_path)
    _kurallari_doldur(db_path)
    rows = _kural_satirlari(_kisitli_a1(admin_client))
    assert set(rows) == {1}
    assert _kimlikler(rows[1]["tesis_kirilimi"]) == {A1}
    assert rows[1]["tutar_try"] == 100.0


# ─── pazarlık ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_pazarlik_hacim_kirilimi_toplami_firmaya_esit(admin_client, db_path):
    _seed(db_path)
    h = _al(admin_client, PAZARLIK)["hacim"]
    firmalar = {f["company_id"]: f for f in h["firma_kirilimi"]}
    assert len(firmalar) == 2                                               # tedarikçi 1: A ve B
    for f in firmalar.values():
        assert sum(t["total_spend"] for t in f["tesis_kirilimi"]) == pytest.approx(f["total_spend"])
        assert sum(t["missing_rate_items"] for t in f["tesis_kirilimi"]) == f["missing_rate_items"]
    a = {t["tesis_id"]: t for t in firmalar[A]["tesis_kirilimi"]}
    assert a[A1]["total_spend"] == 100 and a[A2]["total_spend"] == 900000 and a[None]["total_spend"] == 700000
    assert a[A1]["order_count"] == 1 and a[A2]["order_count"] == 1          # karışık sipariş iki tesiste de sayılır
    assert a[None]["tesis"] == "Tesis atanmamış"
    assert sum(t["total_spend"] for t in h["tesis_kirilimi"]) == pytest.approx(h["toplam_try"])
    assert _kimlikler(h["tesis_kirilimi"]) == {A1, A2, B1, None}


def _kardes_tohumu(db_path):
    """Ürün 1: A'da tedarikçi 1'den A1 (100) ve yeni tarihli A2 (40); B'de 50. A satırı kardeş B'yle karşılaştırılır."""
    _yaz(db_path, "INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_type, currency, "
                  "exchange_rate, source) VALUES(6, 'UYD-6', ?, 1, '2025-04-01', 'PO001', 'TRY', 1.0, 'SA')", A)
    _yaz(db_path, "INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
                  "tesis_id) VALUES(6, 1, 1, 'AD', 40, 40, 40, ?)", A2)
    _yaz(db_path, "UPDATE order_items SET unit_price = 50, amount_excl_tax = 50, amount_incl_tax = 50 WHERE order_id = 5")


def test_pazarlik_kardes_kirilimi_kendi_son_kalemi(admin_client, db_path):
    _seed(db_path)
    _kardes_tohumu(db_path)
    k = _al(admin_client, PAZARLIK)["ekler"]["kardes"]["rows"]
    satir = next(x for x in k if x["product_id"] == 1 and x["firma_id"] == A)
    t = {x["tesis_id"]: x for x in satir["tesis_kirilimi"]}
    assert set(t) == {A1, A2}
    assert t[A1]["son_fiyat"] == 100 and t[A2]["son_fiyat"] == 40 and t[A2]["son_tarih"] == "2025-04-01"
    assert satir["son_fiyat"] == t[A2]["son_fiyat"] and sum(x["alim"] for x in t.values()) == 2


def test_pazarlik_kapi_kapali_kirilim_bos_sayi_birebir(admin_client, db_path):
    _seed(db_path)
    _kardes_tohumu(db_path)
    acik = _al(admin_client, PAZARLIK)["hacim"]
    _kapi_kapat(db_path)
    kapali = _al(admin_client, PAZARLIK)
    h = kapali["hacim"]
    assert h["tesis_kirilimi"] == [] and h["firma_kirilimi"] and all(f["tesis_kirilimi"] == [] for f in h["firma_kirilimi"])
    temiz = [{k: v for k, v in f.items() if k != "tesis_kirilimi"} for f in acik["firma_kirilimi"]]
    assert [{k: v for k, v in f.items() if k != "tesis_kirilimi"} for f in h["firma_kirilimi"]] == temiz
    assert h["toplam_try"] == acik["toplam_try"]
    kardes = kapali["ekler"]["kardes"]["rows"]
    assert kardes and all(x["tesis_kirilimi"] == [] for x in kardes)


def test_pazarlik_kisitli_kullanici_obur_tesisi_gormez(admin_client, db_path):
    _seed(db_path)
    h = _al(_kisitli_a1(admin_client), PAZARLIK)["hacim"]
    assert h["toplam_try"] == 100
    assert _kimlikler(h["tesis_kirilimi"]) == {A1}
    assert [_kimlikler(f["tesis_kirilimi"]) for f in h["firma_kirilimi"]] == [{A1}]
    assert "TESISA2ADI" not in str(h)


# ─── uyum satırları ───────────────────────────────────────────────────────────────────────────────────────────────────

def _onay_siniri(db_path, deger):
    _yaz(db_path, "INSERT INTO settings(key, value) VALUES('onay_siniri', ?) "
                  "ON CONFLICT(key) DO UPDATE SET value = excluded.value", deger)


def _uyum_tohumu(db_path):
    """Hiçbir sipariş onay kayıtlı değil; eşik sipariş 1'i (karışık), 2'yi (tek), 3'ü (atanmamış) listeye alır. Limit: aynı gün,
    aynı firma ve tedarikçi 1 ve 3 (parçalar sınırın altında, toplam üstünde) → karışık."""
    _yaz(db_path, "INSERT INTO settings(key, value) VALUES('uyum_onaysiz_esik_tl', '1') "
                  "ON CONFLICT(key) DO UPDATE SET value = excluded.value")
    _onay_siniri(db_path, "1000000")


def test_uyum_onaysiz_satiri_tek_karisik_atanmamis(admin_client, db_path):
    _seed(db_path)
    _uyum_tohumu(db_path)
    rows = {x["order_id"]: x for x in _al(admin_client, UYUM)["onaysiz"]["rows"]}
    assert (rows[1]["tesis_id"], rows[1]["tesis"], rows[1]["tesis_durumu"]) == (None, "Karışık", "karisik")
    assert (rows[2]["tesis_id"], rows[2]["tesis_durumu"]) == (A2, "tek") and " / " in rows[2]["tesis"]
    assert (rows[3]["tesis_id"], rows[3]["tesis"], rows[3]["tesis_durumu"]) == (None, None, None)


def test_uyum_yer_tutucu_satiri_tesis_tasir(admin_client, db_path):
    _seed(db_path)
    _yaz(db_path, "UPDATE purchase_orders SET approval_date = '2100-01-01' WHERE id = 2")
    rows = {x["order_id"]: x for x in _al(admin_client, UYUM)["yer_tutucu"]["rows"]}
    assert (rows[2]["tesis_id"], rows[2]["tesis_durumu"]) == (A2, "tek") and " / " in rows[2]["tesis"]


def test_uyum_limit_satiri_karisik_tek_tesis_yazmaz(admin_client, db_path):
    _seed(db_path)
    _uyum_tohumu(db_path)
    b = _al(admin_client, UYUM)["bolunmus"]
    satir = next(x for x in b["rows"] if x["siparisler"] == [1, 3])
    assert (satir["tesis_id"], satir["tesis"], satir["tesis_durumu"]) == (None, "Karışık", "karisik")
    assert satir["toplam_try"] == pytest.approx(1600100.0)


def test_uyum_limit_satiri_tek_tesis(admin_client, db_path):
    _seed(db_path)
    _uyum_tohumu(db_path)
    _yaz(db_path, "UPDATE order_items SET tesis_id = ? WHERE order_id IN (1, 3)", A2)
    b = _al(admin_client, UYUM)["bolunmus"]
    satir = next(x for x in b["rows"] if x["siparisler"] == [1, 3])
    assert (satir["tesis_id"], satir["tesis_durumu"]) == (A2, "tek") and " / " in satir["tesis"]


def test_uyum_kapi_kapali_alan_bos_sayi_birebir(admin_client, db_path):
    _seed(db_path)
    _uyum_tohumu(db_path)
    acik = _al(admin_client, UYUM)
    _kapi_kapat(db_path)
    kapali = _al(admin_client, UYUM)
    for bolum in ("onaysiz", "bolunmus"):
        assert kapali[bolum]["rows"], bolum
        assert all(x["tesis_id"] is None and x["tesis"] is None and x["tesis_durumu"] is None for x in kapali[bolum]["rows"])
        alanlar = ("tesis_id", "tesis", "tesis_durumu")
        assert ([{k: v for k, v in x.items() if k not in alanlar} for x in kapali[bolum]["rows"]]
                == [{k: v for k, v in x.items() if k not in alanlar} for x in acik[bolum]["rows"]])


def test_uyum_kisitli_kullanici_karisik_gormez_obur_tesis_yok(admin_client, db_path):
    _seed(db_path)
    _uyum_tohumu(db_path)
    rows = {x["order_id"]: x for x in _al(_kisitli_a1(admin_client), UYUM)["onaysiz"]["rows"]}
    assert set(rows) == {1}
    assert rows[1]["tesis_id"] == A1 and rows[1]["tutar_try"] == 100
    assert "TESISA2ADI" not in rows[1]["tesis"]
