"""Otomatik yedek + geri dönüş (KADEME: AĞIR — veri yüzeyi).

Her gerçek içe aktarmadan önce tutarlı yedek; yedek alınamazsa içe aktarma yok; geri dönüş
gerçekten eski duruma döner ve öncesinde mevcut durumun yedeğini alır; saklama tavanı; yol kaçışı.
"""
import json
import os
import sqlite3
import time

import pytest

from app.services import backup as backup_svc
from tests.test_ice_aktarma import ORDERS_HEADERS, ORDERS_MAPPING, _xlsx_bytes


def _rows(n, start=1):
    return [[f"P{i}", "01", "Tedarikçi A", "Ürün A", "05.01.2026", "10.01.2026", 100, 5]
            for i in range(start, start + n)]


def _post_apply(client, content, dry_run=False, data_type="orders"):
    files = {"file": ("veri.xlsx", content,
                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    data = {"data_type": data_type, "mapping_json": json.dumps(ORDERS_MAPPING), "mode": "merge",
            "match_key": "order_no", "dry_run": "true" if dry_run else "false"}
    return client.post("/api/import/apply", files=files, data=data)


def _count(path, table="purchase_orders"):
    c = sqlite3.connect(path)
    try:
        return c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    finally:
        c.close()


def _backup_dir(db_path):
    return os.path.join(os.path.dirname(db_path), "yedekler")


# ── İçe aktarma öncesi yedek ─────────────────────────────────────────────────

def test_ice_aktarma_once_yedek_alir(admin_client, db_path):
    r = _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(3)))
    assert r.status_code == 200, r.text
    assert _count(db_path) == 3

    r = _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(2, start=10)))
    assert r.status_code == 200, r.text
    b = r.json()["backup"]
    assert b["name"].startswith("procurement-") and b["name"].endswith("-ice-aktarma-orders.db")
    path = os.path.join(_backup_dir(db_path), b["name"])
    assert os.path.getsize(path) == b["size"] > 0
    # Yedek, içe aktarmadan ÖNCEKİ durumu taşır (3 satır), canlı DB 5 satır
    assert _count(path) == 3
    assert _count(db_path) == 5
    # Yedek tek dosya (WAL yan dosyası bırakılmaz)
    assert not os.path.exists(path + "-wal")


def test_kuru_calistirma_yedek_almaz(admin_client, db_path):
    r = _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(2)), dry_run=True)
    assert r.status_code == 200, r.text
    assert r.json()["backup"] is None
    assert backup_svc.list_backups() == []


def test_yedek_alinamazsa_ice_aktarma_yapilmaz(admin_client, db_path):
    # Yedek dizini yerinde bir DOSYA var → dizin oluşturulamaz / yazılamaz
    with open(_backup_dir(db_path), "w") as f:
        f.write("engel")
    r = _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(3)))
    assert r.status_code == 500
    assert "YAPILMADI" in r.json()["detail"]
    assert _count(db_path) == 0


def test_yedek_hatasi_yarim_dosya_birakmaz(admin_client, db_path, monkeypatch):
    real = backup_svc._connect

    class Conn:
        def __init__(self, c): self._c = c
        def __getattr__(self, k): return getattr(self._c, k)
        def backup(self, *a, **k): raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(backup_svc, "_connect", lambda *a, **k: Conn(real(*a, **k)))
    r = _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(3)))
    assert r.status_code == 500
    assert "disk I/O error" in r.json()["detail"]
    assert _count(db_path) == 0
    assert os.listdir(_backup_dir(db_path)) == []


# ── Geri dönüş ───────────────────────────────────────────────────────────────

