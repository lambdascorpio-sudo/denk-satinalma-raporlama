"""Tur 17F — düşük öncelikli düzeltmeler (DENETIM-DEMO-B 6b · 6c · yedek birikimi · saat).
Uydurma veri; gerçek firma/ürün adı yok."""
import json
import os
import sqlite3
from datetime import datetime, timedelta

from app.services import backup as backup_svc
from app.services import veri_yonetimi as vy
from tests.test_t14f_veri_yonetimi import PAROLA, _firma, _n, _q, _seed, _uygula


# ─── 6c: sıfırlama içe aktarmadan türemiş kategorileri de temizler ─────────────────────────────────────────

def _kategori_kur(db_path):
    """Otomatik ağaç (üst 'Uyd Ust' > alt 'Uyd Alt') + elle adı verilmiş alt kategori (üstü otomatik)."""
    c = sqlite3.connect(db_path)
    try:
        c.execute("INSERT INTO product_categories(id, name, parent_id) VALUES (901, 'Uyd Ust', NULL)")
        c.execute("INSERT INTO product_categories(id, name, parent_id) VALUES (902, 'Uyd Alt', 901)")
        c.execute("INSERT INTO product_categories(id, name, parent_id) VALUES (903, 'Uyd Ust 2', NULL)")
        c.execute("INSERT INTO product_categories(id, name, parent_id) VALUES (904, 'Uyd Elle Ad', 903)")
        c.execute("UPDATE products SET category_id=902")
        st = {"keys": {"g:ust": 901, "g:ust|alt": 902, "g:ust2": 903, "g:ust2|x": 904},
              "manual": {}, "renamed": [904]}
        c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('category_state', ?)", (json.dumps(st),))
        c.commit()
    finally:
        c.close()


def test_sifirla_turemis_kategorileri_siler_elle_adlandirilani_korur(admin_client, db_path):
    _seed(admin_client)
    _kategori_kur(db_path)
    n_ogrenilen = _n(db_path, "ogrenilen_basliklar")
    sj, r = _uygula(admin_client, {"islem": "sifirla"})
    assert r.status_code == 200, r.text
    kalan = {i for (i,) in _q(db_path, "SELECT id FROM product_categories")}
    # ürünsüz otomatik kategori kalmaz; elle ad verilmiş kategori ve onu taşıyan üst (FK) kalır
    assert kalan == {903, 904}
    st = json.loads(_q(db_path, "SELECT value FROM settings WHERE key='category_state'")[0][0])
    assert st["keys"] == {"g:ust2": 903, "g:ust2|x": 904}      # silinen kimliğe bayat anahtar kalmaz
    assert st["renamed"] == [904]
    assert _n(db_path, "products") == 0
    assert _n(db_path, "ogrenilen_basliklar") == n_ogrenilen    # öğrenilen başlık / ayar / kullanıcı kalır
    assert _n(db_path, "users") >= 1
    # sayım silinecek kategori sayısını önceden söyler (deneme = uygulama)
    t = {x["tablo"]: x["satir"] for x in sj["tablolar"]}
    assert t.get("product_categories") == 2


def test_sifirla_elle_atamalari_temizler_kimlik_yeniden_kullanilinca_uygulanmaz(admin_client, db_path):
    """Elle atama (ürün kimliği → kategori) sıfırlamada gider: ürün kimliği (INTEGER PRIMARY KEY) yeniden kullanılır;
    eski kilit yeni yüklenen BAŞKA ürüne uygulanmamalı."""
    from app.services import categories as cat
    _seed(admin_client)
    _kategori_kur(db_path)
    pid = _q(db_path, "SELECT MIN(id) FROM products")[0][0]
    c = sqlite3.connect(db_path)
    try:
        st = json.loads(c.execute("SELECT value FROM settings WHERE key='category_state'").fetchone()[0])
        st["manual"] = {str(pid): 904}
        c.execute("UPDATE settings SET value=? WHERE key='category_state'", (json.dumps(st),))
        c.commit()
    finally:
        c.close()
    _sj, r = _uygula(admin_client, {"islem": "sifirla"})
    assert r.status_code == 200, r.text
    st = json.loads(_q(db_path, "SELECT value FROM settings WHERE key='category_state'")[0][0])
    assert st["manual"] == {}
    _seed(admin_client)                                          # yeniden yükleme: kimlikler baştan verilir
    assert _q(db_path, "SELECT COUNT(*) FROM products WHERE id=?", (pid,))[0][0] == 1
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    try:
        plan = cat.make_plan(c)
    finally:
        c.close()
    assert plan.final[pid][2] != cat.SRC_ELLE


def test_fabrika_tum_kategorileri_siler(admin_client, db_path):
    _seed(admin_client)
    _kategori_kur(db_path)
    _sj, r = _uygula(admin_client, {"islem": "fabrika"}, parola=PAROLA)
    assert r.status_code == 200, r.text
    assert _n(db_path, "product_categories") == 0


# ─── Yedek birikimi: saklama kuralı (saf hesap) ──────────────────────────────────────────────────────────────

def _e(ad_zaman: datetime, sebep: str, boyut: int = 10):
    name = f"procurement-{ad_zaman:%Y%m%d-%H%M%S}-{sebep}.db"
    return (name, "/yok/" + name, ad_zaman, sebep, boyut, (1, 0))


