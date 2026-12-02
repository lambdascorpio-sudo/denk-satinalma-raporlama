"""Tur 16F — "İlk satır: başlık / veri" seçiminde donma. UYDURMA veri.

Seçim dosyayı YENİDEN YÜKLETMEZ: ilk önizleme `yukleme_belirteci` döner; sonraki önizleme `yukleme` ile istenir, dosya
yeniden okunmaz ve sonuç dosyayla istenenin AYNISIDIR. Belirteç yalnız sahibinde geçerli (başkası / süresi dolmuş →
410), bellek sınırlı. Tanıma büyük dosyada tabakalı örnekle (`tanima.ornek` dayanağı açık). İlk satır kaybı yok."""
import json
import sqlite3

import pytest

from app.routers import import_ as R
from app.services.sources import ExcelKaynak

SATIRLAR = [
    ["Z01", "S-100", "15.03.2025", "Uyd Tedarik A.Ş.", "Uyd Malzeme 1", "5", "12,50", "TRY", "62,50"],
    ["Z01", "S-101", "16.03.2025", "Uyd Yapı Ltd. Şti.", "Uyd Malzeme 2", "3", "10,00", "TRY", "30,00"],
    ["Z01", "S-102", "17.03.2025", "Uyd Tedarik A.Ş.", "Uyd Malzeme 3", "2", "7,25", "USD", "14,50"],
]
ESLEME = {"company_code": 0, "order_no": 1, "approval_date": 2, "supplier_name": 3, "product_name": 4, "quantity": 5,
          "unit_price": 6, "currency": 7, "amount_excl_tax": 8}
KARSILASTIR = ("headers", "preview_rows", "total_rows", "uyarilar", "suggested_mappings", "tur_onerisi")


def _csv(rows):
    return "\n".join(",".join(f'"{v}"' for v in r) for r in rows).encode("utf-8")


@pytest.fixture(autouse=True)
def _bos_onbellek():
    R._ONBELLEK.bosalt()
    yield
    R._ONBELLEK.bosalt()


@pytest.fixture
def okuma_sayaci(monkeypatch):
    sayac = {"n": 0}
    asil = ExcelKaynak._ham

    def say(self, p):
        sayac["n"] += 1
        return asil(self, p)
    monkeypatch.setattr(ExcelKaynak, "_ham", say)
    return sayac


def _ayni(a, b):
    for k in KARSILASTIR:
        assert a.get(k) == b.get(k), k
    for k in ("baslik_yok", "baslik_satiri", "parametreler", "ayiklanan", "baslik_secildi", "uygulandi"):
        assert a["dosya"][k] == b["dosya"][k], k
    assert json.dumps(a["tanima"]["turler"], sort_keys=True) == json.dumps(b["tanima"]["turler"], sort_keys=True)


def test_belirtecle_gecis_dosyayi_yeniden_okumaz_sonuc_dosyayla_ayni(admin_client, okuma_sayaci):
    f = {"file": ("e.csv", _csv(SATIRLAR))}
    r0 = admin_client.post("/api/import/preview", files=f, data={"otomatik_baslik": "true"}).json()
    tok = r0["yukleme_belirteci"]
    assert tok and r0["dosya"]["baslik_yok"] is True and r0["total_rows"] == 3
    assert okuma_sayaci["n"] == 1
    for yok in ("false", "true", "false", "true"):
        r = admin_client.post("/api/import/preview", data={"yukleme": tok, "otomatik_baslik": "true", "baslik_yok": yok})
        assert r.status_code == 200, r.text
        assert r.json()["yukleme_belirteci"] == tok
    assert okuma_sayaci["n"] == 1          # geçişler dosyaya dokunmaz (yalnız ilk yükleme okudu)
    # sonuç = aynı parametrelerle dosyanın kendisi (önbelleksiz yol)
    for yok in ("false", "true"):
        r_tok = admin_client.post("/api/import/preview", data={"yukleme": tok, "otomatik_baslik": "true", "baslik_yok": yok}).json()
        R._ONBELLEK.bosalt()
        r_dosya = admin_client.post("/api/import/preview", files=f, data={"otomatik_baslik": "true", "baslik_yok": yok}).json()
        _ayni(r_tok, r_dosya)
        tok = r_dosya["yukleme_belirteci"]
    assert r_dosya["dosya"]["baslik_secildi"] is True and r_dosya["preview_rows"][0][1] == "S-100"