def test_geri_donus_eski_duruma_doner_ve_oncesinde_yedek_alir(admin_client, db_path):
    _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(3)))
    r = admin_client.post("/api/settings/backups")          # elle yedek: 3 satır
    assert r.status_code == 200, r.text
    elle = r.json()["name"]
    assert elle.endswith("-elle.db")
    _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(4, start=10)))
    assert _count(db_path) == 7

    r = admin_client.post(f"/api/settings/backups/{elle}/restore")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["restored"] == elle
    assert "korunur" in body["note"]
    assert _count(db_path) == 3
    pre = body["pre_restore_backup"]["name"]
    assert pre.endswith("-geri-donus-oncesi.db")
    assert _count(os.path.join(_backup_dir(db_path), pre)) == 7   # geri dönüş öncesi durum korundu

    names = [b["name"] for b in admin_client.get("/api/settings/backups").json()]
    assert elle in names and pre in names


def test_geri_donus_kullanici_ve_oturumlari_korur(admin_client, db_path):
    """Yedek → kullanıcı ekle + şifre değiştir → geri dön: kimlik tabloları CANLI hâlinde kalır,
    veri tabloları yedekteki hâline döner."""
    _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(3)))
    elle = admin_client.post("/api/settings/backups").json()["name"]

    assert admin_client.post("/api/auth/users", json={"username": "yeni", "password": "Yeni-Kul-2026",
                                                      "role": "viewer"}).status_code == 200
    r = admin_client.post("/api/auth/change-password",
                          json={"old_password": "Test-Sifre-2026", "new_password": "Yeni-Sifre-2026"})
    assert r.status_code == 200          # oturum yenilendi → bu oturum yedekte YOK
    _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(4, start=10)))
    assert _count(db_path) == 7

    r = admin_client.post(f"/api/settings/backups/{elle}/restore")
    assert r.status_code == 200, r.text
    assert r.json()["tables"]["purchase_orders"] == 3
    assert "users" not in r.json()["tables"] and "sessions" not in r.json()["tables"]

    assert _count(db_path) == 3                                        # veri eski hâlinde
    assert admin_client.get("/api/settings/backups").status_code == 200  # oturum düşmedi
    users = [u["username"] for u in admin_client.get("/api/auth/users").json()]
    assert "yeni" in users                                             # yeni kullanıcı duruyor

    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as other:
        ok = other.post("/api/auth/login", json={"username": "admin", "password": "Yeni-Sifre-2026"})
        assert ok.status_code == 200                                   # yeni şifre çalışır
        eski = other.post("/api/auth/login", json={"username": "admin", "password": "Test-Sifre-2026"})
        assert eski.status_code == 401                                 # eski şifre dirilmedi


def test_geri_donus_eski_semali_yedek(admin_client, db_path):
    """Eski şemalı yedek (users'ta must_change_password yok, veri tablosunda sütun eksik):
    canlı şema korunur, ortak sütunlar gelir, kimlik tablosu etkilenmez."""
    _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(2)))
    admin_client.post("/api/settings/backups")
    name = backup_svc.list_backups()[0]["name"]
    path = os.path.join(_backup_dir(db_path), name)
    c = sqlite3.connect(path)
    c.execute("ALTER TABLE users DROP COLUMN must_change_password")
    c.execute("ALTER TABLE purchase_orders DROP COLUMN requestor")
    c.execute("DROP TABLE watchlist")
    c.commit()
    c.close()
    _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(3, start=10)))
    r = admin_client.post(f"/api/settings/backups/{name}/restore")
    assert r.status_code == 200, r.text
    assert _count(db_path) == 2
    c = sqlite3.connect(db_path)
    ucols = {row[1] for row in c.execute("PRAGMA table_info(users)")}
    pcols = {row[1] for row in c.execute("PRAGMA table_info(purchase_orders)")}
    c.close()
    assert "must_change_password" in ucols and "requestor" in pcols
    assert admin_client.get("/api/settings/").status_code == 200


