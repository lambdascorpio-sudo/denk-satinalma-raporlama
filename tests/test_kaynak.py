"""Kaynak soyutlaması (app/services/sources) + yükleme kaydı (import_runs) — KADEME: AĞIR, içe aktarma yüzeyi.
Tüm ad/kodlar UYDURMADIR (kırmızı çizgi 2)."""
import datetime
import io
import json
import sqlite3

import openpyxl
import pytest

from app.services.sources import ExcelKaynak, Kaynak, KaynakHatasi, PanoKaynak, SqlKaynak
from app.services.sources.pano import ayristir

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# ── Pano ayrıştırma kenar durumları ─────────────────────────────────────────

def test_pano_sekme_crlf_ve_sondaki_bos_satir():
    m = ayristir("A\tB\r\n1\t2\r\n\r\n")
    assert m == [["A", "B"], ["1", "2"]]
    assert ayristir("A\tB\n1\t2\n") == [["A", "B"], ["1", "2"]]        # yalnız LF
    assert ayristir("A\tB\r1\t2\r") == [["A", "B"], ["1", "2"]]        # yalnız CR
    assert ayristir("") == [] and ayristir("\r\n\r\n") == []


def test_pano_tirnakli_hucre_icinde_sekme_satir_sonu_ve_tirnak():
    # Excel: sekme/satır sonu/tırnak içeren hücreyi tırnakla sarar, içteki tırnağı ikiler
    metin = 'Kod\tNot\r\nUYD-1\t"iki\nsatır"\r\nUYD-2\t"a\tb"\r\nUYD-3\t"25"" boru"\r\n'
    assert ayristir(metin) == [["Kod", "Not"], ["UYD-1", "iki\nsatır"], ["UYD-2", "a\tb"],
                               ["UYD-3", '25" boru']]


def test_pano_bos_hucre_none_bom_ve_kisa_satir_tamamlanir():
    m = ayristir("﻿A\tB\tC\r\nx\t\tz\r\ny\r\n")
    assert m == [["A", "B", "C"], ["x", None, "z"], ["y", None, None]]


def test_pano_turkce_ondalik_ve_tip_cikarimi():
    k = PanoKaynak("Tutar\tKod\tTarih\tAdet\r\n1.234,56\t00123\t05.01.2026\t4500001\r\n12,5\tUYD.A.1\t"
                   "31.12.2025 13:45\t-7\r\n")
    basliklar, satirlar = k.oku({"ilk_satir_baslik": True})
    rows = list(satirlar)
    assert basliklar == ["Tutar", "Kod", "Tarih", "Adet"]
    assert rows[0] == [1234.56, "00123", datetime.datetime(2026, 1, 5), 4500001]   # baştaki sıfır korunur
    assert rows[1] == [12.5, "UYD.A.1", datetime.datetime(2025, 12, 31, 13, 45), -7]


def test_pano_binlik_nokta_belirsizligi():
    # "1.234" tek başına çift anlamlı: metin kalır + uyarı
    ok = PanoKaynak("Tutar\r\n1.234\r\n500\r\n").oku({"ilk_satir_baslik": True})
    assert list(ok[1]) == [["1.234"], [500]]
    assert ok.uyarilar[0]["sutun"] == 0 and ok.uyarilar[0]["ornekler"] == ["1.234"]
    # aynı sütunda virgüllü ondalık varsa binliktir
    ok = PanoKaynak("Tutar\r\n1.234\r\n2,5\r\n").oku({"ilk_satir_baslik": True})
    assert list(ok[1]) == [[1234], [2.5]] and ok.uyarilar == []
    # kullanıcı zorlarsa binlik
    ok = PanoKaynak("Tutar\r\n1.234\r\n").oku({"ilk_satir_baslik": True, "binlik_nokta_sutunlari": [0]})
    assert list(ok[1]) == [[1234]]
    # zenginleştirme yolu: hiç tip çıkarımı yok
    ok = PanoKaynak("Kod\r\n1.234\r\n00123\r\n", sayilari_cevir=False).oku({"ilk_satir_baslik": True})
    assert list(ok[1]) == [["1.234"], ["00123"]]


