"""Tur 14F — Veri yönetimi: yüklemeyi geri al · sil (firma/tür/tarih) · tüm veriyi sıfırla · fabrika ayarları.
KADEME AĞIR (silme geri alınamaz yüzey). Kurallar iç kayıt "Veri yönetimi kuralları" +
Mesaj 13 PUAN kararları 2/3/6. Uydurma veri; gerçek firma/ürün adı yok."""
import io
import json
import os
import sqlite3

import openpyxl
import pytest

from app import database
from app.services import backup as backup_svc
from app.services import veri_yonetimi as vy

XLSX = "application/octet-stream"
PAROLA = "Test-Sifre-2026"

SH = ["Sipariş No", "Firma Kodu", "Firma Adı", "Tedarikçi Adı", "Malzeme Adı", "Tutar", "Onay Tarihi"]
SM = {"order_no": 0, "company_code": 1, "company_name": 2, "supplier_name": 3, "product_name": 4,
      "amount_excl_tax": 5, "approval_date": 6}
QH = ["Dahili Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Fiyat", "Teklif Tarihi"]
QM = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "price": 4, "quote_date": 5}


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


def _yukle(c, headers, rows, mapping, data_type, *, mode="merge"):
    r = c.post("/api/import/apply", files={"file": ("uyd.xlsx", _xlsx(headers, rows), XLSX)},
               data={"mapping_json": json.dumps(mapping), "data_type": data_type, "mode": mode, "replace_onay": str(mode == "replace").lower(), "dry_run": "false"})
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


def _n(db_path, t, where="1"):
    return _q(db_path, f"SELECT COUNT(*) FROM {t} WHERE {where}")[0][0]


def _sayimlar(db_path):
    return {t: _n(db_path, t) for t in ("purchase_orders", "order_items", "quotes", "suppliers", "products",
                                         "companies", "requisitions", "ledger_balances")}


def _yedek_sayisi():
    return len(backup_svc.list_backups())


def _seed(c):
    """İki uydurma firma; A: 2 sipariş 2024 + 1 sipariş 2025 + teklif; B: 1 sipariş 2024 (ortak tedarikçi)."""
    _yukle(c, SH, [["S-1", "A1", "Uyd Firma A", "Uyd Ted Yalniz", "Uyd Vida", 100, "10.03.2024"],
                   ["S-1", "A1", "Uyd Firma A", "Uyd Ted Yalniz", "Uyd Pul", 50, "10.03.2024"],
                   ["S-2", "A1", "Uyd Firma A", "Uyd Ted Ortak", "Uyd Vida", 70, "11.04.2024"],
                   ["S-3", "A1", "Uyd Firma A", "Uyd Ted Ortak", "Uyd Somun", 30, "05.01.2025"],
                   ["S-9", "B2", "Uyd Firma B", "Uyd Ted Ortak", "Uyd Vida", 20, "01.02.2024"]], SM, "orders")
    _yukle(c, QH, [["D-1", "A1", "Uyd Ted Ortak", "Uyd Vida", 9.5, "01.03.2024"]], QM, "quotes")


def _firma(db_path, kod):
    return _q(db_path, "SELECT id FROM companies WHERE code=?", (kod,))[0][0]


def _uygula(c, kapsam, **ek):
    s = c.post("/api/settings/veri/sayim", json=kapsam)
    assert s.status_code == 200, s.text
    sj = s.json()
    body = dict(kapsam, onay=ek.pop("onay", sj["onay_metni"]), beklenen_toplam=sj["toplam"],
                beklenen_geri_donen=sj["toplam_geri_donen"], **ek)
    return sj, c.post("/api/settings/veri/uygula", json=body)


# ─── Detektör: silme hedefleri şemadan türetilir, her tablo sınıflı ──────────────────────────────────────────

def test_detektor_her_tablo_bir_hedefte(db_path):
    database.init_db()
    conn = sqlite3.connect(db_path)
    try:
        sema = vy.Sema(conn)
        siniflanmamis = [t for t in sema.tablolar if sema.sinifi(t) is None]
        assert siniflanmamis == [], f"Silme/sıfırlama sınıfı olmayan tablo: {siniflanmamis} — veri_yonetimi.py'de sınıflayın"
        # veri türü seçimi türetilen kök tablolarla birebir (yeni kök tablo = yeni tür ya da test kırmızı)
        assert {t for t, _e in vy.TURLER.values()} == sema.kok
        assert {"order_items", "requisition_items"} <= sema.cocuk
        assert sema.ortak == {"companies", "suppliers", "products"}
        # firma sütunu taşıyan her tablo ya köktür ya bağımlıdır (firma silmede yetim kalmaz)
        for t in sema.tablolar:
            if "company_id" in sema.sutun[t]:
                assert sema.sinifi(t) in ("kok", "bagimli"), t
    finally:
        conn.close()


