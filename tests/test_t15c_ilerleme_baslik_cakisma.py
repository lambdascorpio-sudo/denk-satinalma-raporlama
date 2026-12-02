"""Tur 15C — Veri yönetimi ilerlemesi (m13-veri-akis C) · "Başlık satırını değiştir" (m13-tanima A/B) ·
anahtar çakışma listesi (T13K `anahtar_cakisma`). Uydurma veri; gerçek firma/ürün adı yok.

Kilitler:
- İlerleme sunucudan okunur, tablo başına işlenen satır YALNIZ tablonun deyimi bitince artar (sahte yüzde yok);
  yarıda kesilirse `geri_sarildi` ve hiçbir değişiklik kalmaz (PUAN karar 3); başka anahtar → "yok".
- Başlık satırı elle seçilince önizleme o satırdan okunur, öneri satırı ve seçim açıkça döner.
- Çakışma listesi salt okur, yalnız yönetici."""
import io
import json
import sqlite3

import openpyxl
import pytest

from app import database
from app.services import veri_yonetimi as vy

XLSX = "application/octet-stream"
SH = ["Sipariş No", "Firma Kodu", "Firma Adı", "Tedarikçi Adı", "Malzeme Adı", "Tutar", "Onay Tarihi"]
SM = {"order_no": 0, "company_code": 1, "company_name": 2, "supplier_name": 3, "product_name": 4,
      "amount_excl_tax": 5, "approval_date": 6}


