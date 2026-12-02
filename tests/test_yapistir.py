"""Panodan yapıştır (POST /api/import/paste/*) — tam kayıt yolu dosya ile AYNI hat. Tüm veriler UYDURMA."""
import datetime
import io
import json
import sqlite3

import openpyxl
import pytest
from fastapi.testclient import TestClient

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

HEADERS = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Malzeme Kodu", "Onay Tarihi",
           "Stok Giriş Tarihi", "Tutar (KDV Hariç)", "Miktar", "Malzeme Grubu", "Renk Notu Uyd", "Ağırlık Uyd",
           "Proje"]
MAPPING = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "product_code": 4,
           "approval_date": 5, "stock_entry_date": 6, "amount_excl_tax": 7, "quantity": 8, "malzeme_grubu": 9,
           "proje": 12}
D = datetime.datetime


def _rows():
    return [
        ["4500001", "01", "Uydurma Ted A", "Uydurma Vida", "00123", D(2026, 1, 5), D(2026, 1, 20),
         1234.56, 10, "Sarf Uyd", 'mavi\t"koyu"', 12.5, "PRJ-UYD-1"],
        ["4500001", "01", "Uydurma Ted A", "Uydurma Somun", "ZQ.A.1.002", D(2026, 1, 5), D(1975, 1, 1),
         1500.0, 3, None, "iki\nsatır", 7, None],
        ["4500002", "02", "Uydurma Ted B", "Uydurma Kalem", None, D(2026, 2, 1), None,
         -20.25, 1, "Kırtasiye Uyd", None, None, "PRJ-UYD-2"],
        [None, None, None, None, None, None, None, None, None, None, None, None, None],
        ["4500003", "01", "Uydurma Ted C", "Uydurma Defter", "UYD-9", D(2026, 3, 1), D(2026, 3, 9),
         0.5, 1000, "Sarf Uyd", "düz", 0, None],
    ]


def _xlsx(headers, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _tr_sayi(v):
    """Excel TR '#.##0,##' biçimi: binlik nokta, ondalık virgül."""
    if isinstance(v, int):
        return str(v)
    ip, fp = f"{abs(v):.6f}".rstrip("0").rstrip(".").partition(".")[::2]
    ip = f"{int(ip):,}".replace(",", ".")
    return ("-" if v < 0 else "") + ip + ("," + fp if fp else "")


def _excel_panosu(headers, rows):
    """Excel'in (TR yerel) seçili hücreleri panoya koyduğu metin: TAB ayraç, CRLF satır, özel karakterli hücre
    tırnaklı (iç tırnak ikilenir), tarih gg.aa.yyyy, sayı Türkçe biçim."""
    def hucre(v):
        if v is None:
            return ""
        if isinstance(v, D):
            return v.strftime("%d.%m.%Y")
        if isinstance(v, (int, float)):
            return _tr_sayi(v)
        s = str(v)
        if any(ch in s for ch in '\t\n"'):
            return '"' + s.replace('"', '""') + '"'
        return s
    return "".join("\t".join(hucre(v) for v in r) + "\r\n" for r in [headers] + rows)


def _dump(db_path):
    """Tüm veri tabloları (kimlik, denetim ve yükleme kaydı hariç — oturum/tuz/zaman/eylem adı doğal olarak
    farklı; denetim kaydı ayrı testte doğrulanır)."""
    c = sqlite3.connect(db_path)
    try:
        tables = [r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite%' "
            "AND name NOT IN ('users', 'sessions', 'import_runs', 'audit_log') ORDER BY name")]
        out = {t: c.execute(f'SELECT * FROM "{t}" ORDER BY rowid').fetchall() for t in tables}
        out["field_registry"] = [r[:4] for r in out["field_registry"]]      # first/last_seen zaman damgası
        # Tur 14D K8: öğrenilen başlığın `ne_zaman` damgası (iki yükleme saniye sınırına düşerse farklı olur)
        out["ogrenilen_basliklar"] = [r[:7] for r in out.get("ogrenilen_basliklar", [])]
        # Tur 32-A: yerleşik yetki profillerinin oluşturma zamanı (created_at, son sütun) init_db anına bağlı
        out["access_profiles"] = [r[:-1] for r in out.get("access_profiles", [])]
        return out
    finally:
        c.close()


def _admin(c):
    c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert c.post("/api/auth/change-password",
                  json={"old_password": "admin123", "new_password": "Test-Sifre-2026"}).status_code == 200


def _yeni_db(tmp_path, monkeypatch, ad):
    import app.database as database
    p = str(tmp_path / ad / "procurement.db")
    import os
    os.makedirs(os.path.dirname(p), exist_ok=True)
    monkeypatch.setattr(database, "DB_PATH", p)
    return p