def test_detektor_yeni_tablo_kendiliginden_kapsanir(db_path):
    database.init_db()
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("CREATE TABLE uyd_kalem_eki (id INTEGER PRIMARY KEY, "
                     "item_id INTEGER REFERENCES order_items(id) ON DELETE CASCADE)")
        conn.execute("CREATE TABLE uyd_yeni_kok (id INTEGER PRIMARY KEY, company_id INTEGER REFERENCES companies(id), "
                     "import_run_id INTEGER)")
        conn.execute("CREATE TABLE uyd_sahipsiz (id INTEGER PRIMARY KEY, x TEXT)")
        sema = vy.Sema(conn)
        assert sema.sinifi("uyd_kalem_eki") == "cocuk"      # FK ile türetildi, elle listeye eklenmedi
        assert sema.sinifi("uyd_yeni_kok") == "kok"
        assert sema.sinifi("uyd_sahipsiz") is None          # detektör bunu kırmızı yapar
    finally:
        conn.close()


# ─── Yetki ───────────────────────────────────────────────────────────────────────────────────────────────────

def test_yalniz_yonetici(admin_client):
    admin_client.post("/api/auth/users", json={"username": "uydizl", "password": "Gecici-123", "role": "viewer"})
    admin_client.post("/api/auth/logout")
    admin_client.post("/api/auth/login", json={"username": "uydizl", "password": "Gecici-123"})
    admin_client.post("/api/auth/change-password", json={"old_password": "Gecici-123", "new_password": "Izleyici-2026"})
    for yol in ("/api/settings/veri/sayim", "/api/settings/veri/uygula"):
        assert admin_client.post(yol, json={"islem": "sifirla", "onay": "SIFIRLA"}).status_code == 403
    assert admin_client.get("/api/settings/veri/durum").status_code == 403
    assert admin_client.get("/api/settings/veri/sifirlama").status_code == 200   # boş Özet bilgisi herkese


def test_eski_yedeksiz_silme_ucu_kaldirildi(admin_client):
    assert admin_client.delete("/api/settings/data/all").status_code in (404, 405)


# ─── Sil ─────────────────────────────────────────────────────────────────────────────────────────────────────

def test_sayim_hicbir_sey_degistirmez_ve_uygulama_ile_ayni(admin_client, db_path):
    _seed(admin_client)
    a = _firma(db_path, "A1")
    once, yedek_once = _sayimlar(db_path), _yedek_sayisi()
    kapsam = {"islem": "sil", "firmalar": [a], "turler": ["siparis"], "baslangic": "2024-01-01", "bitis": "2024-12-31"}
    s1 = admin_client.post("/api/settings/veri/sayim", json=kapsam).json()
    s2 = admin_client.post("/api/settings/veri/sayim", json=kapsam).json()
    assert _sayimlar(db_path) == once and _yedek_sayisi() == yedek_once and s1["uygulandi"] is False
    assert s1["tablolar"] == s2["tablolar"]
    sj, r = _uygula(admin_client, kapsam)
    assert r.status_code == 200, r.text
    assert r.json()["tablolar"] == sj["tablolar"] and r.json()["toplam"] == sj["toplam"]
    t = {x["tablo"]: x["satir"] for x in r.json()["tablolar"]}
    assert t["purchase_orders"] == 2 and t["order_items"] == 3
    assert t["suppliers"] == 1                         # yalnız silinen siparişte kullanılan tedarikçi yetim → silindi
    assert "companies" not in t                        # A'nın 2025 siparişi ve teklifi var → firma kalır
    assert _q(db_path, "SELECT order_no FROM purchase_orders ORDER BY order_no") == [("S-3",), ("S-9",)]
    assert _n(db_path, "suppliers", "name='Uyd Ted Ortak'") == 1
    assert _n(db_path, "products", "name='Uyd Pul'") == 0 and _n(db_path, "products", "name='Uyd Vida'") == 1
    assert _q(db_path, "PRAGMA integrity_check") == [("ok",)] and _q(db_path, "PRAGMA foreign_key_check") == []


