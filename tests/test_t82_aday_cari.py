"""Tur 82 (karar): aday cari kodu öneki — `settings.aday_cari_onekleri` (virgüllü, boşluk atılır, büyük/küçük harf
duyarsız; satır yoksa varsayılan "A"; boş = kural kapalı). Aday önekli kod HİÇBİR hatta (sipariş, teklif, cari) tedarikçi
kimliği değildir: eşlemeye / `suppliers.supplier_code`'a yazılmaz, kodla aranmaz; tedarikçi VKN → ad ile bağlanır, ham
değer satırda kalır. Yanıt sayacı `aday_cari_kod`. Ayarı yalnız yönetici değiştirir. Tüm veri UYDURMA."""
import io
import json
import sqlite3

import openpyxl
from fastapi.testclient import TestClient


def _xlsx(headers, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _yukle(c, headers, rows, mapping, data_type):
    r = c.post("/api/import/apply", files={"file": ("uyd.xlsx", _xlsx(headers, rows), "application/octet-stream")},
               data={"mapping_json": json.dumps(mapping), "data_type": data_type, "mode": "merge",
                     "replace_onay": "false", "dry_run": "false"})
    assert r.status_code == 200, r.text[:500]
    j = r.json()
    assert j["errors"] == [], j["errors"]
    return j


def _q(db_path, sql, prm=()):
    c = sqlite3.connect(db_path)
    try:
        return c.execute(sql, prm).fetchall()
    finally:
        c.close()


def _ayar(c, deger):
    r = c.put("/api/settings/aday_cari_onekleri", json={"value": deger})
    assert r.status_code == 200, r.text


OH = ["Sipariş No", "Firma", "Tedarikçi Adı", "Tedarikçi Kodu", "Malzeme", "Miktar", "Birim Fiyat", "Para",
      "Sipariş Tarihi", "Onay Tarihi", "Dahili No"]
OM = {"order_no": 0, "company_code": 1, "supplier_name": 2, "supplier_code": 3, "product_name": 4, "quantity": 5,
      "unit_price": 6, "currency": 7, "order_date": 8, "approval_date": 9, "internal_req_no": 10}
QH = ["Talep No", "Firma", "Tedarikçi Adı", "Tedarikçi Kodu", "Malzeme", "Fiyat", "Para", "Miktar", "Teklif Tarihi"]
QM = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "supplier_code": 3, "product_name": 4, "price": 5,
      "currency": 6, "quantity": 7, "quote_date": 8}
LH = ["Firma", "Cari Kod", "Cari Adı", "Bakiye"]
LM = {"company_code": 0, "cari_code": 1, "supplier_name": 2, "balance": 3}


def _sip(no, ad, kod, talep="T82"):
    return [no, "Z01", ad, kod, "Uyd Vida M8", 1, 100.0, "TRY", "2025-02-01", "2025-02-01", talep]


def _siparis(c, ad, kod, no="S-1"):
    return _yukle(c, OH, [_sip(no, ad, kod)], OM, "orders")


def _kodlar(db_path):
    return sorted(_q(db_path, "SELECT t.kod_anahtari, s.name FROM tedarikci_firma_kodlari t "
                              "JOIN suppliers s ON s.id = t.supplier_id"))


def _kod(db_path, ad):
    r = _q(db_path, "SELECT supplier_code FROM suppliers WHERE name=?", (ad,))
    assert len(r) == 1, r
    return r[0][0]


def _sid(db_path, ad):
    r = _q(db_path, "SELECT id FROM suppliers WHERE name=?", (ad,))
    assert len(r) == 1, r
    return r[0][0]


def test_varsayilan_a_uc_hatta_kimlik_degil(admin_client, db_path):
    """Ayar satırı YOK → "A": A123 sipariş / teklif / cari hattında kimlik değil; ad ile tek tedarikçiye bağlanır."""
    assert _q(db_path, "SELECT COUNT(*) FROM settings WHERE key='aday_cari_onekleri'") == [(0,)]
    j = _siparis(admin_client, "Uyd Aday Ltd", "A123")
    assert j["aday_cari_kod"] == 1 and j["aday_cari_onekleri"] == ["A"]
    sid = _sid(db_path, "Uyd Aday Ltd")
    assert _kod(db_path, "Uyd Aday Ltd") is None
    assert _kodlar(db_path) == []
    jq = _yukle(admin_client, QH, [["T82", "Z01", "Uyd Aday Ltd", "A123", "Uyd Vida M8", 99.0, "TRY", 1,
                                    "2025-01-10"]], QM, "quotes")
    assert jq["aday_cari_kod"] == 1
    jl = _yukle(admin_client, LH, [["Z01", "A123", "Uyd Aday Ltd", 500.0]], LM, "ledger")
    assert jl["aday_cari_kod"] == 1
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers") == [(1,)]
    assert _q(db_path, "SELECT supplier_id FROM quotes") == [(sid,)]
    assert _q(db_path, "SELECT supplier_id, cari_code FROM ledger_balances") == [(sid, "A123")]   # ham değer kalır
    assert _kod(db_path, "Uyd Aday Ltd") is None
    assert _kodlar(db_path) == []