def _paste(c, metin, **kw):
    body = {"metin": metin, "data_type": "orders", "mapping": MAPPING, "mode": "merge",
            "ilk_satir_baslik": True} | kw
    return c.post("/api/import/paste/apply", json=body)


# ── Kanıt testi: yapıştırma = aynı içeriğin xlsx içe aktarımı ───────────────

def test_tam_kayit_yapistirma_xlsx_ile_birebir_ayni_veritabani(tmp_path, monkeypatch):
    from app.main import app
    rows = _rows()
    metin = _excel_panosu(HEADERS, rows)

    a = _yeni_db(tmp_path, monkeypatch, "dosya")
    with TestClient(app) as c:
        _admin(c)
        r = c.post("/api/import/apply", files={"file": ("uyd.xlsx", _xlsx(HEADERS, rows), XLSX)},
                   data={"data_type": "orders", "mapping_json": json.dumps(MAPPING), "mode": "merge"})
        assert r.status_code == 200, r.text
        dosya = r.json()
    b = _yeni_db(tmp_path, monkeypatch, "pano")
    with TestClient(app) as c:
        _admin(c)
        r = _paste(c, metin)
        assert r.status_code == 200, r.text
        pano = r.json()

    for k in ("inserted", "updated", "skipped", "errors", "total_rows", "quality", "free_fields",
              "free_fields_dropped", "unmapped_empty_columns", "categories"):
        assert pano[k] == dosya[k], k
    da, db = _dump(a), _dump(b)
    assert da.keys() == db.keys()
    for t in da:
        assert db[t] == da[t], t
    # içerik gerçekten yazıldı (boş == boş değil)
    assert len(da["order_items"]) == 4 and da["products"]
    c = sqlite3.connect(b)
    assert sorted(r[0] for r in c.execute("SELECT amount_excl_tax FROM order_items")) == [-20.25, 0.5, 1234.56, 1500.0]
    assert c.execute("SELECT code FROM products WHERE name='Uydurma Vida'").fetchone()[0] == "00123"
    assert c.execute("SELECT stock_entry_date FROM order_items WHERE quantity=3").fetchone()[0] is None   # 1975
    extra = json.loads(c.execute("SELECT extra FROM order_items WHERE quantity=10").fetchone()[0])
    assert extra["renk_notu_uyd"] == 'mavi	"koyu"' and extra["agirlik_uyd"] == 12.5 and extra["proje"] == "PRJ-UYD-1"
    c.close()


def test_yapistirma_dry_run_veri_yazmaz_yalniz_kayit(admin_client, db_path):
    once = _dump(db_path)
    r = _paste(admin_client, _excel_panosu(HEADERS, _rows()), dry_run=True)
    assert r.status_code == 200 and r.json()["dry_run"] is True and r.json()["inserted"] == 3
    assert _dump(db_path) == once
    c = sqlite3.connect(db_path)
    run = c.execute("SELECT kaynak_tur, kaynak_ad, dry_run, yedek_ad, satir FROM import_runs").fetchall()
    c.close()
    assert run == [("pano", "pano", 1, None, 5)]


def test_gercek_yapistirma_yedek_ve_kayit(admin_client, db_path):
    r = _paste(admin_client, _excel_panosu(HEADERS, _rows()))
    j = r.json()
    assert j["backup"]["name"].startswith("procurement-") and j["categories"]["products"] == 4
    c = sqlite3.connect(db_path)
    run = c.execute("SELECT kaynak_tur, dry_run, yedek_ad, eklenen, kullanici FROM import_runs").fetchone()
    c.close()
    assert run == ("pano", 0, j["backup"]["name"], 3, "admin")


def test_binlik_nokta_belirsizse_tutar_sessizce_okunmaz(admin_client, db_path):
    h = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Tutar"]
    metin = "\t".join(h) + "\r\nS1\t01\tUydurma Ted\tUydurma Mal\t1.234\r\n"
    m = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "amount_excl_tax": 4}
    r = admin_client.post("/api/import/paste/apply", json={"metin": metin, "data_type": "orders", "mapping": m, "ilk_satir_baslik": True})
    assert r.status_code == 422 and r.json()["detail"]["sutunlar"][0]["sutun"] == 4
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM order_items").fetchone()[0] == 0
    c.close()
    r = admin_client.post("/api/import/paste/apply",
                          json={"metin": metin, "data_type": "orders", "mapping": m, "binlik_nokta": True,
                                "ilk_satir_baslik": True})
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT amount_excl_tax FROM order_items").fetchone()[0] == 1234.0
    c.close()