def test_saklama_plani_son_n_gunluk_ve_korunanlar():
    simdi = datetime(2026, 9, 30, 12, 0, 0)
    girdiler = []
    # bugün 20 içe aktarma yedeği (demo oturumu)
    for i in range(20):
        girdiler.append(_e(simdi - timedelta(minutes=i), "ice-aktarma-orders"))
    # 3 gün önce 2 otomatik yedek: gün başına en sonuncu kalır
    girdiler.append(_e(simdi - timedelta(days=3, hours=1), "oncesi-sil"))
    girdiler.append(_e(simdi - timedelta(days=3, hours=2), "zenginlestirme"))
    # 20 gün önce: 14 gün dışı otomatik → gider; elle ve tur öncesi → hiç silinmez
    girdiler.append(_e(simdi - timedelta(days=20), "ice-aktarma-quotes"))
    girdiler.append(_e(simdi - timedelta(days=20, hours=1), "elle"))
    girdiler.append(_e(simdi - timedelta(days=40), "tur16-oncesi"))
    girdiler.append(_e(simdi - timedelta(days=41), "importer-duzeltme-oncesi"))
    girdiler.sort(key=lambda e: e[2], reverse=True)
    sil = backup_svc.saklama_plani(girdiler, simdi=simdi)
    silinen = {e[0] for e in sil}
    adlar = [e[0] for e in girdiler]
    # bugünün son 10'u kalır (son N), kalan 10'u gider (günün sonuncusu zaten ilk 10'da)
    assert set(adlar[:10]).isdisjoint(silinen)
    assert set(adlar[10:20]) <= silinen
    assert f"procurement-{simdi - timedelta(days=3, hours=1):%Y%m%d-%H%M%S}-oncesi-sil.db" not in silinen
    assert f"procurement-{simdi - timedelta(days=3, hours=2):%Y%m%d-%H%M%S}-zenginlestirme.db" in silinen
    assert f"procurement-{simdi - timedelta(days=20):%Y%m%d-%H%M%S}-ice-aktarma-quotes.db" in silinen
    for korunan in ("elle", "tur16-oncesi", "importer-duzeltme-oncesi"):
        assert not any(a.endswith(f"-{korunan}.db") for a in silinen), korunan
    assert len(silinen) == 12


def test_saklama_plani_korunan_ve_en_yeni_silinmez():
    simdi = datetime(2026, 9, 30, 12, 0, 0)
    girdiler = [_e(simdi - timedelta(days=30 + i), "ice-aktarma-orders") for i in range(15)]
    sil = {e[0] for e in backup_svc.saklama_plani(girdiler, simdi=simdi, protect={girdiler[-1][0]})}
    assert girdiler[0][0] not in sil and girdiler[-1][0] not in sil
    assert len(sil) == 15 - backup_svc.KEEP_COUNT - 1


def test_apply_retention_diskte_kurali_uygular(db_path):
    d = backup_svc.backup_dir()
    os.makedirs(d, exist_ok=True)
    simdi = datetime.now()
    for i in range(14):   # 14 eski içe aktarma yedeği (30+ gün) + 1 elle (eski)
        ad = f"procurement-{simdi - timedelta(days=30 + i):%Y%m%d-%H%M%S}-ice-aktarma-orders.db"
        open(os.path.join(d, ad), "wb").close()
    elle = f"procurement-{simdi - timedelta(days=90):%Y%m%d-%H%M%S}-elle.db"
    open(os.path.join(d, elle), "wb").close()
    assert backup_svc.apply_retention() == 14 - backup_svc.KEEP_COUNT
    kalan = [b["name"] for b in backup_svc.list_backups()]
    assert elle in kalan and len(kalan) == backup_svc.KEEP_COUNT + 1


# ─── Saat: denetim kaydı UTC, yükleme geçmişi yerel — tarih süzgeci yerel gün ────────────────────────────

def test_denetim_tarih_suzgeci_yerel_gun(admin_client, db_path):
    """Arayüz UTC ts'yi yerel saatle gösterir; süzgeçteki gün de YEREL gündür (UTC günü değil)."""
    yerel = datetime(2026, 9, 29, 0, 30, 0)                            # yerel gece yarısını az geçe
    utc = datetime.utcfromtimestamp(yerel.timestamp())                  # aynı an, UTC (saat dilimine göre önceki gün olabilir)
    c = sqlite3.connect(db_path)
    try:
        c.execute("INSERT INTO audit_log(ts, username, action, target, ok) VALUES (?, 'uyd', 'uyd_saat', 'x', 1)",
                  (utc.strftime("%Y-%m-%d %H:%M:%S"),))
        c.commit()
    finally:
        c.close()
    r = admin_client.get("/api/settings/denetim", params={"eylem": "uyd_saat", "baslangic": "2026-09-29",
                                                           "bitis": "2026-09-29"})
    assert r.status_code == 200, r.text
    assert r.json()["toplam"] == 1


# ─── 6b: kayıtlı liste — metin davranışı anlatır ────────────────────────────────────────────────────────────

def test_liste_silinen_metni_davranisi_anlatir(admin_client, db_path, monkeypatch):
    _seed(admin_client)
    c = sqlite3.connect(db_path)
    try:
        c.execute("INSERT INTO kayitli_listeler (id, ad, tur, sahip_kullanici) VALUES (1, 'Uyd liste', 'siparis', 1)")
        for no in ("S-1", "S-9"):
            c.execute("INSERT INTO kayitli_liste_kalemleri SELECT 1, id FROM purchase_orders WHERE order_no=?", (no,))
        c.commit()
    finally:
        c.close()
    _sj, r = _uygula(admin_client, {"islem": "sil", "firmalar": [_firma(db_path, "B2")], "turler": ["siparis"]})
    assert r.status_code == 200 and r.json()["listeler"]["kalem"] == 1
    ac = admin_client.get("/api/listeler/1").json()
    assert ac["kayit"] == 1 and ac["silinen"] == 0          # Veri Yönetimi silmesi kalemi listeden çıkarır
    metin = ac["basis"]["silinen"]
    assert "listede tutulur" not in metin
    assert "Veri Yönetimi" in metin and "çıkarılır" in metin
