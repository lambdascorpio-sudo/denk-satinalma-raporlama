"""Tur 80-A (pano yanıtı madde 5 + 1): firma başına döküm aralığı, veri tazeliği kırılımı, aynı dosya uyarısı. Veriler uydurmadır."""
import io
import json
import sqlite3
from datetime import date, timedelta

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app import database
from tests.test_firma_yetki_detektor import _giris
from tests.test_tesis_cekirdek import SIPARIS_BASLIK, SIPARIS_ESLEME

UC = "/api/analytics/veri-tazeligi"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TARIH_KOLON = "Sipariş Tarihi"


def _db(db_path):
    k = sqlite3.connect(db_path)
    k.row_factory = sqlite3.Row
    return k


def _gun_once(n):
    return (date.today() - timedelta(days=n)).isoformat()


def _xlsx(satirlar):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(SIPARIS_BASLIK + [TARIH_KOLON])
    for s in satirlar:
        ws.append(s)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _satir(no, firma, tarih):
    """SIPARIS_BASLIK sırası test_tesis_cekirdek._s ile: başlık uzunluğu kadar değer + tarih."""
    from tests.test_tesis_cekirdek import _s
    return list(_s(no, firma, f"U{no}")) + [tarih]


def _uygula(client, icerik, dry_run=False):
    esleme = {**SIPARIS_ESLEME, "order_date": len(SIPARIS_BASLIK)}
    return client.post("/api/import/apply", files={"file": ("kurgu.xlsx", icerik, XLSX)},
                       data={"mapping_json": json.dumps(esleme), "data_type": "orders", "mode": "merge",
                             "replace_onay": "false", "dry_run": "true" if dry_run else "false"})


def _son_aralik(db_path):
    k = _db(db_path)
    try:
        r = k.execute("SELECT dokum_araliklari FROM import_runs WHERE dry_run=0 ORDER BY id DESC LIMIT 1").fetchone()
        return json.loads(r[0]) if r and r[0] else None
    finally:
        k.close()


def _firma_kimlik(db_path, kod):
    k = _db(db_path)
    try:
        return k.execute("SELECT id FROM companies WHERE code=?", (kod,)).fetchone()[0]
    finally:
        k.close()


def test_aralik_firma_basina_yazilir(admin_client, db_path):
    r = _uygula(admin_client, _xlsx([_satir("S-1", "A01", "2026-01-10"), _satir("S-2", "A01", "2026-03-05"),
                                     _satir("S-3", "B02", "2025-11-20")]))
    assert r.status_code == 200, r.text
    a = {x["company_id"]: x for x in _son_aralik(db_path)}
    ca, cb = _firma_kimlik(db_path, "A01"), _firma_kimlik(db_path, "B02")
    assert (a[ca]["en_eski"], a[ca]["en_yeni"], a[ca]["satir"]) == ("2026-01-10", "2026-03-05", 2)
    assert (a[cb]["en_eski"], a[cb]["en_yeni"]) == ("2025-11-20", "2025-11-20")


def test_kuru_calistirma_aralik_yazmaz(admin_client, db_path):
    assert _uygula(admin_client, _xlsx([_satir("S-1", "A01", "2026-01-10")]), dry_run=True).status_code == 200
    k = _db(db_path)
    try:
        assert k.execute("SELECT COUNT(*) FROM import_runs WHERE dokum_araliklari IS NOT NULL").fetchone()[0] == 0
    finally:
        k.close()


def test_tarihsiz_dokum_null_yazar_bugun_degil(admin_client, db_path):
    assert _uygula(admin_client, _xlsx([_satir("S-1", "A01", None)])).status_code == 200
    assert _son_aralik(db_path) is None
    b = admin_client.get(UC).json()
    assert b["firmalar"][0]["son_tarih"] is None and b["firmalar"][0]["gun"] is None
    assert b["en_eski_firma"] is None


def test_eski_kayit_dogrulanamadi_null(admin_client, db_path):
    """Kolondan önceki yükleme: aralık NULL → yanıtta null + doğrulanamadı; 0 ya da bugün yazılmaz."""
    assert _uygula(admin_client, _xlsx([_satir("S-1", "A01", _gun_once(40))])).status_code == 200
    k = _db(db_path)
    k.execute("UPDATE import_runs SET dokum_araliklari = NULL")
    k.commit()
    k.close()
    f = admin_client.get(UC).json()["firmalar"][0]
    assert f["dokum_en_eski"] is None and f["dokum_en_yeni"] is None and f["dokum_durumu"] == "dogrulanamadi"
    assert f["son_tarih"] == _gun_once(40) and f["gun"] == 40