def test_geri_donus_hatasi_canli_veriyi_degistirmez(admin_client, db_path, monkeypatch):
    """Yarıda kalan geri dönüş tek işlem olduğu için geri sarılır."""
    _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(2)))
    name = admin_client.post("/api/settings/backups").json()["name"]
    _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(3, start=10)))
    path = os.path.join(_backup_dir(db_path), name)
    c = sqlite3.connect(path)   # yedekte NOT NULL ihlali: purchase_orders dolar, sonra bir tablo patlar
    c.execute("CREATE TABLE zzz_patlak(x)")
    c.commit()
    c.close()
    c = sqlite3.connect(db_path)
    c.execute("CREATE TABLE zzz_patlak(x NOT NULL, y NOT NULL)")
    c.commit()
    c.close()
    c = sqlite3.connect(path)
    c.execute("INSERT INTO zzz_patlak VALUES (1)")
    c.commit()
    c.close()
    r = admin_client.post(f"/api/settings/backups/{name}/restore")
    assert r.status_code == 500
    assert "DEĞİŞMEDİ" in r.json()["detail"]
    assert _count(db_path) == 5


def test_bozuk_yedege_donulmez(admin_client, db_path):
    _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(2)))
    os.makedirs(_backup_dir(db_path), exist_ok=True)
    name = "procurement-20200101-000000-elle.db"
    with open(os.path.join(_backup_dir(db_path), name), "wb") as f:
        f.write(b"bu bir sqlite dosyasi degil" * 100)
    r = admin_client.post(f"/api/settings/backups/{name}/restore")
    assert r.status_code == 500
    assert _count(db_path) == 2


def test_geri_donus_sirasinda_ice_aktarma_reddedilir(admin_client, db_path):
    with backup_svc._restore_guard():
        r = _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(2)))
    assert r.status_code == 409
    assert _count(db_path) == 0


def test_ice_aktarma_sirasinda_geri_donus_reddedilir(admin_client, db_path):
    admin_client.post("/api/settings/backups")
    name = backup_svc.list_backups()[0]["name"]
    with backup_svc.import_guard():
        r = admin_client.post(f"/api/settings/backups/{name}/restore")
    assert r.status_code == 409


@pytest.mark.parametrize("ad", [
    "..%5C..%5Cprocurement.db",
    "..%2F..%2Fprocurement.db",
    "%2E%2E",
    "%2Fetc%2Fpasswd",
    "C%3A%5CWindows%5Cwin.ini",
    "procurement.db",
    "..procurement-20260101-000000-elle.db",
    "procurement-20260101-000000-elle.db%2F..%2F..%2Fprocurement.db",
])
def test_yol_kacisi_400(admin_client, ad):
    r = admin_client.post(f"/api/settings/backups/{ad}/restore")
    assert r.status_code == 400, (ad, r.status_code, r.text)


def test_olmayan_yedek_404(admin_client):
    r = admin_client.post("/api/settings/backups/procurement-20200101-000000-elle.db/restore")
    assert r.status_code == 404


# ── Saklama ──────────────────────────────────────────────────────────────────

def test_saklama_sayi_tavani(admin_client, db_path, monkeypatch):
    # Tur 17F: saklama kuralı yalnız OTOMATİK yedeklere uygulanır (elle yedek hiç silinmez) — otomatik sebep
    d = _backup_dir(db_path)
    for i in range(5):   # eski tarihli 5 yedek
        backup_svc.create_backup("ice-aktarma-orders")
    monkeypatch.setattr(backup_svc, "KEEP_COUNT", 3)
    for i, f in enumerate(sorted(os.listdir(d))):
        os.rename(os.path.join(d, f), os.path.join(d, f"procurement-2020010{i + 1}-000000-ice-aktarma-orders.db"))
    info = backup_svc.create_backup("ice-aktarma-orders")
    assert info["retention_deleted"] == 3
    names = [b["name"] for b in backup_svc.list_backups()]
    assert len(names) == 3
    assert names[0] == info["name"]                       # en yeni kalır
    assert names[1:] == ["procurement-20200105-000000-ice-aktarma-orders.db", "procurement-20200104-000000-ice-aktarma-orders.db"]