def test_baskasinin_ya_da_bilinmeyen_belirtec_410_bos_istek_400(admin_client, db_path):
    from fastapi.testclient import TestClient
    from app.auth import hash_password
    from app.main import app
    tok = admin_client.post("/api/import/preview", files={"file": ("e.csv", _csv(SATIRLAR))},
                            data={"otomatik_baslik": "true"}).json()["yukleme_belirteci"]
    salt, h = hash_password("Uyd-Baska-2026")
    con = sqlite3.connect(db_path)
    con.execute("INSERT INTO users(username, password_hash, salt, role, must_change_password) VALUES('uyd_admin2',?,?,'admin',0)",
                (h, salt))
    con.commit()
    con.close()
    with TestClient(app) as baska:
        assert baska.post("/api/auth/login", json={"username": "uyd_admin2", "password": "Uyd-Baska-2026"}).status_code == 200
        r = baska.post("/api/import/preview", data={"yukleme": tok, "otomatik_baslik": "true", "baslik_yok": "false"})
        assert r.status_code == 410 and "yeniden gönderin" in r.json()["detail"]
    r = admin_client.post("/api/import/preview", data={"yukleme": "uyd-yok", "otomatik_baslik": "true"})
    assert r.status_code == 410
    assert admin_client.post("/api/import/preview", data={"otomatik_baslik": "true"}).status_code == 400
    # sahibi hâlâ kullanabilir
    assert admin_client.post("/api/import/preview", data={"yukleme": tok, "otomatik_baslik": "true"}).status_code == 200


def test_sure_dolunca_ve_adet_asilinca_temizlenir(admin_client, monkeypatch):
    f = {"file": ("e.csv", _csv(SATIRLAR))}
    t1 = admin_client.post("/api/import/preview", files=f, data={"otomatik_baslik": "true"}).json()["yukleme_belirteci"]
    monkeypatch.setattr(R, "ONBELLEK_ADET", 1)
    t2 = admin_client.post("/api/import/preview", files=f, data={"otomatik_baslik": "true"}).json()["yukleme_belirteci"]
    assert admin_client.post("/api/import/preview", data={"yukleme": t1, "otomatik_baslik": "true"}).status_code == 410
    assert admin_client.post("/api/import/preview", data={"yukleme": t2, "otomatik_baslik": "true"}).status_code == 200
    monkeypatch.setattr(R, "ONBELLEK_SURE_SN", -1)
    assert admin_client.post("/api/import/preview", data={"yukleme": t2, "otomatik_baslik": "true"}).status_code == 410
    assert len(R._ONBELLEK._d) == 0


def test_veri_degisince_onbellek_sonucu_yeniden_hesaplanir(admin_client):
    f = {"file": ("e.csv", _csv(SATIRLAR))}
    tok = admin_client.post("/api/import/preview", files=f, data={"otomatik_baslik": "true"}).json()["yukleme_belirteci"]
    iz0 = R._veri_izi()
    s = admin_client.post("/api/import/apply", files=f, data={"data_type": "orders", "mapping_json": json.dumps(ESLEME),
                                                              "baslik_yok": "true", "rates_json": json.dumps({"USD": 40.0})}).json()
    assert s["total_rows"] == 3
    assert R._veri_izi() != iz0             # yükleme kaydı + öğrenilmiş eşleme değişti → aynı anahtar kullanılmaz
    r = admin_client.post("/api/import/preview", data={"yukleme": tok, "otomatik_baslik": "true"}).json()
    assert r["total_rows"] == 3


def test_tabakali_ornek_bas_orta_son_ve_belirlenimci():
    rows = [[i] for i in range(5000)]
    o = R.tabakali_ornek(rows)
    assert len(o) == 2000 and o[0] == [0] and o[-1][0] >= 4997 and o == R.tabakali_ornek(rows)
    assert R.tabakali_ornek(rows[:1500]) == rows[:1500]


def test_buyuk_dosyada_tanima_ornek_dayanagi_ve_ilk_satir_kaybi_yok(admin_client):
    rows = [["Z01", f"S-{1000 + i}", f"{1 + i % 28:02d}.03.2025", f"Uyd Tedarik {i % 7} A.Ş.", f"Uyd Malzeme {i % 50}",
             str(1 + i % 9), "12,50", "TRY", f"{(1 + i % 9) * 12.5:.2f}".replace(".", ",")] for i in range(2500)]
    f = {"file": ("buyuk.csv", _csv(rows))}
    r = admin_client.post("/api/import/preview", files=f, data={"otomatik_baslik": "true"}).json()
    assert r["dosya"]["baslik_yok"] is True and r["total_rows"] == 2500 and r["preview_rows"][0][1] == "S-1000"
    assert r["tanima"]["ornek"] == {"satir": 2000, "toplam": 2500, "yontem": "tabakali"}
    tok = r["yukleme_belirteci"]
    b = admin_client.post("/api/import/preview", data={"yukleme": tok, "otomatik_baslik": "true", "baslik_yok": "false"}).json()
    assert b["total_rows"] == 2499 and b["dosya"]["baslik_secildi"] is True
    v = admin_client.post("/api/import/preview", data={"yukleme": tok, "otomatik_baslik": "true", "baslik_yok": "true"}).json()
    assert v["total_rows"] == 2500 and v["dosya"]["baslik_secildi"] is True and v["dosya"]["parametreler"]["baslik_yok"] is True
    kuru = admin_client.post("/api/import/apply", files=f, data={
        "data_type": "orders", "mapping_json": json.dumps(ESLEME), "dry_run": "true",
        "baslik_yok": "true" if v["dosya"]["parametreler"].get("baslik_yok") else "false"}).json()
    assert kuru["total_rows"] == 2500       # uygulama önizlemeyle aynı kararla: 1. satır kayıt