def test_genel_tarih_eski_firmayi_gizlemez_mevcut_alanlar_ayni(admin_client, db_path):
    assert _uygula(admin_client, _xlsx([_satir("S-1", "A01", _gun_once(2)), _satir("S-2", "B02", _gun_once(60))])).status_code == 200
    b = admin_client.get(UC).json()
    assert b["veri_tarihi"] == _gun_once(2) and b["gun"] == 2 and b["eski"] is False      # mevcut alanlar değişmez
    assert {"bugun", "esik_gun", "basis"} <= set(b)
    assert [f["gun"] for f in b["firmalar"]] == [60, 2]
    assert b["en_eski_firma"]["gun"] == 60 and b["en_eski_firma"]["son_tarih"] == _gun_once(60)
    assert b["en_eski_firma"]["dokum_en_yeni"] == _gun_once(60) and b["en_eski_firma"]["dokum_durumu"] == "kayitli"


def test_firma_secilince_ayni_sayi(admin_client, db_path):
    assert _uygula(admin_client, _xlsx([_satir("S-1", "A01", _gun_once(2)), _satir("S-2", "B02", _gun_once(60))])).status_code == 200
    cb = _firma_kimlik(db_path, "B02")
    b = admin_client.get(UC, params={"company_id": cb}).json()
    assert b["veri_tarihi"] == _gun_once(60)
    assert [f["company_id"] for f in b["firmalar"]] == [cb] and b["firmalar"][0]["son_tarih"] == b["veri_tarihi"]


def test_firma_yetkisi_kirilima_uyar(admin_client, db_path):
    assert _uygula(admin_client, _xlsx([_satir("S-1", "A01", _gun_once(2)), _satir("S-2", "B02", _gun_once(60))])).status_code == 200
    from tests.test_firma_yetki_detektor import _izleyici_ac
    ca, cb = _firma_kimlik(db_path, "A01"), _firma_kimlik(db_path, "B02")
    _izleyici_ac(admin_client, "kurgu_a", firmalar=[ca])
    with TestClient(admin_client.app) as c:
        _giris(c, "kurgu_a", "Gecici-1234", "Kurgu-Yeni-1234")
        g = c.get(UC)
        assert g.status_code == 200
        b = g.json()
        assert [f["company_id"] for f in b["firmalar"]] == [ca]
        assert b["en_eski_firma"]["company_id"] == ca
        assert c.get(UC, params={"company_id": cb}).status_code == 403


def test_yukleme_gecmisi_firma_araligini_tasimaz(admin_client):
    assert _uygula(admin_client, _xlsx([_satir("S-1", "A01", "2026-01-10")])).status_code == 200
    k = admin_client.get("/api/import/runs").json()["kayitlar"]
    assert k and all("dokum_araliklari" not in x for x in k)


# ── Madde 1: aynı dosya ──────────────────────────────────────────────────────────────────────────────────────────────────


def test_ayni_dosya_uyarir_islem_calisir_ciftlemez(admin_client, db_path):
    icerik = _xlsx([_satir("S-1", "A01", "2026-01-10")])
    ilk = _uygula(admin_client, icerik).json()
    assert ilk["ok"] is True and "ayni_dosya" not in ilk
    ikinci = _uygula(admin_client, icerik).json()
    assert ikinci["ok"] is True and ikinci["import_run_id"] != ilk["import_run_id"]
    assert ikinci["ayni_dosya"]["mesaj"].startswith("Bu dosya daha önce yüklendi: ")
    k = _db(db_path)
    try:
        assert k.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0] == 1
    finally:
        k.close()


def test_kuru_calistirma_onceki_sayilmaz(admin_client):
    icerik = _xlsx([_satir("S-1", "A01", "2026-01-10")])
    assert _uygula(admin_client, icerik, dry_run=True).status_code == 200
    gercek = _uygula(admin_client, icerik).json()
    assert "ayni_dosya" not in gercek
    kuru = _uygula(admin_client, icerik, dry_run=True).json()
    assert "ayni_dosya" in kuru                        # gerçek yüklemeden sonra deneme de uyarılır