# Tur 29-B (DENETIM-27 O1): tarih aralığıyla silme ekranlarla AYNI dönem tarihini kullanır (sipariş tarihi, yoksa onay)
SH_DT = SH + ["Sipariş Tarihi"]
SM_DT = dict(SM, order_date=7)


def test_tarih_araligi_silme_sayimi_ekran_sayisina_esit_yil_x_firma(admin_client, db_path):
    c = admin_client
    _yukle(c, SH_DT, [
        ["D-1", "A1", "Uyd Firma A", "Uyd Ted 1", "Uyd Vida", 10, "01.01.1975", "05.02.2026"],   # onay yer tutucu
        ["D-2", "A1", "Uyd Firma A", "Uyd Ted 1", "Uyd Pul", 10, None, "06.03.2026"],             # onay boş
        ["D-3", "A1", "Uyd Firma A", "Uyd Ted 1", "Uyd Vida", 10, "10.01.2026", "28.12.2025"],   # dönem 2025
        ["D-4", "A1", "Uyd Firma A", "Uyd Ted 1", "Uyd Somun", 10, "11.04.2026", None],          # dönem = onay 2026
        ["D-5", "B2", "Uyd Firma B", "Uyd Ted 1", "Uyd Vida", 10, "01.01.1975", "07.07.2026"],
        ["D-6", "B2", "Uyd Firma B", "Uyd Ted 1", "Uyd Pul", 10, "02.02.2025", "03.03.2025"],
    ], SM_DT, "orders")
    firmalar = [_firma(db_path, "A1"), _firma(db_path, "B2")]
    toplam = {}
    for yil in (2025, 2026):
        for f in firmalar + [None]:
            ekran = c.get("/api/orders/", params={"year": yil, **({"company_id": f} if f else {})}).json()["total"]
            kapsam = {"islem": "sil", "turler": ["siparis"], "baslangic": f"{yil}-01-01", "bitis": f"{yil}-12-31",
                      **({"firmalar": [f]} if f else {})}
            s = c.post("/api/settings/veri/sayim", json=kapsam)
            assert s.status_code == 200, s.text
            silinen = {x["tablo"]: x["satir"] for x in s.json()["tablolar"]}.get("purchase_orders", 0)
            assert silinen == ekran, (yil, f, silinen, ekran)
            toplam[(yil, f)] = ekran
    assert toplam[(2026, None)] == 4 and toplam[(2025, None)] == 2      # yer tutucu onaylı siparişler 2026'da
    sj, r = _uygula(c, {"islem": "sil", "turler": ["siparis"], "baslangic": "2026-01-01", "bitis": "2026-12-31"})
    assert r.status_code == 200, r.text
    assert c.get("/api/orders/", params={"year": 2026}).json()["total"] == 0
    assert c.get("/api/orders/", params={"year": 2025}).json()["total"] == 2


def test_sil_firmanin_tum_verisi_firmayi_ve_yetkisini_de_kaldirir(admin_client, db_path):
    _seed(admin_client)
    b = _firma(db_path, "B2")
    admin_client.post("/api/auth/users", json={"username": "uydb", "password": "Gecici-123", "role": "viewer"})
    uid = _q(db_path, "SELECT id FROM users WHERE username='uydb'")[0][0]
    _firma_ver(admin_client, uid, [b], tum=False)
    sj, r = _uygula(admin_client, {"islem": "sil", "firmalar": [b], "turler": list(vy.TURLER)})
    assert sj["onay_metni"] == "Uyd Firma B"            # tek firma → firma adıyla onay
    assert r.status_code == 200, r.text
    t = {x["tablo"]: x["satir"] for x in r.json()["tablolar"]}
    assert t["companies"] == 1 and t["access_profile_companies"] == 1      # Tur 32-A: firma yetkisi profilde
    assert _n(db_path, "companies", f"id={b}") == 0 and _n(db_path, "suppliers", "name='Uyd Ted Ortak'") == 1


def test_onay_metni_sunucuda_dogrulanir(admin_client, db_path):
    _seed(admin_client)
    a = _firma(db_path, "A1")
    once, yedek_once = _sayimlar(db_path), _yedek_sayisi()
    _sj, r = _uygula(admin_client, {"islem": "sil", "firmalar": [a], "turler": ["teklif"]}, onay="Baska Firma")
    assert r.status_code == 400 and "Onay" in r.json()["detail"]
    assert _sayimlar(db_path) == once and _yedek_sayisi() == yedek_once   # onaysız yedek bile alınmaz