def test_pano_baslik_sezgisi_ve_zorlama():
    assert PanoKaynak("Malzeme Kodu\tMalzeme Grubu\r\nUYD.A.1\tSarf Uyd\r\n").baslik_sezgisi()["ilk_satir_baslik"]
    s = PanoKaynak("UYD.A.1\t12,5\r\nUYD.A.2\t3\r\n").baslik_sezgisi()
    assert s["ilk_satir_baslik"] is False and s["kesin"] is True
    # başlık tanınmıyor ama altında rakam var
    assert PanoKaynak("Kodu Uyd\tGrubu Uyd\r\nUYD1\tX\r\n").baslik_sezgisi()["ilk_satir_baslik"] is True
    # zorlama: başlık yok → başlıklar boş, ilk satır VERİ; kullanıcı sütun adı verebilir
    k = PanoKaynak("Malzeme Kodu\tMalzeme Grubu\r\nUYD.A.1\tSarf Uyd\r\n")
    h, rows = k.oku({"ilk_satir_baslik": False})
    assert h == ["", ""] and len(list(rows)) == 2
    ok = k.oku({"ilk_satir_baslik": False, "basliklar": ["Malzeme Kodu", "Grup"]})
    assert ok[0] == ["Malzeme Kodu", "Grup"] and ok.ilk_veri_satiri == 1
    assert k.oku({"ilk_satir_baslik": True}).ilk_veri_satiri == 2


def test_pano_bos_ve_cok_buyuk():
    assert PanoKaynak("").oku().bos is True
    with pytest.raises(KaynakHatasi):
        PanoKaynak("x" * (20 * 1024 * 1024 + 1))


# ── Excel / CSV bağlayıcısı ─────────────────────────────────────────────────