def _xlsx(rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def _seed(c):
    r = c.post("/api/import/apply", files={"file": ("uyd.xlsx", _xlsx([SH,
               ["S-1", "A1", "Uyd Firma A", "Uyd Ted 1", "Uyd Vida", 100, "10.03.2024"],
               ["S-1", "A1", "Uyd Firma A", "Uyd Ted 1", "Uyd Pul", 50, "10.03.2024"],
               ["S-2", "B2", "Uyd Firma B", "Uyd Ted 2", "Uyd Somun", 70, "11.04.2024"]]), XLSX)},
               data={"mapping_json": json.dumps(SM), "data_type": "orders", "mode": "merge", "dry_run": "false"})
    assert r.status_code == 200, r.text[:300]


def _n(db_path, t):
    c = sqlite3.connect(db_path)
    try:
        return c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
    finally:
        c.close()


def _uygula(c, kapsam, anahtar, **ek):
    sj = c.post("/api/settings/veri/sayim", json=kapsam).json()
    body = dict(kapsam, onay=ek.pop("onay", sj["onay_metni"]), beklenen_toplam=sj["toplam"],
                beklenen_geri_donen=sj["toplam_geri_donen"], ilerleme_anahtari=anahtar, **ek)
    return sj, c.post("/api/settings/veri/uygula", json=body)


# ─── İlerleme ────────────────────────────────────────────────────────────────────────────────────────────────

def test_ilerleme_tablo_sirasi_ve_tablo_basina_islenen(admin_client, db_path, monkeypatch):
    _seed(admin_client)
    goruntu = {}

    def kaydet(adim, uygula):
        if uygula:
            goruntu[adim] = vy.ilerleme_oku("pencere-1")
    monkeypatch.setattr(vy, "ara_adim", kaydet)
    sj, r = _uygula(admin_client, {"islem": "sifirla"}, "pencere-1")
    assert r.status_code == 200, r.text
    beklenen = {x["tablo"]: x["satir"] for x in sj["tablolar"]}
    once = goruntu["silme_oncesi"]
    assert once["durum"] == "yurutuluyor" and once["islem"] == "sifirla"
    assert [x["tablo"] for x in once["tablolar"]] == [x["tablo"] for x in sj["tablolar"]]   # sayımın sırası
    assert all(x["durum"] == "bekliyor" and x["islenen"] == 0 for x in once["tablolar"])
    assert {x["tablo"]: x["beklenen"] for x in once["tablolar"]} == beklenen
    sonra = goruntu["silme_sonrasi"]
    assert {x["tablo"]: x["islenen"] for x in sonra["tablolar"]} == beklenen
    assert all(x["durum"] == "tamam" for x in sonra["tablolar"])
    assert goruntu["commit_oncesi"]["durum"] == "kaydediliyor"
    son = admin_client.get("/api/settings/veri/ilerleme", params={"anahtar": "pencere-1"}).json()
    assert son["durum"] == "bitti" and "bitis" in son
    assert not any("yuzde" in k or "oran" in k for k in son)              # sahte yüzde alanı yok
    assert admin_client.get("/api/settings/veri/ilerleme", params={"anahtar": "baska"}).json() == {"durum": "yok"}
    assert admin_client.get("/api/settings/veri/ilerleme").json() == {"durum": "yok"}


def test_ilerleme_yarida_kesilirse_geri_sarildi_ve_degisiklik_yok(admin_client, db_path, monkeypatch):
    _seed(admin_client)
    once = _n(db_path, "purchase_orders")

    def patla(adim, uygula):
        if adim == "silme_sonrasi" and uygula:
            raise RuntimeError("enjekte hata")
    monkeypatch.setattr(vy, "ara_adim", patla)
    _sj, r = _uygula(admin_client, {"islem": "sifirla"}, "p2")
    assert r.status_code == 500
    j = admin_client.get("/api/settings/veri/ilerleme", params={"anahtar": "p2"}).json()
    assert j["durum"] == "geri_sarildi"
    assert _n(db_path, "purchase_orders") == once


def test_ilerleme_onay_hatasinda_yapilmadi(admin_client, db_path):
    _seed(admin_client)
    _sj, r = _uygula(admin_client, {"islem": "sifirla"}, "p3", onay="yanlis")
    assert r.status_code == 400
    j = admin_client.get("/api/settings/veri/ilerleme", params={"anahtar": "p3"}).json()
    assert j["durum"] == "yapilmadi" and j["tablolar"] == []


def test_yeni_uclar_yalniz_yonetici(admin_client):
    admin_client.post("/api/auth/users", json={"username": "uyd15c", "password": "Gecici-123", "role": "viewer"})
    admin_client.post("/api/auth/logout")
    admin_client.post("/api/auth/login", json={"username": "uyd15c", "password": "Gecici-123"})
    admin_client.post("/api/auth/change-password", json={"old_password": "Gecici-123", "new_password": "Izleyici-2026"})
    assert admin_client.get("/api/settings/veri/ilerleme", params={"anahtar": "x"}).status_code == 403
    assert admin_client.get("/api/settings/anahtar-cakisma").status_code == 403


# ─── Başlık satırını değiştir ───────────────────────────────────────────────────────────────────────────────

BASLIKLI = [["UYD RAPOR BASLIGI"], ["Donem 01.2024"], [None],
            ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Tutar"],
            ["S-1", "A1", "Uyd Ted", 10], ["S-2", "A1", "Uyd Ted", 20], ["S-3", "A1", "Uyd Ted", 30]]


def _onizle(c, **form):
    return c.post("/api/import/preview", files={"file": ("uyd.xlsx", _xlsx(BASLIKLI), XLSX)}, data=form)


def test_baslik_satiri_elle_secilince_o_satirdan_okunur(admin_client):
    oto = _onizle(admin_client, otomatik_baslik="true").json()
    assert oto["dosya"]["baslik_satiri"] == 3 and oto["dosya"]["elle"] is False
    assert oto["headers"][:2] == ["Sipariş No", "Firma Kodu"]
    assert [s["satir"] for s in oto["dosya"]["ilk_satirlar"]] == [0, 1, 3, 4, 5, 6]     # boş satır seçilemez
    elle = _onizle(admin_client, otomatik_baslik="false", header_row="4").json()
    d = elle["dosya"]
    assert d["elle"] is True and d["uygulandi"] is True and d["baslik_satiri"] == 4 and d["oneri_satiri"] == 3
    assert d["parametreler"]["baslik_satiri"] == 4 and d["parametreler"]["baslik_satir_sayisi"] == 1
    assert elle["headers"][0] == "S-1" and elle["total_rows"] == 2
    assert "siz seçtiniz" in d["kanit"] and "4. satır" in d["kanit"]
    # aynı satırı elle seçmek otomatik okumayla aynı başlıkları verir
    ayni = _onizle(admin_client, otomatik_baslik="false", header_row="3").json()
    assert ayni["headers"] == oto["headers"] and ayni["total_rows"] == oto["total_rows"]


def test_baslik_satiri_gecersiz(admin_client):
    assert _onizle(admin_client, header_row="-1").status_code == 400
    r = _onizle(admin_client, header_row="999")          # Tur 15H ş: dosya dışı → 400 + neden (sessiz otomatik yok)
    assert r.status_code == 400 and "dosyada yok" in r.json()["detail"]


# ─── Anahtar çakışma listesi ────────────────────────────────────────────────────────────────────────────────

def test_anahtar_cakisma_listesi_salt_okur(admin_client, db_path):
    assert admin_client.get("/api/settings/anahtar-cakisma").json()["toplam"] == 0
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES (1, 'A1', 'Uyd Firma A')")
    for i, no in ((1, "000012"), (2, "12"), (3, "13")):
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, source) VALUES (?, ?, 1, 'SA')", (i, no))
    c.execute("UPDATE purchase_orders SET order_key=NULL")
    database.anahtar_tamamla(c)
    c.commit()
    c.close()
    once = _n(db_path, "purchase_orders")
    j = admin_client.get("/api/settings/anahtar-cakisma").json()
    assert j["toplam"] == 1 and j["ozet"]["toplam"] == 1 and j["kesildi"] is False
    k = j["kayitlar"][0]
    assert (k["tur"], k["id"], k["numara"], k["sahip_id"], k["firma_kod"]) == ("Sipariş", 2, "12", 1, "A1")
    assert _n(db_path, "purchase_orders") == once                             # hiçbir kayıt silinmedi
    j1 = admin_client.get("/api/settings/anahtar-cakisma", params={"sinir": 1}).json()
    assert len(j1["kayitlar"]) == 1