def test_sayim_bayatsa_uygula_durur(admin_client, db_path):
    _seed(admin_client)
    r = admin_client.post("/api/settings/veri/uygula",
                          json={"islem": "sil", "turler": ["teklif"], "onay": "SIL", "beklenen_toplam": 999})
    assert r.status_code == 409 and "Sayım değişti" in r.json()["detail"]
    assert _n(db_path, "quotes") == 1


def test_bos_kapsam_yedek_almaz_islem_yapmaz(admin_client, db_path):
    _seed(admin_client)
    yedek_once = _yedek_sayisi()
    _sj, r = _uygula(admin_client, {"islem": "sil", "turler": ["cari"]})
    assert r.status_code == 409 and "etkilenecek kayıt yok" in r.json()["detail"] and _yedek_sayisi() == yedek_once


def test_cari_tarih_araligiyla_silinmez(admin_client):
    r = admin_client.post("/api/settings/veri/sayim", json={"islem": "sil", "turler": ["cari"], "baslangic": "2024-01-01"})
    assert r.status_code == 400


def test_yedek_alinamazsa_islem_calismaz(admin_client, db_path, monkeypatch):
    _seed(admin_client)
    once = _sayimlar(db_path)

    def bozuk(*a, **k):
        raise backup_svc.BackupError("Diskte yedek için yeterli boş alan yok")
    monkeypatch.setattr(backup_svc, "create_backup", bozuk)
    _sj, r = _uygula(admin_client, {"islem": "sifirla"})
    assert r.status_code == 507 and "boş alan" in r.json()["detail"] and "Hiçbir kayıt değişmedi" in r.json()["detail"]
    assert _sayimlar(db_path) == once
    ok, detay = _q(db_path, "SELECT ok, detail FROM audit_log WHERE action='veri_sifirla' ORDER BY id DESC LIMIT 1")[0]
    assert ok == 0 and "Yedek alınamadı" in json.loads(detay)["hata"]


@pytest.mark.parametrize("adim", ["silme_oncesi", "silme_sonrasi", "commit_oncesi"])
def test_islem_ortasinda_hata_hicbir_degisiklik_birakmaz(admin_client, db_path, monkeypatch, adim):
    _seed(admin_client)
    once = _sayimlar(db_path)

    def patla(a, uygula):
        if a == adim and uygula:          # yalnız GERÇEK işlemin ortasında (deneme sayımı geçer)
            raise RuntimeError("enjekte hata")
    _sj = admin_client.post("/api/settings/veri/sayim", json={"islem": "sifirla"}).json()
    monkeypatch.setattr(vy, "ara_adim", patla)
    r = admin_client.post("/api/settings/veri/uygula", json={"islem": "sifirla", "onay": "SIFIRLA",
                                                              "beklenen_toplam": _sj["toplam"]})
    assert r.status_code == 500 and "hiçbir kayıt değişmedi" in r.json()["detail"]
    assert _sayimlar(db_path) == once
    assert _q(db_path, "PRAGMA integrity_check") == [("ok",)]


def test_denetim_kaydi_kim_ne_kapsam_satir_yedek(admin_client, db_path):
    _seed(admin_client)
    _sj, r = _uygula(admin_client, {"islem": "sil", "turler": ["teklif"]})
    assert r.status_code == 200
    kim, ok, target, detay = _q(db_path, "SELECT username, ok, target, detail FROM audit_log "
                                         "WHERE action='veri_sil' ORDER BY id DESC LIMIT 1")[0]
    d = json.loads(detay)
    assert kim == "admin" and ok == 1 and target == "sil"
    assert d["kapsam"]["turler"] == ["teklif"] and d["tablolar"]["quotes"] == 1
    assert d["yedek"] == r.json()["yedek"]["name"] and "oncesi-sil" in d["yedek"]
    assert os.path.isfile(backup_svc.resolve_backup(d["yedek"]))


# ─── Kayıtlı listeler (Tur 14B şeması _migrate ile kurulur; birleşik dalda gerçek tablo kullanılır) ────────────────────────────────────────────