# ── Önizleme ve tür önerisi ─────────────────────────────────────────────────

def test_onizleme_tam_kayit_onerisi(admin_client, db_path):
    r = admin_client.post("/api/import/paste/preview", json={"metin": _excel_panosu(HEADERS, _rows())})
    j = r.json()
    assert r.status_code == 200
    assert j["headers"] == HEADERS and j["total_rows"] == 5 and len(j["preview_rows"]) == 5
    assert j["preview_rows"][0][7] == "1234.56"
    assert j["baslik"]["ilk_satir_baslik"] is True and j["baslik"]["zorlandi"] is False
    assert j["tur_onerisi"]["tur"] == "tam_kayit" and j["tur_onerisi"]["data_type"] == "orders"
    assert j["suggested_mappings"]["orders"]["order_no"] == 0
    assert j["kaynak"] == {"tur": "pano", "ad": "pano"}
    c = sqlite3.connect(db_path)                 # önizleme kayıt düşmez
    assert c.execute("SELECT COUNT(*) FROM import_runs").fetchone()[0] == 0
    c.close()


@pytest.mark.parametrize("metin,tur,anahtar", [
    ("Malzeme Kodu\tMalzeme Grubu\r\nUYD.A.1\tSarf Uyd\r\n", "zenginlestirme", "urun_kodu"),
    ("VKN\tÜlke\r\n1111111111\tTR\r\n", "zenginlestirme", "vkn"),
    ("Sipariş No\tDepartman\r\n4500001\tUydurma Bölüm\r\n", "zenginlestirme", "siparis_no"),
    ("Malzeme Kodu\r\nUYD.A.1\r\n", "belirsiz", None),              # bilgi sütunu yok
    ("Renk Uyd\tBoy Uyd\r\nmavi\tuzun\r\n", "belirsiz", None),       # anahtar yok
])
def test_onizleme_tur_onerisi(admin_client, metin, tur, anahtar):
    j = admin_client.post("/api/import/paste/preview", json={"metin": metin}).json()
    assert j["tur_onerisi"]["tur"] == tur, j["tur_onerisi"]
    if anahtar:
        assert j["tur_onerisi"]["anahtar"]["tur"] == anahtar and j["tur_onerisi"]["anahtar"]["sutun"] == 0


def test_onizleme_baslik_zorlama_ve_bos(admin_client):
    j = admin_client.post("/api/import/paste/preview",
                          json={"metin": "S1\t01\r\nS2\t02\r\n", "ilk_satir_baslik": False,
                                "basliklar": ["Sipariş No", "Firma Kodu"]}).json()
    assert j["headers"] == ["Sipariş No", "Firma Kodu"] and j["total_rows"] == 2
    assert j["baslik"]["zorlandi"] is True
    j = admin_client.post("/api/import/paste/preview", json={"metin": ""}).json()
    assert j["headers"] == [] and j["total_rows"] == 0


# ── Yönetim denetimi (app/auth.yonetim_denetimi — fail-closed) ──────────────

def _audit(db_path, action):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in c.execute("SELECT * FROM audit_log WHERE action=? ORDER BY id", (action,))]
    finally:
        c.close()


def test_yapistir_denetim_kaydi_yalniz_gercekte_ve_degersiz(admin_client, db_path):
    metin = _excel_panosu(HEADERS, _rows())
    assert _paste(admin_client, metin, dry_run=True).status_code == 200
    assert _audit(db_path, "yapistir") == []                  # kuru çalıştırma denetime girmez
    j = _paste(admin_client, metin).json()
    a = _audit(db_path, "yapistir")
    assert len(a) == 1 and a[0]["ok"] == 1 and a[0]["username"] == "admin" and a[0]["target"] == "orders"
    d = json.loads(a[0]["detail"])
    assert d["kaynak_tur"] == "pano" and d["inserted"] == 3 and d["yedek"] == j["backup"]["name"]
    assert d["asama"] == "bitti" and d["import_run_id"] == j["import_run_id"]
    assert "Uydurma" not in a[0]["detail"] and "4500001" not in a[0]["detail"]   # hücre DEĞERİ yazılmaz
    assert _audit(db_path, "ice_aktarma") == []


def test_yapistir_denetim_yazilamazsa_yedek_de_veri_de_yok(admin_client, db_path):
    from app.services import backup as backup_svc
    yedek_once = len(backup_svc.list_backups())
    c = sqlite3.connect(db_path)
    c.execute("DROP TABLE audit_log")
    c.commit()
    c.close()
    r = _paste(admin_client, _excel_panosu(HEADERS, _rows()))
    assert r.status_code == 503
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM order_items").fetchone()[0] == 0
    c.close()
    assert len(backup_svc.list_backups()) == yedek_once


