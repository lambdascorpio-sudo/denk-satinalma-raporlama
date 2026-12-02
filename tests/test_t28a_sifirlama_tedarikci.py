"""Tur 28-A — "Veriyi sil" sonrası tedarikçiler kalıyor (karar, şirket PC). KADEME AĞIR (silme yüzeyi).
Dört türün tamamı (sipariş, talep, teklif, cari) uydurma veriyle yüklenir; ortak tedarikçiler: biri yalnız teklifte,
biri yalnız cari'de, biri hepsinde, biri yalnız siparişte. Her işlem ayrı veritabanında denenir ve kalan satırlar
tablo tablo ölçülür. Uydurma veri; gerçek firma/ürün adı yok."""
import io
import json
import os
import sqlite3

import openpyxl
import pytest

from app import database
from app.services import veri_yonetimi as vy

XLSX = "application/octet-stream"
PAROLA = "Test-Sifre-2026"

SH = ["Sipariş No", "Firma Kodu", "Firma Adı", "Tedarikçi Adı", "Malzeme Adı", "Tutar", "Onay Tarihi"]
SM = {"order_no": 0, "company_code": 1, "company_name": 2, "supplier_name": 3, "product_name": 4,
      "amount_excl_tax": 5, "approval_date": 6}
TH = ["Talep No", "Firma Kodu", "Malzeme Adı", "Tarih"]
TM = {"req_no": 0, "company_code": 1, "product_name": 2, "request_date": 3}
QH = ["Dahili Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Fiyat", "Teklif Tarihi"]
QM = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "price": 4, "quote_date": 5}
CH = ["Firma Kodu", "Cari Kod", "Cari Adı", "Bakiye"]
CM = {"company_code": 0, "cari_code": 1, "supplier_name": 2, "balance": 3}