def _cok_sayfali(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ozet"
    ws.append(["Başlık Uyd"])
    ws2 = wb.create_sheet("Siparisler")
    ws2.append(["Sipariş No", "Firma Kodu"])
    ws2.append(["S1", "01"])
    ws2.append(["S2", "01"])
    p = tmp_path / "cok.xlsx"
    wb.save(p)
    return str(p)


def test_excel_cok_sayfa_listesi_ve_secim(tmp_path):
    k = ExcelKaynak(_cok_sayfali(tmp_path))
    assert isinstance(k, Kaynak) and k.tur == "excel" and k.ad == "cok.xlsx"
    assert k.sayfalar() == ["Ozet", "Siparisler"]
    h, rows = k.oku()                                   # varsayılan: etkin sayfa (eski davranış)
    assert h == ["Başlık Uyd"] and list(rows) == []
    h, rows = k.oku({"sayfa": "Siparisler"})
    assert h == ["Sipariş No", "Firma Kodu"] and list(rows) == [["S1", "01"], ["S2", "01"]]
    with pytest.raises(KaynakHatasi):
        k.oku({"sayfa": "Yok"})


def test_csv_ve_baslik_satiri_atla(tmp_path):
    p = tmp_path / "v.csv"
    p.write_text("not\nA,B\natla\n1,2\n", encoding="utf-8-sig")
    k = ExcelKaynak(str(p))
    assert k.tur == "csv" and k.sayfalar() == []
    ok = k.oku({"baslik_satiri": 1, "atla": 1})
    assert ok[0] == ["A", "B"] and list(ok[1]) == [["1", "2"]] and ok.ilk_veri_satiri == 4


def test_sql_kaynak_yalniz_iskelet():
    k = SqlKaynak("uydurma-erp")
    assert k.tur == "sql" and k.ad == "uydurma-erp"
    with pytest.raises(NotImplementedError):
        k.oku({"gorunum": "v_uydurma"})
    with pytest.raises(NotImplementedError):
        k.gorunumler()


def test_onizleme_api_sayfa_secimi(admin_client, tmp_path):
    content = open(_cok_sayfali(tmp_path), "rb").read()
    r = admin_client.post("/api/import/preview", files={"file": ("cok.xlsx", content, XLSX)})
    assert r.status_code == 200 and r.json()["sheets"] == ["Ozet", "Siparisler"] and r.json()["sheet"] == "Ozet"
    r = admin_client.post("/api/import/preview", files={"file": ("cok.xlsx", content, XLSX)},
                          data={"sheet": "Siparisler"})
    assert r.json()["headers"] == ["Sipariş No", "Firma Kodu"] and r.json()["total_rows"] == 2
    r = admin_client.post("/api/import/preview", files={"file": ("cok.xlsx", content, XLSX)},
                          data={"sheet": "Yok"})
    assert r.status_code == 400


# ── Yükleme kaydı (import_runs) ─────────────────────────────────────────────

def _xlsx(headers, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _apply(c, content, dry_run=False, name="uydurma.xlsx"):
    data = {"data_type": "orders", "mode": "merge", "dry_run": "true" if dry_run else "false",
            "mapping_json": json.dumps({"order_no": 0, "company_code": 1, "supplier_name": 2,
                                        "product_name": 3, "amount_excl_tax": 4, "approval_date": 5})}
    r = c.post("/api/import/apply", files={"file": (name, content, XLSX)}, data=data)
    assert r.status_code == 200, r.text
    return r.json()


def test_import_runs_her_apply_kaydedilir_dry_run_dahil(admin_client, db_path):
    content = _xlsx(["Sipariş No", "Firma", "Tedarikçi", "Malzeme", "Tutar", "Onay"],
                    [["S1", "01", "Uydurma Ted", "Uydurma Mal", 10, "01.01.1975"], [None] * 6])
    kuru = _apply(admin_client, content, dry_run=True)
    gercek = _apply(admin_client, content)
    assert kuru["import_run_id"] and gercek["import_run_id"] and gercek["import_run_id"] > kuru["import_run_id"]
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    rows = [dict(r) for r in c.execute("SELECT * FROM import_runs ORDER BY id")]
    c.close()
    assert len(rows) == 2
    k, g = rows
    assert (k["kaynak_tur"], k["kaynak_ad"], k["data_type"], k["mode"], k["dry_run"]) == \
        ("excel", "uydurma.xlsx", "orders", "merge", 1)
    assert (k["satir"], k["eklenen"], k["atlanan"], k["hata"]) == (2, 1, 1, 0)
    assert k["yedek_ad"] is None and k["kullanici"] == "admin"
    assert g["dry_run"] == 0 and g["yedek_ad"] == gercek["backup"]["name"]
    assert json.loads(g["kalite"])["placeholder_date"]["fields"] == {"approval_date": 1}


def test_import_runs_listesi_sayfali_ve_yalniz_admin(admin_client):
    content = _xlsx(["Sipariş No", "Firma", "Tedarikçi", "Malzeme", "Tutar", "Onay"],
                    [["S1", "01", "Uydurma Ted", "Uydurma Mal", 10, "05.01.2026"]])
    for _ in range(3):
        _apply(admin_client, content, dry_run=True)
    r = admin_client.get("/api/import/runs", params={"sayfa": 1, "adet": 2})
    assert r.status_code == 200
    j = r.json()
    assert j["toplam"] == 3 and len(j["kayitlar"]) == 2 and j["kayitlar"][0]["id"] > j["kayitlar"][1]["id"]
    assert j["kayitlar"][0]["dry_run"] is True and isinstance(j["kayitlar"][0]["kalite"], dict)
    assert len(admin_client.get("/api/import/runs", params={"sayfa": 2, "adet": 2}).json()["kayitlar"]) == 1
    # izleyici
    admin_client.post("/api/auth/users", json={"username": "izle2", "password": "Gecici-1234", "role": "viewer"})
    admin_client.post("/api/auth/logout")
    admin_client.post("/api/auth/login", json={"username": "izle2", "password": "Gecici-1234"})
    admin_client.post("/api/auth/change-password",
                      json={"old_password": "Gecici-1234", "new_password": "Izleyici-Sifre-26"})
    assert admin_client.get("/api/import/runs").status_code == 403
    for uc in ("/api/import/paste/preview", "/api/import/paste/apply", "/api/import/enrich/preview",
               "/api/import/enrich/apply"):
        assert admin_client.post(uc, json={"metin": "A\tB"}).status_code == 403, uc


def test_migration_import_runs_idempotent(db_path):
    from app import database
    c = sqlite3.connect(db_path)
    c.executescript(database.SCHEMA)             # eski şema: import_runs yok
    c.execute("INSERT INTO companies(id, code, name) VALUES(1, '01', 'Uydurma Firma')")
    c.commit()
    assert not c.execute("SELECT 1 FROM sqlite_master WHERE name='import_runs'").fetchone()
    c.close()
    database.init_db()
    c = sqlite3.connect(db_path)
    cols = [r[1] for r in c.execute("PRAGMA table_info(import_runs)")]
    assert cols == ["id", "ts", "kaynak_tur", "kaynak_ad", "data_type", "mode", "dry_run", "satir", "eklenen",
                    "guncellenen", "atlanan", "hata", "kalite", "yedek_ad", "kullanici",
                    "esleme", "kaynak_dosya", "onceki_run_id",      # T11D (şema onaylı 2026-09-28)
                    "dokum_araliklari"]                               # Tur 80-A
    c.execute("INSERT INTO import_runs(kaynak_tur, data_type) VALUES('excel', 'orders')")
    c.commit()
    ilk = (sorted(r[0] or "" for r in c.execute("SELECT sql FROM sqlite_master")),
           c.execute("SELECT * FROM import_runs").fetchall(), c.execute("SELECT * FROM companies").fetchall())
    c.close()
    database.init_db()                           # ikinci açılış hiçbir şey değiştirmez
    c = sqlite3.connect(db_path)
    ikinci = (sorted(r[0] or "" for r in c.execute("SELECT sql FROM sqlite_master")),
              c.execute("SELECT * FROM import_runs").fetchall(), c.execute("SELECT * FROM companies").fetchall())
    c.close()
    assert ikinci == ilk


def test_geri_donus_yukleme_gecmisini_silmez(admin_client, db_path):
    content = _xlsx(["Sipariş No", "Firma", "Tedarikçi", "Malzeme", "Tutar", "Onay"],
                    [["S1", "01", "Uydurma Ted", "Uydurma Mal", 10, "05.01.2026"]])
    _apply(admin_client, content, dry_run=True)
    ad = admin_client.post("/api/settings/backups").json()["name"]      # yedekte 1 yükleme kaydı var
    _apply(admin_client, content)                                       # yedekten SONRA 2. kayıt
    r = admin_client.post(f"/api/settings/backups/{ad}/restore")
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db_path)
    try:
        assert c.execute("SELECT COUNT(*) FROM import_runs").fetchone()[0] == 2       # geçmiş eskiye dönmedi
        assert c.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0] == 0   # veri yedekteki hâline döndü
    finally:
        c.close()
    assert "import_runs" not in r.json()["tables"]