def test_silinen_kayit_kayitli_listeden_duser_ve_sayilir(admin_client, db_path, monkeypatch):
    _seed(admin_client)
    c = sqlite3.connect(db_path)
    c.execute("CREATE TABLE IF NOT EXISTS kayitli_listeler (id INTEGER PRIMARY KEY, ad TEXT NOT NULL, tur TEXT NOT NULL, "
              "sahip_kullanici INTEGER NOT NULL, olusturma TEXT NOT NULL DEFAULT (datetime('now')))")
    c.execute("CREATE TABLE IF NOT EXISTS kayitli_liste_kalemleri (liste_id INTEGER NOT NULL REFERENCES kayitli_listeler(id) "
              "ON DELETE CASCADE, kayit_id INTEGER NOT NULL, PRIMARY KEY (liste_id, kayit_id))")
    c.execute("INSERT INTO kayitli_listeler (id, ad, tur, sahip_kullanici) VALUES (1, 'Uyd liste', 'siparis', 1)")
    for no in ("S-1", "S-9"):
        c.execute("INSERT INTO kayitli_liste_kalemleri SELECT 1, id FROM purchase_orders WHERE order_no=?", (no,))
    c.commit()
    c.close()
    monkeypatch.setattr(vy, "_liste_turleri", lambda: {"siparis": "purchase_orders"})
    sj, r = _uygula(admin_client, {"islem": "sil", "firmalar": [_firma(db_path, "B2")], "turler": ["siparis"]})
    assert sj["listeler"] == {"kalem": 1, "liste": 1, "adlar": ["Uyd liste"]}
    assert r.status_code == 200 and r.json()["listeler"]["kalem"] == 1
    assert _n(db_path, "kayitli_listeler") == 1 and _n(db_path, "kayitli_liste_kalemleri") == 1   # liste kalır


# ─── Tüm veriyi sıfırla / fabrika ayarları ──────────────────────────────────────────────────────────────────

def _sablon_ve_ayar(c):
    assert c.post("/api/settings/templates", json={"name": "Uyd eşleme", "data_type": "orders",
                                                   "mapping": SM}).status_code == 200
    assert c.put("/api/settings/org_name", json={"value": "Uyd Kurum"}).status_code == 200


def test_sifirla_is_verisi_gider_kullanici_ayar_esleme_kalir(admin_client, db_path):
    _seed(admin_client)
    _sablon_ve_ayar(admin_client)
    admin_client.post("/api/auth/users", json={"username": "uydk", "password": "Gecici-123", "role": "viewer"})
    kosu = _n(db_path, "import_runs")
    sj, r = _uygula(admin_client, {"islem": "sifirla"})
    assert sj["onay_metni"] == "SIFIRLA" and r.status_code == 200, r.text
    # Tur 28-A (karar 2026-10-02): firmalar kullanıcı alanıdır, sıfırlamada kalır; geri kalan iş verisi sıfır
    assert {t: v for t, v in _sayimlar(db_path).items() if v} == {"companies": 2}
    assert _n(db_path, "users") == 2 and _n(db_path, "import_templates") == 1
    assert _q(db_path, "SELECT value FROM settings WHERE key='org_name'") == [("Uyd Kurum",)]
    assert _n(db_path, "import_runs") == kosu                           # yükleme geçmişi kalır
    s = admin_client.get("/api/settings/veri/sifirlama").json()["sifirlama"]
    assert s["islem"] == "sifirla" and s["kim"] == "admin" and s["yedek"] == r.json()["yedek"]["name"]
    assert admin_client.get("/api/auth/me").status_code == 200           # kimse çıkış yapmaz


def test_fabrika_yalniz_ilk_yonetici_ve_yedekler_kalir(admin_client, db_path):
    _seed(admin_client)
    _sablon_ve_ayar(admin_client)
    admin_client.post("/api/auth/users", json={"username": "uydk2", "password": "Gecici-123", "role": "admin"})
    yedek_once = _yedek_sayisi()
    _sj, r = _uygula(admin_client, {"islem": "fabrika"}, parola="yanlis")
    assert r.status_code == 403 and _n(db_path, "users") == 2
    sj, r = _uygula(admin_client, {"islem": "fabrika"}, parola=PAROLA)
    assert r.status_code == 200, r.text
    assert _q(db_path, "SELECT username FROM users") == [("admin",)]
    assert all(v == 0 for v in _sayimlar(db_path).values())
    assert _n(db_path, "import_templates") == 0 and _n(db_path, "import_runs") == 0
    assert _q(db_path, "SELECT value FROM settings WHERE key='org_name'") == []
    assert _yedek_sayisi() == yedek_once + 1                              # yedekler SİLİNMEZ (PUAN karar 2)
    assert _n(db_path, "audit_log", "action='veri_fabrika' AND ok=1") == 1   # denetim izi kalır
    assert admin_client.get("/api/auth/me").json()["username"] == "admin"