@pytest.mark.parametrize("sinir", [0, 1001])
def test_anahtar_cakisma_sinir_dogrulanir(admin_client, sinir):
    assert admin_client.get("/api/settings/anahtar-cakisma", params={"sinir": sinir}).status_code == 422


# ─── Hiçbir türe uymayan dosya (m13-tanima C) ───────────────────────────────────────────────────────────────

def test_ozet_tablo_hicbir_ture_uymaz_derlem_uyar():
    from app.services.tanima.atama import tani_hepsi
    from app.services.tanima.dosya import TUR_UYUM_ESIGI, tur_oner
    aylar = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım",
             "Aralık"]
    h = ["Uyd Grup"] + aylar
    rows = [[f"Uyd Satir {i}"] + [1000 + i * 10 + a for a in range(12)] for i in range(8)]
    t = tur_oner(tani_hepsi(h, rows))
    assert t["uymuyor"] is True and t["emin"] is False and t["puan"] < TUR_UYUM_ESIGI == t["uyum_esigi"]
    assert [a["tur"] for a in t["adaylar"]] == sorted(t["puanlar"], key=lambda k: -t["puanlar"][k])
    assert all(a["kanit"] and a["veri_turleri"] for a in t["adaylar"])


def test_derlemde_bilinen_dosya_uymuyor_sayilmaz():
    from app.services.importer import ExcelKaynak
    from app.services.tanima.atama import tani_hepsi
    from app.services.tanima.dosya import tur_oner
    from tests.test_t14d_akilli_ice_aktarma import _derlem
    sayi = 0
    for _altin, yol in _derlem():
        h, rows = ExcelKaynak(yol).oku()
        assert tur_oner(tani_hepsi(h, list(rows)))["uymuyor"] is False, yol
        sayi += 1
    assert sayi >= 5