# ── Taze-göz düzeltmeleri (KAPI 2026-09-25) ─────────────────────────────────

def test_pano_tur_cikarimi_kirpilmis_deger_uzerinde():
    ok = PanoKaynak("Tutar\r\n 1.234,56 TL\r\n\xa012,5\r\n₺ 7\r\n").oku({"ilk_satir_baslik": True})
    assert list(ok[1]) == [[1234.56], [12.5], [7]] and ok.uyarilar == []
    # virgüllü ondalık OLMAYAN sütunda dolgulu/NBSP/para birimli "1.234": metin kalır + uyarı
    ok = PanoKaynak("Tutar\r\n 1.234 \r\n\xa02.500\xa0\r\n1.234 TL\r\n5\r\n").oku({"ilk_satir_baslik": True})
    assert list(ok[1]) == [[" 1.234 "], ["\xa02.500\xa0"], ["1.234 TL"], [5]]
    assert ok.uyarilar[0]["sutun"] == 0 and ok.uyarilar[0]["sayi"] == 3
    # aynı sütunda virgüllü ondalık = TR biçim kanıtı → binlik (bilinçli kural, test_pano_binlik_nokta_belirsizligi)
    ok = PanoKaynak("Tutar\r\n 1.234 \r\n2,5\r\n").oku({"ilk_satir_baslik": True})
    assert list(ok[1]) == [[1234], [2.5]]