# kullanıcı kuralı 2: sıfırlamada KALAN kullanıcı verisi (+ işlem sonrası veriden yeniden hesaplanan alan kaydı).
# Tur 28-A (karar 2026-10-02): firmalar ve firma yetkileri de kullanıcı alanıdır — sıfırlamada kalır.
KURAL2 = set(vy.SIFIRLAMADA_KALIR) | set(vy.TURETILMIS) | set(vy.SIFIRLAMADA_KORUNAN_ORTAK)
IZLENEN = ("purchase_orders", "order_items", "requisitions", "requisition_items", "quotes", "ledger_balances",
           "suppliers", "products", "companies", "product_categories", "user_companies")


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _xlsx(headers, rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def _yukle(c, headers, rows, mapping, data_type):
    r = c.post("/api/import/apply", files={"file": ("uyd.xlsx", _xlsx(headers, rows), XLSX)},
               data={"mapping_json": json.dumps(mapping), "data_type": data_type, "mode": "merge",
                     "replace_onay": "false", "dry_run": "false"})
    assert r.status_code == 200, r.text[:500]
    j = r.json()
    assert j["errors"] == [], j["errors"]
    return j


def _seed(c):
    _yukle(c, SH, [["S-1", "A1", "Uyd Firma A", "Uyd Ted Hepsi", "Uyd Vida", 100, "10.03.2024"],
                   ["S-2", "A1", "Uyd Firma A", "Uyd Ted Siparis", "Uyd Pul", 50, "11.04.2025"],
                   ["S-9", "B2", "Uyd Firma B", "Uyd Ted Hepsi", "Uyd Somun", 20, "01.02.2024"]], SM, "orders")
    _yukle(c, TH, [["T-1", "A1", "Uyd Vida", "01.03.2024"], ["T-2", "B2", "Uyd Talep Urun", "02.03.2025"]],
           TM, "requisitions")
    _yukle(c, QH, [["D-1", "A1", "Uyd Ted Hepsi", "Uyd Vida", 9.5, "01.03.2024"],
                   ["D-1", "A1", "Uyd Ted Teklif", "Uyd Vida", 9.0, "01.03.2024"]], QM, "quotes")
    _yukle(c, CH, [["A1", "C-1", "Uyd Ted Hepsi", 1000], ["B2", "C-2", "Uyd Ted Cari", 500]], CM, "ledger")


def _sayimlar(db_path):
    c = sqlite3.connect(db_path)
    try:
        tablolar = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite%'")]
        return {t: c.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tablolar}
    finally:
        c.close()


def _ted(db_path):
    c = sqlite3.connect(db_path)
    try:
        return sorted(r[0] for r in c.execute("SELECT name FROM suppliers"))
    finally:
        c.close()


def _uygula(c, kapsam, **ek):
    s = c.post("/api/settings/veri/sayim", json=kapsam)
    assert s.status_code == 200, s.text
    sj = s.json()
    body = dict(kapsam, onay=ek.pop("onay", sj["onay_metni"]), beklenen_toplam=sj["toplam"],
                beklenen_geri_donen=sj["toplam_geri_donen"], **ek)
    r = c.post("/api/settings/veri/uygula", json=body)
    assert r.status_code == 200, r.text
    return sj, r.json()


def _firma(db_path, kod):
    c = sqlite3.connect(db_path)
    try:
        return c.execute("SELECT id FROM companies WHERE code=?", (kod,)).fetchone()[0]
    finally:
        c.close()


@pytest.fixture
def dolu(admin_client, db_path):
    _seed(admin_client)
    n = _sayimlar(db_path)
    assert n["suppliers"] == 4 and n["ledger_balances"] == 2 and n["requisitions"] == 2 and n["quotes"] == 2
    return admin_client


# ─── Sıfırla / fabrika: kalan HER tablo kural 2 listesinde ───────────────────────────────────────────────────

def test_sifirla_sonrasi_yalniz_kural2_tablolari_dolu(dolu, db_path):
    sj, r = _uygula(dolu, {"islem": "sifirla"})
    n = _sayimlar(db_path)
    dolu_kalan = {t for t, k in n.items() if k and t not in KURAL2}
    assert dolu_kalan == set(), f"Sıfırlamadan sonra kural 2 dışında dolu tablo: { {t: n[t] for t in dolu_kalan} }"
    for t in ("suppliers", "products", "product_categories"):
        assert n[t] == 0, (t, n[t])
    assert n["companies"] == 2                                   # firmalar korunur
    assert {"suppliers", "products"} <= {x["tablo"] for x in r["tablolar"]}
    assert not {"companies", "user_companies", "access_profile_companies"} & {x["tablo"] for x in r["tablolar"]}
    # sonuç ve deneme sayımı kalan tabloları adıyla söyler; söylenen == gerçekte dolu kalan
    # (audit_log hariç: istekten sonra yazılır. Tur 29-B: settings DAHİL — işlem kendi 'veri_sifirlama' kaydını
    # kalan tablolar ölçülmeden önce yazar)
    soylenen = {x["tablo"]: x["satir"] for x in r["kalan_tablolar"] if x["tablo"] != "audit_log"}
    assert soylenen == {t: k for t, k in n.items() if k and t != "audit_log"}
    assert soylenen["settings"] >= 1
    assert {x["tablo"] for x in sj["kalan_tablolar"]} >= {"companies", "users"}
    assert not sj["uyarilar"] and any("Firmalar ve firma yetkileri korunur" in b for b in sj["bilgiler"])


def test_sifirla_firma_yetkisi_kalir_yeniden_yuklemede_ayni_firmaya_baglanir(dolu, db_path):
    """Firmaya kısıtlı izleyici: sıfırla → yetki satırı durur → aynı firma koduyla yeniden yükleme aynı companies
    satırına bağlanır → izleyici yalnız kendi firmasının verisini görür (başka firmaya kaymaz)."""
    a1, b2 = _firma(db_path, "A1"), _firma(db_path, "B2")
    r = dolu.post("/api/auth/users", json={"username": "uydkis", "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in dolu.get("/api/auth/users").json() if u["username"] == "uydkis")
    _firma_ver(dolu, uid, [a1], tum=False)
    _uygula(dolu, {"islem": "sifirla"})
    c = sqlite3.connect(db_path)
    try:
        assert c.execute("SELECT pc.company_id FROM access_profile_companies pc JOIN users u ON u.profile_id = pc.profile_id WHERE u.id=?", (uid,)).fetchall() == [(a1,)]   # Tur 32-A: profil
    finally:
        c.close()
    _seed(dolu)                                                   # aynı kodlar yeniden
    assert (_firma(db_path, "A1"), _firma(db_path, "B2")) == (a1, b2)
    c = sqlite3.connect(db_path)
    try:
        assert c.execute("SELECT COUNT(*) FROM companies").fetchone()[0] == 2
        assert c.execute("SELECT COUNT(*) FROM access_profile_companies WHERE company_id NOT IN "
                         "(SELECT id FROM companies)").fetchone()[0] == 0
    finally:
        c.close()
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as iz:
        assert iz.post("/api/auth/login", json={"username": "uydkis", "password": "Gecici-1234"}).status_code == 200
        assert iz.post("/api/auth/change-password", json={"old_password": "Gecici-1234",
                                                          "new_password": "Izleyici-2026x"}).status_code == 200
        assert iz.get("/api/analytics/kpis", params={"company_id": a1}).status_code == 200
        assert iz.get("/api/analytics/kpis", params={"company_id": b2}).status_code == 403
        tum = dolu.get("/api/analytics/kpis").json()["total_spend"]
        kendi = iz.get("/api/analytics/kpis").json()["total_spend"]
        assert kendi == 150 and tum == 170                        # A1: 100 + 50; B2: 20


def test_fabrika_sonrasi_yalniz_ilk_yonetici_ve_denetim(dolu, db_path):
    _sj, r = _uygula(dolu, {"islem": "fabrika"}, parola=PAROLA)
    n = _sayimlar(db_path)
    for t in ("suppliers", "products", "companies", "user_companies", "product_categories", "ledger_balances",
              "requisitions"):
        assert n[t] == 0, (t, n[t])
    assert n["users"] == 1
    # Tur 29-B (DENETIM-27 şüphe): fabrika sonrası settings yanıtta görünür. Tur 94-B: işlemin 'veri_sifirlama' kaydı +
    # sürüm damgası (program_surumu; init_db yeniden yazar) = 2 satır; yanıt, deneme sayımı ve veritabanı aynı sayıyı söyler
    kalan = {x["tablo"]: x["satir"] for x in r["kalan_tablolar"]}
    assert set(kalan) <= {"audit_log", "users", "sessions", "settings"}
    assert kalan["settings"] == n["settings"] == 2
    assert _sj["kalan_tablolar"] and {x["tablo"]: x["satir"] for x in _sj["kalan_tablolar"]}["settings"] == 2
    k = sqlite3.connect(db_path)
    try:
        assert {x[0] for x in k.execute("SELECT key FROM settings")} == {"veri_sifirlama", "program_surumu"}
    finally:
        k.close()


# ─── Sil: tedarikçi yalnız yetimse gider; kalan sebebi AÇIKÇA söylenir ───────────────────────────────────────

@pytest.mark.parametrize("tur,giden,kalan_ted", [
    ("siparis", {"Uyd Ted Siparis"}, 3),          # Hepsi teklif/cari'de, Teklif ve Cari kendi türünde → kalır
    ("teklif", {"Uyd Ted Teklif"}, 3),
    ("cari", {"Uyd Ted Cari"}, 3),
    ("talep", set(), 4),                          # talep tedarikçi taşımaz
])
def test_sil_tur_tedarikci_yalniz_yetimse_gider_ve_kalan_bildirilir(dolu, db_path, tur, giden, kalan_ted):
    once = set(_ted(db_path))
    sj, r = _uygula(dolu, {"islem": "sil", "turler": [tur]})
    sonra = set(_ted(db_path))
    assert once - sonra == giden
    assert len(sonra) == kalan_ted
    # "N tedarikçi başka veri türünde kullanıldığı için kaldı" — sayımda ve sonuçta aynı sayı
    if tur != "talep":
        kal = {x["tablo"]: x for x in r["kalan_ortak"]}
        assert kal["suppliers"]["satir"] >= 1
        assert kal["suppliers"]["satir"] == {x["tablo"]: x for x in sj["kalan_ortak"]}["suppliers"]["satir"]
        assert "başka" in kal["suppliers"]["neden"]


def test_sil_dort_tur_birden_tum_tedarikcileri_kaldirir(dolu, db_path):
    _sj, r = _uygula(dolu, {"islem": "sil", "turler": ["siparis", "talep", "teklif", "cari"]})
    n = _sayimlar(db_path)
    for t in ("suppliers", "products", "companies"):
        assert n[t] == 0, (t, n[t])
    assert r["kalan_ortak"] == []


def test_sil_firma_tedarikci_baska_firmada_kullaniliyorsa_kalir(dolu, db_path):
    b2 = _firma(db_path, "B2")
    _sj, r = _uygula(dolu, {"islem": "sil", "turler": ["siparis", "talep", "teklif", "cari"], "firmalar": [b2]})
    sonra = set(_ted(db_path))
    assert "Uyd Ted Cari" not in sonra                     # yalnız B2 cari'sinde geçiyordu
    assert "Uyd Ted Hepsi" in sonra                        # A1'de kullanılıyor
    assert {x["tablo"]: x["satir"] for x in r["kalan_ortak"]}.get("suppliers", 0) >= 1


def test_sil_tarih_araligi(dolu, db_path):
    _sj, r = _uygula(dolu, {"islem": "sil", "turler": ["siparis"], "baslangic": "2025-01-01", "bitis": "2025-12-31"})
    sonra = set(_ted(db_path))
    assert "Uyd Ted Siparis" not in sonra and "Uyd Ted Hepsi" in sonra


def test_geri_al_ardisik_tum_yuklemeler_tedarikcileri_kaldirir(dolu, db_path):
    c = sqlite3.connect(db_path)
    try:
        runs = [r[0] for r in c.execute("SELECT id FROM import_runs WHERE dry_run=0 ORDER BY id DESC")]
    finally:
        c.close()
    assert len(runs) == 4
    for rid in runs:                                       # en sondan başa
        _uygula(dolu, {"islem": "geri_al", "run_id": rid})
    n = _sayimlar(db_path)
    for t in ("purchase_orders", "requisitions", "quotes", "ledger_balances", "suppliers", "products", "companies"):
        assert n[t] == 0, (t, n[t])