def test_saklama_disk_tavani_ve_korunan(admin_client, db_path, monkeypatch):
    first = backup_svc.create_backup("ice-aktarma-orders")
    monkeypatch.setattr(backup_svc, "MAX_TOTAL_BYTES", first["size"] + 10)   # tek yedek sığar
    d = _backup_dir(db_path)
    old = "procurement-20200101-000000-ice-aktarma-orders.db"
    os.rename(os.path.join(d, first["name"]), os.path.join(d, old))
    # korunan (geri dönülecek) dosya tavanı aşsa da silinmez
    info = backup_svc.create_backup("ice-aktarma-orders", protect={old})
    assert info["retention_deleted"] == 0
    info = backup_svc.create_backup("ice-aktarma-orders")
    assert info["retention_deleted"] == 2                  # eski + korunmayan bir önceki
    assert [b["name"] for b in backup_svc.list_backups()] == [info["name"]]


def test_yedek_listesi_alanlari(admin_client):
    admin_client.post("/api/settings/backups")
    lst = admin_client.get("/api/settings/backups").json()
    assert len(lst) == 1
    assert set(lst[0]) == {"name", "created_at", "reason", "size", "bagli_yuklemeler"}
    assert lst[0]["reason"] == "elle" and lst[0]["size"] > 0


# ── KAPI düzeltmeleri (taze-göz bulguları, 2026-09-25) ───────────────────────

def test_yedekte_olmayan_tablo_bosaltilir_ve_raporlanir(admin_client, db_path):
    # Tur 15H (DENETIM-15H #3, KAPI hükmü): yedekte olmayan tablo BOŞALTILIR (eskiden dokunulmuyordu — takma ad gibi
    # veriye bağlı hafıza eski veride başka kayda bağlanıyordu); satırlar `geri-donus-oncesi` yedeğinde durur
    r = admin_client.post("/api/settings/backups")
    assert r.status_code == 200, r.text
    name = r.json()["name"] if "name" in r.json() else r.json()["backup"]["name"]
    c = sqlite3.connect(db_path)
    c.execute("CREATE TABLE yeni_tablo (id INTEGER PRIMARY KEY, v TEXT)")
    c.executemany("INSERT INTO yeni_tablo(v) VALUES (?)", [("a",), ("b",), ("c",)])
    c.commit(); c.close()
    r = admin_client.post(f"/api/settings/backups/{name}/restore")
    assert r.status_code == 200, r.text
    assert _count(db_path, "yeni_tablo") == 0
    assert "yeni_tablo" in r.json()["tables"]["_bosaltildi"]
    pre = sqlite3.connect(backup_svc.resolve_backup(r.json()["pre_restore_backup"]["name"]))
    assert pre.execute("SELECT COUNT(*) FROM yeni_tablo").fetchone()[0] == 3
    pre.close()


def test_paralel_elle_yedekler_cakismaz(db_path):
    from concurrent.futures import ThreadPoolExecutor
    from app.database import init_db
    init_db()
    with ThreadPoolExecutor(4) as ex:
        sonuc = list(ex.map(lambda _: backup_svc.create_backup("elle"), range(4)))
    adlar = {s["name"] if isinstance(s, dict) else s for s in sonuc}
    assert len(adlar) == 4


def test_kopuk_bagli_yedek_geri_sarilir(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES (1,'01','Test A.Ş.')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id) VALUES (1,'P1',1)")
    c.commit(); c.close()
    name = admin_client.post("/api/settings/backups").json()
    name = name.get("name") or name["backup"]["name"]
    # Yedeği boz: siparişin firması yok (yetim kayıt)
    bk = os.path.join(_backup_dir(db_path), name)
    b = sqlite3.connect(bk); b.execute("DELETE FROM companies"); b.commit(); b.close()
    r = admin_client.post(f"/api/settings/backups/{name}/restore")
    assert r.status_code >= 400
    assert "DEĞİŞMEDİ" in r.text
    assert _count(db_path, "companies") == 1