def test_pano_kapanmayan_tirnak_satir_numarasi():
    k = PanoKaynak('A\tB\r\nx\t"acik\r\ny\tz\r\n')
    with pytest.raises(KaynakHatasi) as e:
        k.oku({"ilk_satir_baslik": True})
    assert e.value.durum == 422 and "satır 2" in str(e.value)
    ok = k.oku({"ilk_satir_baslik": True, "onizleme": True})              # önizleme: uyarıyla okunur
    assert any(u.get("tur") == "tirnak" and u["satir"] == 2 for u in ok.uyarilar)


def test_float_belirsiz_binlik_sessizce_ondalik_okumaz():
    from app.services.importer import QualityTracker, _float
    q = QualityTracker()
    assert _float(["1.234"], 0, field="amount_excl_tax", row_no=2, quality=q) is None
    assert _float([" 2.500 "], 0, field="amount_excl_tax", row_no=3, quality=q) is None
    assert _float(["1.234,5"], 0, field="amount_excl_tax", row_no=4, quality=q) == 1234.5
    assert _float(["12.5"], 0, field="amount_excl_tax", row_no=5, quality=q) == 12.5
    assert q.to_dict()["ambiguous_number"]["fields"] == {"amount_excl_tax": 2}


def test_csv_belirsiz_binlik_kalite_sayimi_ve_onizleme_uyarisi(admin_client, db_path):
    csv_metin = ("Sipariş No,Firma,Tedarikçi,Malzeme,Tutar,Onay\r\n"
                 "S1,01,Uydurma Ted,Uydurma Mal,1.234,05.01.2026\r\n"
                 "S2,01,Uydurma Ted,Uydurma Mal, 2.500 ,05.01.2026\r\n"
                 "S3,01,Uydurma Ted,Uydurma Mal,7,05.01.2026\r\n").encode("utf-8-sig")
    r = admin_client.post("/api/import/preview", files={"file": ("u.csv", csv_metin, "text/csv")})
    u = r.json()["uyarilar"]
    assert u and u[0]["sutun"] == 4 and u[0]["sayi"] == 2
    data = {"data_type": "orders", "mode": "merge",
            "mapping_json": json.dumps({"order_no": 0, "company_code": 1, "supplier_name": 2,
                                        "product_name": 3, "amount_excl_tax": 4, "approval_date": 5})}
    r = admin_client.post("/api/import/apply", files={"file": ("u.csv", csv_metin, "text/csv")}, data=data)
    assert r.status_code == 200, r.text                                      # dosya yolunda 422 değil
    assert r.json()["quality"]["ambiguous_number"]["fields"] == {"amount_excl_tax": 2}
    c = sqlite3.connect(db_path)
    assert sorted((x[0] is None, x[0] or 0) for x in c.execute("SELECT amount_excl_tax FROM order_items")) == \
        [(False, 7.0), (True, 0), (True, 0)]                                 # tahmin edilen sayı YAZILMAZ
    c.close()