def test_fabrika_ilk_yonetici_disinda_yapilamaz(admin_client, db_path):
    admin_client.post("/api/auth/users", json={"username": "uydk3", "password": "Gecici-123", "role": "admin"})
    admin_client.post("/api/auth/logout")
    admin_client.post("/api/auth/login", json={"username": "uydk3", "password": "Gecici-123"})
    admin_client.post("/api/auth/change-password", json={"old_password": "Gecici-123", "new_password": "Ikinci-2026"})
    r = admin_client.post("/api/settings/veri/sayim", json={"islem": "fabrika"})
    assert r.status_code == 403 and "ilk yönetici" in r.json()["detail"]


# ─── Yüklemeyi geri al ───────────────────────────────────────────────────────────────────────────────────────

def test_geri_al_ekleneni_siler_guncelleneni_onceki_degerine_dondurur(admin_client, db_path):
    r1 = _yukle(admin_client, SH, [["G-1", "A1", "Uyd Firma A", "Uyd Ted Bir", "Uyd Vida", 100, "10.03.2024"],
                                   ["G-2", "A1", "Uyd Firma A", "Uyd Ted Bir", "Uyd Pul", 50, "10.03.2024"]],
                SM, "orders")["import_run_id"]
    r2 = _yukle(admin_client, SH, [["G-2", "A1", "Uyd Firma A", "Uyd Ted Iki", "Uyd Pul", 75, "12.03.2024"],
                                   ["G-2", "A1", "Uyd Firma A", "Uyd Ted Iki", "Uyd Somun", 5, "12.03.2024"],
                                   ["G-3", "A1", "Uyd Firma A", "Uyd Ted Iki", "Uyd Vida", 10, "12.03.2024"]],
                SM, "orders")["import_run_id"]
    once_g2 = _q(db_path, "SELECT supplier_id, approval_date FROM purchase_orders WHERE order_no='G-2'")
    sj, r = _uygula(admin_client, {"islem": "geri_al", "run_id": r2})
    assert sj["onay_metni"] == f"#{r2}" and r.status_code == 200, r.text
    j = r.json()
    assert {x["tablo"]: x["satir"] for x in j["geri_donen"]} == {"purchase_orders": 1, "order_items": 1}
    t = {x["tablo"]: x["satir"] for x in j["tablolar"]}
    assert t["purchase_orders"] == 1 and t["order_items"] == 3 and t["suppliers"] == 1 and t["products"] == 1
    assert _q(db_path, "SELECT order_no, import_run_id FROM purchase_orders ORDER BY order_no") == [("G-1", r1), ("G-2", r1)]
    assert _q(db_path, "SELECT p.name, oi.amount_excl_tax FROM order_items oi JOIN purchase_orders po ON po.id=oi.order_id "
                       "JOIN products p ON p.id=oi.product_id WHERE po.order_no='G-2'") == [("Uyd Pul", 50.0)]
    assert _q(db_path, "SELECT s.name FROM purchase_orders po JOIN suppliers s ON s.id=po.supplier_id "
                       "WHERE po.order_no='G-2'") == [("Uyd Ted Bir",)]
    assert once_g2 != _q(db_path, "SELECT supplier_id, approval_date FROM purchase_orders WHERE order_no='G-2'")
    assert _n(db_path, "suppliers", "name='Uyd Ted Iki'") == 0 and _n(db_path, "products", "name='Uyd Somun'") == 0
    assert _q(db_path, "PRAGMA foreign_key_check") == [] and _q(db_path, "PRAGMA integrity_check") == [("ok",)]