# ── Tur 18A: yedek silme (tekli + çoklu, yalnız yönetici, en yeni silinmez) ──────────────────────

def _yedekler(n):
    """n elle yedek; dönen adlar ESKİDEN yeniye (en yeni sonda)."""
    return [backup_svc.create_backup("elle")["name"] for _ in range(n)]


def _izleyici(admin_client):
    from fastapi.testclient import TestClient
    from app.main import app
    r = admin_client.post("/api/auth/users", json={"username": "izle_y", "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": "izle_y", "password": "Gecici-1234"}).status_code == 200
    r = c.post("/api/auth/change-password", json={"old_password": "Gecici-1234", "new_password": "Izleyici-Y-2026"})
    assert r.status_code == 200, r.text
    return c


def _sil_coklu(client, adlar):
    return client.request("DELETE", "/api/settings/backups", json={"adlar": adlar})


def test_yedek_sil_yonetici_tekli_siler(admin_client, db_path):
    eski, orta, yeni = _yedekler(3)
    boyut = os.path.getsize(os.path.join(_backup_dir(db_path), eski))
    r = admin_client.delete(f"/api/settings/backups/{eski}")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["silinen"] == [eski] and body["adet"] == 1 and body["bosalan_bayt"] == boyut
    assert not os.path.exists(os.path.join(_backup_dir(db_path), eski))
    assert [b["name"] for b in admin_client.get("/api/settings/backups").json()] == [yeni, orta]


def test_yedek_sil_izleyici_403(admin_client, db_path):
    eski, _yeni = _yedekler(2)
    izleyici = _izleyici(admin_client)
    assert izleyici.delete(f"/api/settings/backups/{eski}").status_code == 403
    assert _sil_coklu(izleyici, [eski]).status_code == 403
    assert os.path.exists(os.path.join(_backup_dir(db_path), eski))


@pytest.mark.parametrize("ad", [
    "..%5C..%5Cprocurement.db",
    "..%2F..%2Fprocurement.db",
    "%2E%2E",
    "%2Fetc%2Fpasswd",
    "C%3A%5CWindows%5Cwin.ini",
    "procurement.db",
    "..procurement-20260101-000000-elle.db",
    "procurement-20260101-000000-elle.db%2F..%2F..%2Fprocurement.db",
])
def test_yedek_sil_yol_kacisi_400(admin_client, db_path, ad):
    _yedekler(1)
    r = admin_client.delete(f"/api/settings/backups/{ad}")
    assert r.status_code == 400, (ad, r.status_code, r.text)
    assert os.path.exists(db_path)


def test_yedek_sil_coklu_yol_kacisi_hicbirini_silmez(admin_client, db_path):
    eski, _yeni = _yedekler(2)
    for kotu in ("../procurement.db", r"C:\Windows\win.ini", "/etc/passwd", "..", "procurement.db"):
        r = _sil_coklu(admin_client, [eski, kotu])
        assert r.status_code == 400, (kotu, r.text)
    assert os.path.exists(os.path.join(_backup_dir(db_path), eski))     # doğrulama önce, silme sonra (hep ya da hiç)


def test_yedek_sil_olmayan_404(admin_client):
    _yedekler(2)
    assert admin_client.delete("/api/settings/backups/procurement-20200101-000000-elle.db").status_code == 404


def test_en_yeni_yedek_silinemez(admin_client, db_path):
    eski, yeni = _yedekler(2)
    r = admin_client.delete(f"/api/settings/backups/{yeni}")
    assert r.status_code == 409, r.text
    assert "en yeni" in r.json()["detail"].lower()
    r = _sil_coklu(admin_client, [eski, yeni])                          # çoklu içinde en yeni → hiçbiri silinmez
    assert r.status_code == 409, r.text
    d = _backup_dir(db_path)
    assert os.path.exists(os.path.join(d, yeni)) and os.path.exists(os.path.join(d, eski))