def test_farkli_icerik_uyarmaz(admin_client):
    assert _uygula(admin_client, _xlsx([_satir("S-1", "A01", "2026-01-10")])).status_code == 200
    assert "ayni_dosya" not in _uygula(admin_client, _xlsx([_satir("S-2", "A01", "2026-01-11")])).json()


def test_goc_import_runs_kolonu_eski_satir_null(admin_client, db_path):
    k = _db(db_path)
    try:
        k.execute("INSERT INTO import_runs(kaynak_tur, data_type) VALUES ('excel', 'orders')")
        database.goc_t80a(k)
        k.commit()
        assert k.execute("SELECT dokum_araliklari FROM import_runs ORDER BY id DESC LIMIT 1").fetchone()[0] is None
    finally:
        k.close()


# ─── Tur 80 denetim: geçersiz yükleme kaydı, tesis kısıtı, firma adı ─────
def _yaz(db_path, sorgu, *p):
    k = sqlite3.connect(db_path)
    k.execute(sorgu, p)
    k.commit()
    k.close()


def _geri_alindi(db_path, run_id):
    _yaz(db_path, "INSERT INTO audit_log(action, detail, ok) VALUES('veri_geri_al', ?, 1)", json.dumps({"kapsam": {"run_id": run_id}}))


def _firma_satiri(client, db_path, kod):
    cid = _firma_kimlik(db_path, kod)
    return next(f for f in client.get(UC).json()["firmalar"] if f["company_id"] == cid)


def test_geri_alinan_yukleme_araligi_kullanilmaz_oncekine_doner(admin_client, db_path):
    t1, t2 = _gun_once(30), _gun_once(3)
    _uygula(admin_client, _xlsx([_satir("S-1", "A01", t1)]))
    ikinci = _uygula(admin_client, _xlsx([_satir("S-2", "A01", t2)])).json()
    assert _firma_satiri(admin_client, db_path, "A01")["dokum_en_yeni"] == t2
    _geri_alindi(db_path, ikinci["import_run_id"])
    f = _firma_satiri(admin_client, db_path, "A01")
    assert f["dokum_en_yeni"] == t1 and f["dokum_durumu"] == "kayitli"


def test_tek_yukleme_geri_alininca_dogrulanamadi(admin_client, db_path):
    j = _uygula(admin_client, _xlsx([_satir("S-1", "A01", _gun_once(3))])).json()
    _geri_alindi(db_path, j["import_run_id"])
    f = _firma_satiri(admin_client, db_path, "A01")
    assert f["dokum_en_eski"] is None and f["dokum_en_yeni"] is None and f["dokum_durumu"] == "dogrulanamadi"


@pytest.mark.parametrize("eylem", ["geri_donus", "veri_sifirla", "veri_fabrika", "veri_sil"])
def test_donus_oncesi_kayit_dogrulanamadi_sonrasi_kayitli(admin_client, db_path, eylem):
    _uygula(admin_client, _xlsx([_satir("S-1", "A01", _gun_once(3))]))
    _yaz(db_path, "INSERT INTO audit_log(ts, action, ok) VALUES('2020-06-01 00:00:00', ?, 1)", eylem)
    assert _firma_satiri(admin_client, db_path, "A01")["dokum_durumu"] == "kayitli"     # yükleme olaydan sonra
    _yaz(db_path, "UPDATE import_runs SET ts = '2020-01-01 00:00:00'")                  # yükleme olaydan önce
    f = _firma_satiri(admin_client, db_path, "A01")
    assert f["dokum_en_yeni"] is None and f["dokum_durumu"] == "dogrulanamadi"


def test_basarisiz_donus_kaydi_kesmez(admin_client, db_path):
    _uygula(admin_client, _xlsx([_satir("S-1", "A01", _gun_once(3))]))
    _yaz(db_path, "UPDATE import_runs SET ts = '2020-01-01 00:00:00'")
    _yaz(db_path, "INSERT INTO audit_log(ts, action, ok) VALUES('2020-06-01 00:00:00', 'geri_donus', 0)")
    assert _firma_satiri(admin_client, db_path, "A01")["dokum_durumu"] == "kayitli"


def test_geri_alinan_dosya_yuklendi_denmez(admin_client, db_path):
    icerik = _xlsx([_satir("S-1", "A01", "2026-01-10")])
    ilk = _uygula(admin_client, icerik).json()
    _geri_alindi(db_path, ilk["import_run_id"])
    assert "ayni_dosya" not in _uygula(admin_client, icerik).json()