# ── Taze-göz düzeltmeleri (KAPI 2026-09-25) ─────────────────────────────────

_H5 = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Tutar"]
_M5 = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "amount_excl_tax": 4}


@pytest.mark.parametrize("deger", [" 1.234 ", "\xa01.234\xa0", "₺1.234", "1.234 TL", "1.234 ", " -1.234"])
def test_dolgulu_nbsp_para_birimli_binlik_belirsiz_422(admin_client, db_path, deger):
    metin = "\t".join(_H5) + f"\r\nS1\t01\tUydurma Ted\tUydurma Mal\t{deger}\r\nS2\t01\tUydurma Ted\tUydurma Mal\t5\r\n"
    r = admin_client.post("/api/import/paste/apply", json={"metin": metin, "data_type": "orders",
                                                            "mapping": _M5, "ilk_satir_baslik": True})
    assert r.status_code == 422, (deger, r.status_code, r.text[:200])
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM order_items").fetchone()[0] == 0
    c.close()


def test_dolgulu_turkce_ondalik_ve_para_birimi_dogru_okunur(admin_client, db_path):
    metin = ("\t".join(_H5) + "\r\nS1\t01\tUydurma Ted\tUydurma Mal\t 1.234,56 TL\r\n"
             "S2\t01\tUydurma Ted\tUydurma Mal\t₺\xa012,5\r\n")
    r = admin_client.post("/api/import/paste/apply", json={"metin": metin, "data_type": "orders",
                                                            "mapping": _M5, "ilk_satir_baslik": True})
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db_path)
    assert sorted(x[0] for x in c.execute("SELECT amount_excl_tax FROM order_items")) == [12.5, 1234.56]
    c.close()


def test_apply_ilk_satir_baslik_zorunlu(admin_client, db_path):
    metin = "\t".join(_H5) + "\r\nS1\t01\tUydurma Ted\tUydurma Mal\t5\r\n"
    r = admin_client.post("/api/import/paste/apply", json={"metin": metin, "data_type": "orders", "mapping": _M5})
    assert r.status_code == 422 and "ilk_satir_baslik" in r.text
    r = admin_client.post("/api/import/enrich/apply", json={"metin": "Malzeme Kodu\tMarka\r\nX\tY\r\n"})
    assert r.status_code == 422 and "ilk_satir_baslik" in r.text
    # önizleme tahmini döndürmeye devam eder (arayüz kullanıcıya sorar)
    j = admin_client.post("/api/import/paste/preview", json={"metin": metin}).json()
    assert j["baslik"]["ilk_satir_baslik"] is True and j["baslik"]["zorlandi"] is False
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM import_runs").fetchone()[0] == 0
    c.close()


def test_kapanmayan_tirnak_apply_422_onizleme_uyari(admin_client, db_path):
    metin = "\t".join(_H5) + '\r\nS1\t01\tUydurma Ted\t"Uydurma Mal\t5\r\nS2\t01\tUydurma Ted\tUydurma Mal\t6\r\n'
    r = admin_client.post("/api/import/paste/apply", json={"metin": metin, "data_type": "orders",
                                                            "mapping": _M5, "ilk_satir_baslik": True})
    assert r.status_code == 422 and "tırnak kapanmamış" in r.text and "satır 2" in r.text
    j = admin_client.post("/api/import/paste/preview", json={"metin": metin}).json()
    assert any(u.get("tur") == "tirnak" and u.get("satir") == 2 for u in j["uyarilar"]), j["uyarilar"]
    r = admin_client.post("/api/import/enrich/apply", json={"metin": 'Malzeme Kodu\tMarka\r\n"X\tY\r\n',
                                                             "ilk_satir_baslik": True})
    assert r.status_code == 422 and "satır 2" in r.text
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM order_items").fetchone()[0] == 0
    c.close()


@pytest.mark.parametrize("uc", ["/api/import/paste/preview", "/api/import/paste/apply",
                                "/api/import/enrich/preview", "/api/import/enrich/apply"])
def test_govde_20mb_ustu_ayristirmadan_once_413(admin_client, uc):
    buyuk = b'{"metin": "' + b"a" * (20 * 1024 * 1024 + 10) + b'"}'
    r = admin_client.post(uc, content=buyuk, headers={"Content-Type": "application/json"})
    assert r.status_code == 413, (uc, r.status_code)

    def parcalar():                                    # Content-Length yok (chunked) → akış sayılarak kesilir
        yield b'{"metin": "'
        for _ in range(21):
            yield b"a" * (1024 * 1024)
        yield b'"}'
    r = admin_client.post(uc, content=parcalar(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413, (uc, "chunked", r.status_code)