def test_yedek_sil_coklu_sayi(admin_client, db_path):
    a, b, c, yeni = _yedekler(4)
    r = _sil_coklu(admin_client, [a, c, a])                             # tekrar eden ad bir kez sayılır
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["adet"] == 2 and sorted(body["silinen"]) == sorted([a, c])
    assert [x["name"] for x in admin_client.get("/api/settings/backups").json()] == [yeni, b]
    assert _sil_coklu(admin_client, []).status_code == 400              # boş seçim


def test_yedek_sil_geri_al_bagli_uyari(admin_client, db_path):
    assert _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(3))).status_code == 200
    r = _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(2, start=10)))
    assert r.status_code == 200, r.text
    b2 = r.json()["backup"]["name"]                                     # 2. yüklemenin geri al'ı buna bağlı
    # Aynı saniyedeki yedekler ada eklenen sayaçla (_2) sıralanır ve sayaç sebepler arası karşılaştırılır: 2. yükleme
    # yedeği "..._2-ice-aktarma" olursa aynı saniyedeki elle yedekten "yeni" sayılır (kapsam dışı bulgu, RAPOR-18A).
    # Test bu sıralamaya dayanmasın: elle yedek bir SONRAKİ saniyede alınır.
    bas = time.time()
    while int(time.time()) == int(bas):
        time.sleep(0.02)
    r = admin_client.post("/api/settings/backups")                      # en yeni: elle
    assert r.status_code == 200, r.text
    assert admin_client.get("/api/settings/backups").json()[0]["name"] == r.json()["name"], (
        b2, r.json()["name"], [(x["name"], os.stat(os.path.join(_backup_dir(db_path), x["name"])).st_mtime_ns)
                               for x in admin_client.get("/api/settings/backups").json()])
    c = sqlite3.connect(db_path)
    runs = c.execute("SELECT id, yedek_ad FROM import_runs WHERE dry_run=0 ORDER BY id").fetchall()
    c.close()
    r1, r2 = runs[0][0], next(i for i, ad in runs if ad == b2)
    # Liste onay penceresine bağımlılığı önceden verir
    lst = {x["name"]: x for x in admin_client.get("/api/settings/backups").json()}
    bag = {x["run_id"]: x["etki"] for x in lst[b2]["bagli_yuklemeler"]}
    assert bag[r2] == "geri_alinamaz"
    assert bag.get(r1) == "kismi"                                        # 1. yüklemenin sonraki-yükleme ölçümü
    r = admin_client.delete(f"/api/settings/backups/{b2}")
    assert r.status_code == 200, r.text
    body = r.json()
    etki = {x["run_id"]: x["etki"] for x in body["geri_alinamaz"]}
    assert etki[r2] == "geri_alinamaz" and etki.get(r1) == "kismi"
    assert body["uyari"] and f"#{r2}" in body["uyari"]


def test_yedek_sil_denetim_kaydi(admin_client, db_path):
    eski, orta, yeni = _yedekler(3)
    assert _sil_coklu(admin_client, [eski, orta]).status_code == 200
    assert admin_client.delete(f"/api/settings/backups/{yeni}").status_code == 409
    c = sqlite3.connect(db_path)
    rows = c.execute("SELECT username, target, detail, ok FROM audit_log WHERE action='yedek_sil' ORDER BY id").fetchall()
    c.close()
    assert len(rows) == 2
    kim, hedef, detay, ok = rows[0]
    detay = json.loads(detay)
    assert kim == "admin" and ok == 1 and sorted(detay["silinen"]) == sorted([eski, orta])
    assert detay["bosalan_bayt"] > 0
    assert rows[1][3] == 0 and "en yeni" in json.loads(rows[1][2])["hata"].lower()   # reddedilen deneme de kayıtlı