def test_sifirlama_oncesi_dosya_yuklendi_denmez(admin_client, db_path):
    icerik = _xlsx([_satir("S-1", "A01", "2026-01-10")])
    _uygula(admin_client, icerik)
    _yaz(db_path, "UPDATE import_runs SET ts = '2020-01-01 00:00:00'")
    _yaz(db_path, "INSERT INTO audit_log(ts, action, ok) VALUES('2020-06-01 00:00:00', 'veri_sifirla', 1)")
    assert "ayni_dosya" not in _uygula(admin_client, icerik).json()


def test_tesis_kisitli_kullanici_firma_geneli_aralik_gormez(admin_client, db_path):
    import contextvars
    from app.services.analytics.veri_tazeligi import firma_tazeligi
    _uygula(admin_client, _xlsx([_satir("S-1", "A01", _gun_once(3))]))
    cid = _firma_kimlik(db_path, "A01")

    def coz():
        database._TESIS.set(database.TesisKapsami(frozenset(), frozenset({cid})))
        k = database.get_db()
        try:
            return firma_tazeligi(k)
        finally:
            k.close()
    satir = contextvars.copy_context().run(coz)["firmalar"][0]
    assert satir["dokum_en_eski"] is None and satir["dokum_en_yeni"] is None and satir["dokum_durumu"] == "dogrulanamadi"
    assert satir["son_tarih"] is not None
    assert _firma_satiri(admin_client, db_path, "A01")["dokum_durumu"] == "kayitli"     # kısıtsız yönetici aralığı görür


def test_firma_metni_aciklama_yoksa_kod(admin_client, db_path):
    _uygula(admin_client, _xlsx([_satir("S-1", "A01", _gun_once(3))]))
    assert _firma_satiri(admin_client, db_path, "A01")["firma"] == "A01"              # açıklama yok: kod
    _yaz(db_path, "UPDATE companies SET name = 'Uydurma Firma Aciklamasi' WHERE code = 'A01'")
    assert _firma_satiri(admin_client, db_path, "A01")["firma"] == "Uydurma Firma Aciklamasi"
    _yaz(db_path, "UPDATE companies SET name = '   ' WHERE code = 'A01'")
    assert _firma_satiri(admin_client, db_path, "A01")["firma"] == "A01"              # boşluk açıklama değil


def test_yalniz_kendi_kisitli_kullanici_firma_geneli_aralik_gormez(admin_client, db_path, monkeypatch):
    import contextvars
    from app.services.analytics import veri_tazeligi
    _uygula(admin_client, _xlsx([_satir("S-1", "A01", _gun_once(3))]))

    def okunmamali(_conn):
        raise AssertionError("kısıtlı kullanıcı için firma geneli döküm aralığı okundu")
    monkeypatch.setattr(veri_tazeligi, "son_dokum_araliklari", okunmamali)

    def coz():
        database.siparis_kapsami_ayarla({"Uydurma Alici"})
        k = database.get_db()
        try:
            return veri_tazeligi.firma_tazeligi(k)
        finally:
            k.close()
    assert "firmalar" in contextvars.copy_context().run(coz)


@pytest.mark.parametrize("eylem", ["geri_donus", "veri_fabrika"])
def test_kesme_oncesi_geri_alma_ayni_kimlikli_yeni_yuklemeye_yapismaz(admin_client, db_path, eylem):
    _uygula(admin_client, _xlsx([_satir("S-1", "A01", _gun_once(3))]))
    k = _db(db_path)
    try:
        rid = k.execute("SELECT MAX(id) FROM import_runs").fetchone()[0]
    finally:
        k.close()
    _yaz(db_path, "INSERT INTO audit_log(ts, action, ok, detail) VALUES('2020-05-01 00:00:00', 'veri_geri_al', 1, ?)",
         json.dumps({"kapsam": {"run_id": rid}}))
    assert _firma_satiri(admin_client, db_path, "A01")["dokum_durumu"] == "dogrulanamadi"
    _yaz(db_path, "INSERT INTO audit_log(ts, action, ok) VALUES('2020-06-01 00:00:00', ?, 1)", eylem)
    assert _firma_satiri(admin_client, db_path, "A01")["dokum_durumu"] == "kayitli"