def test_aday_kodla_aranmaz(admin_client, db_path):
    """Kural kapalıyken yazılmış A123 eşlemesi, kural açılınca kodla ARANMAZ: başka adlı satır o tedarikçiye bağlanmaz."""
    _ayar(admin_client, "")
    _siparis(admin_client, "Uyd Bir", "A123")
    assert _kodlar(db_path) == [("A123", "Uyd Bir")]
    _ayar(admin_client, "A")
    j = _siparis(admin_client, "Uyd Iki Bambaska", "A123", no="S-2")
    assert j["aday_cari_kod"] == 1
    assert _sid(db_path, "Uyd Iki Bambaska") != _sid(db_path, "Uyd Bir")
    assert _kod(db_path, "Uyd Iki Bambaska") is None


def test_c100_normal_kod(admin_client, db_path):
    j = _siparis(admin_client, "Uyd Cari", "C100")
    assert j["aday_cari_kod"] == 0
    assert _kod(db_path, "Uyd Cari") == "C100"
    assert _kodlar(db_path) == [("C100", "Uyd Cari")]


def test_coklu_onek_x_aday(admin_client, db_path):
    _ayar(admin_client, " A, x ")
    j = _yukle(admin_client, OH, [_sip("S-1", "Uyd Iks", "X9"), _sip("S-2", "Uyd Alfa", "A5"),
                                  _sip("S-3", "Uyd Ce", "C1")], OM, "orders")
    assert j["aday_cari_kod"] == 2 and j["aday_cari_onekleri"] == ["A", "X"]
    assert _kod(db_path, "Uyd Iks") is None and _kod(db_path, "Uyd Alfa") is None
    assert _kodlar(db_path) == [("C1", "Uyd Ce")]


def test_bos_ayar_kural_kapali(admin_client, db_path):
    _ayar(admin_client, "")
    j = _siparis(admin_client, "Uyd Aday Ltd", "A123")
    assert j["aday_cari_kod"] == 0 and j["aday_cari_onekleri"] == []
    assert _kod(db_path, "Uyd Aday Ltd") == "A123"
    assert _kodlar(db_path) == [("A123", "Uyd Aday Ltd")]


def test_kucuk_harf_aday(admin_client, db_path):
    j = _siparis(admin_client, "Uyd Kucuk", "a12")
    assert j["aday_cari_kod"] == 1
    assert _kod(db_path, "Uyd Kucuk") is None
    assert _kodlar(db_path) == []


def test_sayac_satir_basina(admin_client, db_path):
    rows = [_sip("S-1", "Uyd Bir", "A1"), _sip("S-2", "Uyd Iki", "C2"), _sip("S-3", "Uyd Uc", "A3"),
            _sip("S-4", "Uyd Dort", None), _sip("S-5", "Uyd Bes", "a5")]
    j = _yukle(admin_client, OH, rows, OM, "orders")
    assert j["aday_cari_kod"] == 3
    assert _kodlar(db_path) == [("C2", "Uyd Iki")]


def test_ayari_yonetici_olmayan_degistiremez(admin_client, db_path):
    ad = "uyd_izleyici"
    r = admin_client.post("/api/auth/users", json={"username": ad, "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    from app.main import app
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": ad, "password": "Gecici-1234"}).status_code == 200
    assert c.post("/api/auth/change-password",
                  json={"old_password": "Gecici-1234", "new_password": "Izleyici-2026-Q"}).status_code == 200
    r = c.put("/api/settings/aday_cari_onekleri", json={"value": ""})
    assert r.status_code == 403, r.text
    assert _q(db_path, "SELECT COUNT(*) FROM settings WHERE key='aday_cari_onekleri'") == [(0,)]


# ─── D8: ayar doğrulama ───────────────────────────────────────────────────────────────────────────────────────────────

def test_ayar_dogrulanir_normalize_edilir_denetime_eski_yeni(admin_client, db_path):
    for deger in ("  ,  ", "A,", "ABCDEF", "A-B", ",".join("ABCDEFGHIJK"), 5):
        r = admin_client.put("/api/settings/aday_cari_onekleri", json={"value": deger})
        assert r.status_code == 422, (deger, r.text)
        assert "önek" in r.json()["detail"], r.text
    r = admin_client.put("/api/settings/aday_cari_onekleri", json={})         # değersiz istek kuralı kapatmaz
    assert r.status_code == 422 and "değer gönderilmedi" in r.json()["detail"], r.text
    assert _q(db_path, "SELECT COUNT(*) FROM settings WHERE key='aday_cari_onekleri'") == [(0,)]
    _ayar(admin_client, " a , x1 ,A ")
    assert _q(db_path, "SELECT value FROM settings WHERE key='aday_cari_onekleri'") == [("A,X1",)]
    _ayar(admin_client, "  ")                                                  # boş = kural kapalı (geçerli)
    assert _q(db_path, "SELECT value FROM settings WHERE key='aday_cari_onekleri'") == [("",)]
    kayit = _q(db_path, "SELECT detail FROM audit_log WHERE action='ayar_degistir' AND target='aday_cari_onekleri' "
                        "AND ok=1 ORDER BY id")
    assert [(json.loads(d)["eski"], json.loads(d)["yeni"]) for (d,) in kayit] == [(None, "A,X1"), ("A,X1", "")]
