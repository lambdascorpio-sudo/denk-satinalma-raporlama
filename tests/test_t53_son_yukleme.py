"""Tur 53 P3 · R5 (KAPI kararı): "yalnız son yükleme geri alınır" SUNUCUDA zorlanır.

İstemcide Geri al yalnız son satırda; eski bağlantı (`islem=geri_al&run=`) ya da doğrudan istekle daha eski bir
yükleme geri alınmak istenirse deneme sayımı da uygulama da 409 + Türkçe neden döner, hiçbir kayıt değişmez.
"Son" = en büyük numaralı gerçek (kuru olmayan) ve veri yazmış olabilecek yükleme (settings_.SON_YUKLEME_KOSULU).
"""
import json

from tests.test_t14f_veri_yonetimi import SH, SM, XLSX, _q, _uygula, _xlsx, _yukle

SATIR_A = ["S-1", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Vida", 100, "10.03.2024"]
SATIR_B = ["S-2", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Pul", 50, "11.03.2024"]


def test_son_olmayan_yukleme_409_neden_ve_hicbir_sey_degismez(admin_client, db_path):
    r1 = _yukle(admin_client, SH, [SATIR_A], SM, "orders")["import_run_id"]
    r2 = _yukle(admin_client, SH, [SATIR_B], SM, "orders")["import_run_id"]
    s = admin_client.post("/api/settings/veri/sayim", json={"islem": "geri_al", "run_id": r1})
    assert s.status_code == 409
    neden = s.json()["detail"]
    assert neden.startswith(f"Yalnız son yükleme geri alınır: #{r1} en son yükleme değil (son yükleme #{r2}")
    assert "Yedekler › Tehlikeli işlemler" in neden
    # sayım atlanıp doğrudan uygulama da kapıya takılır (onay ve beklenen sayı doğru olsa bile)
    u = admin_client.post("/api/settings/veri/uygula", json={"islem": "geri_al", "run_id": r1, "onay": f"#{r1}",
                                                            "beklenen_toplam": 1, "beklenen_geri_donen": 0})
    assert u.status_code == 409 and "Yalnız son yükleme geri alınır" in u.json()["detail"]
    assert _q(db_path, "SELECT order_no FROM purchase_orders ORDER BY order_no") == [("S-1",), ("S-2",)]
    # reddedilen deneme denetim kaydına düşer (kim, ne, neden)
    assert _q(db_path, "SELECT count(*) FROM audit_log WHERE action='veri_geri_al'")[0][0] >= 1
    # son yükleme geri alınır
    _sj, r = _uygula(admin_client, {"islem": "geri_al", "run_id": r2})
    assert r.status_code == 200, r.text
    assert _q(db_path, "SELECT order_no FROM purchase_orders") == [("S-1",)]


def test_kuru_calistirma_son_yukleme_sayilmaz(admin_client, db_path):
    gercek = _yukle(admin_client, SH, [SATIR_A], SM, "orders")["import_run_id"]
    r = admin_client.post("/api/import/apply", files={"file": ("u.xlsx", _xlsx(SH, [SATIR_B]), XLSX)},
                          data={"mapping_json": json.dumps(SM), "data_type": "orders", "mode": "merge",
                                "dry_run": "true"})
    kuru = r.json()["import_run_id"]
    assert kuru > gercek
    _sj, u = _uygula(admin_client, {"islem": "geri_al", "run_id": gercek})
    assert u.status_code == 200, u.text
    assert _q(db_path, "SELECT count(*) FROM purchase_orders") == [(0,)]


def test_olmayan_yukleme_kendi_nedenini_korur(admin_client):
    _yukle(admin_client, SH, [SATIR_A], SM, "orders")
    r = admin_client.post("/api/settings/veri/sayim", json={"islem": "geri_al", "run_id": 9999})
    assert r.status_code == 404 and "#9999 numaralı yükleme yok" in r.json()["detail"]


# ── Ek (KAPI): adım adım geri alma — "geri alındı" denetim kaydından (şemasız) ─────────────────────────────────────
def _denetim_ekle(db_path, action, detail, ok):
    import sqlite3
    c = sqlite3.connect(db_path)
    try:
        c.execute("INSERT INTO audit_log(user_id, username, action, target, detail, ok) VALUES(1, 'admin', ?, ?, ?, ?)",
                  (action, "geri_al", json.dumps(detail), ok))
        c.commit()
    finally:
        c.close()


def test_adim_adim_son_geri_alininca_oncekisi_geri_alinir(admin_client, db_path):
    r1 = _yukle(admin_client, SH, [SATIR_A], SM, "orders")["import_run_id"]
    r2 = _yukle(admin_client, SH, [SATIR_B], SM, "orders")["import_run_id"]
    runs = admin_client.get("/api/import/runs").json()
    assert runs["son_geri_alinabilir"] == r2
    assert all(k["geri_alindi"] is False for k in runs["kayitlar"])
    _sj, r = _uygula(admin_client, {"islem": "geri_al", "run_id": r2})
    assert r.status_code == 200, r.text
    runs = admin_client.get("/api/import/runs").json()
    assert runs["son_geri_alinabilir"] == r1
    assert {k["id"]: k["geri_alindi"] for k in runs["kayitlar"]} == {r2: True, r1: False}
    _sj, r = _uygula(admin_client, {"islem": "geri_al", "run_id": r1})          # bir önceki artık geri alınır
    assert r.status_code == 200, r.text
    assert _q(db_path, "SELECT count(*) FROM purchase_orders") == [(0,)]
    assert admin_client.get("/api/import/runs").json()["son_geri_alinabilir"] is None


def test_geri_alinmis_yukleme_yeniden_geri_alinamaz_409(admin_client):
    _yukle(admin_client, SH, [SATIR_A], SM, "orders")
    r2 = _yukle(admin_client, SH, [SATIR_B], SM, "orders")["import_run_id"]
    _uygula(admin_client, {"islem": "geri_al", "run_id": r2})
    for uc in ("sayim", "uygula"):
        r = admin_client.post(f"/api/settings/veri/{uc}", json={"islem": "geri_al", "run_id": r2, "onay": f"#{r2}",
                                                               "beklenen_toplam": 1, "beklenen_geri_donen": 0})
        assert r.status_code == 409 and f"#{r2} zaten geri alındı" in r.json()["detail"], (uc, r.text)


def test_basarisiz_geri_alma_kaydi_geri_alindi_sayilmaz(admin_client, db_path):
    r1 = _yukle(admin_client, SH, [SATIR_A], SM, "orders")["import_run_id"]
    r2 = _yukle(admin_client, SH, [SATIR_B], SM, "orders")["import_run_id"]
    # yarım kalan / hata veren geri alma kaydı (ok=0): r2 hâlâ son yükleme, r1 kilitli
    _denetim_ekle(db_path, "veri_geri_al", {"kapsam": {"islem": "geri_al", "run_id": r2}, "hata": "x"}, 0)
    r = admin_client.post("/api/settings/veri/sayim", json={"islem": "geri_al", "run_id": r1})
    assert r.status_code == 409 and f"son yükleme #{r2}" in r.json()["detail"]
    assert admin_client.get("/api/import/runs").json()["son_geri_alinabilir"] == r2
    # başka eylemin başarılı kaydı (aynı run_id) da sayılmaz — eylem adı birebir
    _denetim_ekle(db_path, "veri_sil", {"kapsam": {"islem": "sil", "run_id": r2}}, 1)
    assert admin_client.get("/api/import/runs").json()["son_geri_alinabilir"] == r2


def test_yedege_donusten_onceki_geri_alma_kaydi_sayilmaz(admin_client, db_path):
    r1 = _yukle(admin_client, SH, [SATIR_A], SM, "orders")["import_run_id"]
    r2 = _yukle(admin_client, SH, [SATIR_B], SM, "orders")["import_run_id"]
    _denetim_ekle(db_path, "veri_geri_al", {"kapsam": {"islem": "geri_al", "run_id": r2}}, 1)
    assert admin_client.get("/api/import/runs").json()["son_geri_alinabilir"] == r1
    # yedeğe dönüş veriyi (r2 dahil) geri getirmiş olabilir; eski "geri alındı" kaydı artık sayılmaz → r2 yine son
    _denetim_ekle(db_path, "geri_donus", {"oncesi_yedek": "x"}, 1)
    assert admin_client.get("/api/import/runs").json()["son_geri_alinabilir"] == r2
    r = admin_client.post("/api/settings/veri/sayim", json={"islem": "geri_al", "run_id": r1})
    assert r.status_code == 409
