"""Tur 45-B — çekmecelerde saklı ama gösterilmeyen alanların API parçası.

Teklif grubu ucu satıra teklif no (RFQ), kur, tedarikçi VKN; talep detayı teklif satırına ödeme koşulu, teslim günü,
son tarih; tedarikçi çekmecesi cari satırları (döviz borç/alacak/bakiye + para birimi + dönem + cari kodu, TOPLANMAZ).
Yetki: yeni alanlar gölge görünümden okunur — başka firmanın değeri sızmaz, sütun kuralı altında teklif/talep/cari
hiç dönmez (fail-closed)."""
import sqlite3

import pytest

from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil
from tests.test_t36b_talep_cekmece import A, B, T1, _seed as _seed36

KURAL = [{"field": "evrak_tipi", "values": ["PO001"]}]


def _seed(db_path):
    _seed36(db_path)
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        UPDATE quotes SET odeme_kosulu = '60 gun', teslim_gunu = 7, gecerlilik_tarihi = '2024-12-01'
            WHERE rfq_no = 'RFQ-1' AND supplier_id = 2;
        INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency,
                           exchange_rate, quote_date, odeme_kosulu, teslim_gunu, gecerlilik_tarihi)
        VALUES ('RFQ-45', 'D-45', 1, {A}, 3, 10.0, 50, 'AD', 'USD', 32.5, '2024-11-12', '30 gun', 5, '2024-11-30'),
               ('RFQ-46', 'D-45', 2, {A}, 3, 11.0, 50, 'AD', 'USD', 32.4, '2024-11-13', NULL, NULL, NULL);
        INSERT INTO ledger_balances(supplier_id, company_id, cari_code, debt, credit, balance, currency, debt_tl,
                                    credit_tl, balance_tl, period)
        VALUES (1, {A}, 'C-A-1', 100.0, 40.0, 60.0, 'USD', 3250.0, 1300.0, 1950.0, '2024-12-31'),
               (1, {A}, 'C-A-2', 500.0, 0.0, 500.0, 'TRY', 500.0, 0.0, 500.0, 'latest'),
               (1, {B}, 'GIZLI-CARI-B', 7777.0, 0.0, 7777.0, 'EUR', 9999.0, 0.0, 9999.0, '2024-12-31');
    """)
    from app.database import anahtar_tamamla
    anahtar_tamamla(c)
    c.commit()
    c.close()


@pytest.fixture
def adm(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _izleyici(admin, ad, firmalar=None, kurallar=(), ekranlar=("siparisler", "teklifler", "tedarikciler")):
    pid = _profil(admin, f"P-{ad}", firmalar, kurallar, ekranlar=list(ekranlar))
    _kullanici(admin, ad, pid)
    return _istemci(ad)


def _grup_anahtari(c):
    return next(x["key"] for x in c.get("/api/quotes/comparisons").json()["data"] if x["internal_req_no"] == "D-45")


# ── Teklif grubu ──────────────────────────────────────────────────────────────────────────────────────────

def test_grup_satiri_teklif_no_kur_vkn(adm):
    d = adm.get(f"/api/quotes/comparisons/{_grup_anahtari(adm)}").json()
    q = {r["rfq_no"]: r for r in d["quotes"]}
    assert set(q) == {"RFQ-45", "RFQ-46"}
    assert (q["RFQ-45"]["exchange_rate"], q["RFQ-45"]["supplier_vkn"]) == (32.5, "1")
    assert q["RFQ-45"]["ticari_sartlar"]["odeme_kosulu"] == "30 gun"
    assert q["RFQ-46"]["ticari_sartlar"]["teslim_gunu"] is None          # boş = null, uydurulmaz


def test_grup_sutun_kurali_altinda_teklif_no_donmez(kapali_tablolar, adm):
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    key = _grup_anahtari(adm)
    c = _izleyici(adm, "izle45_kural", [A], kurallar=KURAL)
    r = c.get(f"/api/quotes/comparisons/{key}")
    assert r.status_code == 404
    assert "RFQ-45" not in r.text and "32.5" not in r.text


def test_grup_baska_firma_kullanicisina_donmez(adm):
    key = _grup_anahtari(adm)
    c = _izleyici(adm, "izle45_b", [B])
    r = c.get(f"/api/quotes/comparisons/{key}")
    assert r.status_code == 404 and "RFQ-45" not in r.text


# ── Talep ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_talep_teklifinde_ticari_sartlar(adm):
    d = adm.get(f"/api/talepler/{T1}").json()
    tek = [q for g in d["teklif_gruplari"] for q in g["teklifler"]]
    t2 = next(q for q in tek if q["tedarikci_id"] == 2)
    assert (t2["teklif_no"], t2["odeme_kosulu"], t2["teslim_gunu"], t2["son_tarih"]) == ("RFQ-1", "60 gun", 7, "2024-12-01")
    t1 = next(q for q in tek if q["tedarikci_id"] == 1)
    assert (t1["odeme_kosulu"], t1["teslim_gunu"], t1["son_tarih"]) == (None, None, None)
    assert [k["satir_no"] for k in d["kalemler"]] == [1, 2, 3]


def test_talep_sutun_kurali_altinda_sart_donmez(kapali_tablolar, adm):
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    c = _izleyici(adm, "izle45_tkural", [A], kurallar=KURAL)
    r = c.get(f"/api/talepler/{T1}")
    assert r.status_code == 404 and "60 gun" not in r.text


# ── Tedarikçi cari satırları ──────────────────────────────────────────────────────────────────────────────

def test_cari_satirlari_doviz_toplanmaz(adm):
    d = adm.get("/api/suppliers/1").json()
    rows = d["cari_satirlari"]
    assert [(r["cari_code"], r["currency"]) for r in rows] == [("C-A-2", "TRY"), ("C-A-1", "USD"), ("GIZLI-CARI-B", "EUR")]
    usd = rows[1]                                                    # sıra: firma kodu, para birimi
    assert (usd["debt"], usd["credit"], usd["balance"], usd["period"], usd["company_code"]) == (100.0, 40.0, 60.0,
                                                                                             "2024-12-31", "A01")
    assert d["balance"]["debt_tl"] == 3250.0 + 500.0 + 9999.0          # TL toplamı mevcut ucun kuralı (değişmedi)


def test_cari_satirlari_firma_kapsami(adm):
    d = adm.get("/api/suppliers/1", params={"company_id": A}).json()
    assert {r["cari_code"] for r in d["cari_satirlari"]} == {"C-A-1", "C-A-2"}


def test_cari_satirlari_baska_firma_sizmaz(adm):
    c = _izleyici(adm, "izle45_ca", [A])
    r = c.get("/api/suppliers/1")
    assert r.status_code == 200
    assert {x["cari_code"] for x in r.json()["cari_satirlari"]} == {"C-A-1", "C-A-2"}
    assert "GIZLI-CARI-B" not in r.text and "7777" not in r.text


def test_cari_satirlari_sutun_kurali_altinda_bos_ve_kapsam_disi(adm):
    c = _izleyici(adm, "izle45_ckural", [A], kurallar=KURAL)
    r = c.get("/api/suppliers/1")
    assert r.status_code == 200
    d = r.json()
    assert d["cari_satirlari"] is None and d["kapsam_disi"]["balance"]["tur"] == "cari"   # boş liste değil
    assert "C-A-1" not in r.text