def test_geri_al_sonradan_degisen_satir_sorulur(admin_client, db_path):
    r1 = _yukle(admin_client, SH, [["K-1", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Vida", 100, "10.03.2024"],
                                   ["K-2", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Pul", 50, "10.03.2024"]],
                SM, "orders")["import_run_id"]
    r2 = _yukle(admin_client, SH, [["K-2", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Pul", 60, "11.03.2024"]],
                SM, "orders")["import_run_id"]
    # Tur 53 R5 (KAPI kararı, BİLEREK değişti): #r1 son yükleme değil → uçtan geri alınamaz (sayım da uygula da 409)
    r = admin_client.post("/api/settings/veri/sayim", json={"islem": "geri_al", "run_id": r1})
    assert r.status_code == 409 and "Yalnız son yükleme geri alınır" in r.json()["detail"] and f"#{r2}" in r.json()["detail"]
    r = admin_client.post("/api/settings/veri/uygula", json={"islem": "geri_al", "run_id": r1, "onay": f"#{r1}",
                                                            "beklenen_toplam": 1, "beklenen_geri_donen": 0})
    assert r.status_code == 409 and "Yalnız son yükleme geri alınır" in r.json()["detail"]
    assert _q(db_path, "SELECT count(*) FROM purchase_orders") == [(2,)]                 # hiçbir şey değişmedi
    # motorun "sonradan değişen satır" ölçümü değişmedi (motor doğrudan; uç kapısı motoru değiştirmez)
    koru = vy.calistir({"islem": "geri_al", "run_id": r1}, uygula=False)
    assert koru["sonradan_degisen"] == [{"kaynak": f"#{r2}", "satir": 1}]
    assert {x["tablo"]: x["satir"] for x in koru["tablolar"]}["purchase_orders"] == 1
    hepsi = vy.calistir({"islem": "geri_al", "run_id": r1, "sonrakiler": "geri_al"}, uygula=False)
    assert {x["tablo"]: x["satir"] for x in hepsi["tablolar"]}["purchase_orders"] == 2
    vy.calistir({"islem": "geri_al", "run_id": r1}, uygula=True)
    assert _q(db_path, "SELECT order_no, import_run_id FROM purchase_orders") == [("K-2", r2)]


def test_geri_al_yedek_yoksa_durust_reddeder(admin_client, db_path):
    j = _yukle(admin_client, SH, [["Y-1", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Vida", 1, "10.03.2024"]], SM, "orders")
    ad = _q(db_path, "SELECT yedek_ad FROM import_runs WHERE id=?", (j["import_run_id"],))[0][0]
    os.remove(backup_svc.resolve_backup(ad))
    r = admin_client.post("/api/settings/veri/sayim", json={"islem": "geri_al", "run_id": j["import_run_id"]})
    assert r.status_code == 409
    assert "Geri alınamaz: 1 satır (önceki değer saklanmıyor" in r.json()["detail"]


def test_geri_al_teklif_grubu_eski_satira_doner(admin_client, db_path):
    _yukle(admin_client, QH, [["TG-1", "A1", "Uyd Ted", "Uyd Vida", 10, "01.03.2024"]], QM, "quotes")
    r2 = _yukle(admin_client, QH, [["TG-1", "A1", "Uyd Ted", "Uyd Vida", 20, "02.03.2024"]], QM, "quotes")["import_run_id"]
    assert _q(db_path, "SELECT price FROM quotes") == [(20.0,)]
    _sj, r = _uygula(admin_client, {"islem": "geri_al", "run_id": r2})
    assert r.status_code == 200, r.text
    assert _q(db_path, "SELECT price FROM quotes") == [(10.0,)]


def test_geri_al_kuru_calistirma_ve_degistir_kipi_reddedilir(admin_client, db_path):
    r = admin_client.post("/api/import/apply", files={"file": ("u.xlsx", _xlsx(SH, [["D-1", "A1", "Uyd Firma A",
                          "Uyd Ted", "Uyd Vida", 1, "10.03.2024"]]), XLSX)},
                          data={"mapping_json": json.dumps(SM), "data_type": "orders", "mode": "merge", "dry_run": "true"})
    kuru = r.json()["import_run_id"]
    assert admin_client.post("/api/settings/veri/sayim", json={"islem": "geri_al", "run_id": kuru}).status_code == 400
    deg = _yukle(admin_client, SH, [["D-2", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Vida", 1, "10.03.2024"]], SM,
                 "orders", mode="replace")["import_run_id"]
    r = admin_client.post("/api/settings/veri/sayim", json={"islem": "geri_al", "run_id": deg})
    assert r.status_code == 409 and "yedeğe dönün" in r.json()["detail"]
