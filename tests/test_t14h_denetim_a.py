"""Tur 14H-A denetim bulguları (KAPI hükmü): #1 toplam satırı kayıt yutmaz / kontrol toplamı doğru satırdan ·
#3 yeniden eşleme K9 kapısından geçer · 5c geri almada elle düzeltme sessizce silinmez · ş1 "bunlar farklı" kararı
silinen kimlikle gider · ş2 sıfırlama firma yetkisinin gideceğini söyler · ş3 beklenen_toplam zorunlu.
Veri uydurmadır (prob betikleri %TEMP%\\t14h-a\\tests\\test_prob_h14a*.py'den taşındı)."""
import json
import sqlite3

from app.services.tanima import dosya as dz
from tests.test_t14f_veri_yonetimi import _yukle, _uygula, _q, _firma, _sayimlar, SH, SM
from tests.test_t14g_kesisim_kapi import BASLIK, ESLEME, _kayitlar, _uygula as k_uygula, _profil


# ── #1 toplam satırı ─────────────────────────────────────────────────────────────────────────────────────────

def test_h1_toplam_ile_baslayan_kayit_ayiklanmaz():
    cari = [["Cari Hesap Kodu", "Cari Hesap Ünvanı", "Borç", "Alacak"],
            ["120.01.001", "Uyd Demir Ltd", 1000.0, 0.0],
            ["120.01.002", "Total Uyd Enerji Ltd", 1500.0, 0.0],
            ["120.01.003", "Uyd Boya AŞ", 250.0, 0.0],
            ["Genel Toplam", None, 2750.0, 0.0]]
    z = dz.dosya_zekasi(cari)
    assert [a["satir"] for a in z["ayiklanan"] if a["tur"] == "toplam"] == [4]
    urun = [["Ürün Adı", "Miktar", "Birim Fiyat"], ["Uyd Vida", 5, 10.0], ["Toplam Kalite Seti", 2, 120.0],
            ["Uyd Pul", 3, 1.0], ["TOPLAM:", 10, 131.0]]
    z2 = dz.dosya_zekasi(urun)
    assert [a["satir"] for a in z2["ayiklanan"]] == [4]


def _ham_kontrol():
    return [["Ürün Adı", "Tutar"], ["Uyd Vida", 1000.0], ["Uyd Pul", 500.0], ["Toplam Kalite Seti", 1500.0],
            ["Toplam", 1500.0], ["Ara Toplam", 3000.0], ["Genel Toplam", 3000.0], ["Grand Total", 3000.0]]


def test_h1_kontrol_toplami_son_genel_toplam():
    ham = _ham_kontrol()
    z = dz.dosya_zekasi(ham)
    assert 3 not in [a["satir"] for a in z["ayiklanan"]]                       # kayıt satırı kalır
    assert {k["satir"] for k in z["kontrol_toplami"]} == {7}                   # SON genel toplam (Grand Total)
    ayik = [(i, ham[i]) for i in (4, 5, 6, 7)]
    esit = dz.kontrol_karsilastir(ayik, [ham[1], ham[2], ham[3]], {"amount": 1})
    assert esit["satir"] == 7 and esit["esit"] is True                         # 1000+500+1500 = 3000
    yutuldu = dz.kontrol_karsilastir(ayik + [(3, ham[3])], [ham[1], ham[2]], {"amount": 1})
    assert yutuldu["esit"] is False                                            # kayıt yutulursa EŞİT DEĞİL
    # genel toplam yoksa son "Toplam"; ara toplam kontrol değildir
    yalniz = dz.kontrol_karsilastir([(4, ham[4]), (5, ham[5])], [ham[1], ham[2]], {"amount": 1})
    assert yalniz["satir"] == 4 and yalniz["esit"] is True


def test_h1_kimlik_alani_dolu_satir_ayiklanmaz(admin_client, db_path):
    rows = [BASLIK,
            ["A1", "S-1", "Uyd Ted", "Uyd Vida", 1, 1000, 1000],
            ["A1", "S-2", "Uyd Ted", "Toplam Kalite Seti", 1, 500, 500],   # istemci yanlışlıkla ayıklatıyor
            ["", "Genel Toplam", "", "", "", "", 1500]]                   # etiket sipariş no sütununda: toplamdır
    r = k_uygula(admin_client, rows, dry_run="false", ayikla_json=json.dumps([2, 3]))
    assert r.status_code == 200, r.text
    assert _q(db_path, "SELECT order_no FROM purchase_orders ORDER BY order_no") == [("S-1",), ("S-2",)]


# ── #3 yeniden eşleme K9 ─────────────────────────────────────────────────────────────────────────────────────

def test_h3_yeniden_esleme_kapidan_gecer(admin_client, db_path):
    sid = _profil(admin_client)
    s = k_uygula(admin_client, [BASLIK] + _kayitlar(), sablon_id=sid, dry_run="false").json()
    assert s["ok"], s
    run1 = s["import_run_id"]
    once = _q(db_path, "SELECT SUM(unit_price), SUM(quantity) FROM order_items")[0]
    ters = dict(ESLEME, quantity=5, unit_price=4)                   # miktar <-> birim fiyat yer değiştir
    r = admin_client.post(f"/api/import/runs/{run1}/yeniden-esle", json={"mapping": ters, "dry_run": False})
    assert r.status_code == 400, r.text
    assert "gerekçe" in json.dumps(r.json(), ensure_ascii=False)
    assert _q(db_path, "SELECT SUM(unit_price), SUM(quantity) FROM order_items")[0] == once
    kuru = admin_client.post(f"/api/import/runs/{run1}/yeniden-esle", json={"mapping": ters, "dry_run": True})
    assert kuru.status_code == 200 and kuru.json()["kapi"]["gerekce_gerekli"] is True
    r2 = admin_client.post(f"/api/import/runs/{run1}/yeniden-esle",
                           json={"mapping": ters, "dry_run": False, "gerekce": "Uyd gerekce: sutunlar ters"})
    assert r2.status_code == 200, r2.text
    assert _q(db_path, "SELECT COUNT(*) FROM audit_log WHERE detail LIKE '%Uyd gerekce: sutunlar ters%'")[0][0] >= 1


# ── 5c geri al × elle düzeltme ───────────────────────────────────────────────────────────────────────────────

def test_h5c_geri_al_elle_duzeltmeyi_sessizce_silmez(admin_client, db_path):
    _yukle(admin_client, SH, [["S-1", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Vida", 100, "10.03.2024"]], SM, "orders")
    r2 = _yukle(admin_client, SH, [["S-1", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Vida", 100, "11.03.2024"],
                                   ["S-2", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Pul", 5, "11.03.2024"],
                                   ["S-3", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Pul", 7, "11.03.2024"]], SM, "orders")
    c = sqlite3.connect(db_path)
    for no in ("S-1", "S-2"):          # 14E elle düzeltme: damga değişmez, değişiklik kaydı ETKİN
        pid = c.execute("SELECT id FROM purchase_orders WHERE order_no=?", (no,)).fetchone()[0]
        c.execute("UPDATE purchase_orders SET extra=json('{\"uyd_alan\":\"elle-duzeltildi\"}') WHERE id=?", (pid,))
        c.execute("INSERT INTO degisiklik_kaydi(kullanici, tur, tablo, kayit_id, alan, eski, yeni) "
                  "VALUES('admin','duzeltme','purchase_orders',?,'uyd_alan',NULL,'elle-duzeltildi')", (pid,))
    c.commit()
    c.close()
    kapsam = {"islem": "geri_al", "run_id": r2["import_run_id"]}
    sj = admin_client.post("/api/settings/veri/sayim", json=kapsam).json()
    assert {x["kaynak"]: x["satir"] for x in sj["sonradan_degisen"]}.get("elle düzeltme") == 2, sj
    _s, r = _uygula(admin_client, kapsam)                             # varsayılan: koru
    assert r.status_code == 200, r.text
    ex = dict(_q(db_path, "SELECT order_no, extra FROM purchase_orders"))
    assert "elle-duzeltildi" in (ex.get("S-1") or "") and "elle-duzeltildi" in (ex.get("S-2") or "")
    assert "S-3" not in ex                                              # düzeltilmemiş eklenen satır geri alındı


# ── ş1 / ş2 / ş3 ─────────────────────────────────────────────────────────────────────────────────────────────

def test_s1_sil_bunlar_farkli_kararini_da_siler(admin_client, db_path):
    _yukle(admin_client, SH, [["S-9", "A1", "Uyd Firma A", "Uyd Ted Tek", "Uyd Vida", 100, "10.03.2024"]], SM, "orders")
    _yukle(admin_client, SH, [["S-8", "B2", "Uyd Firma B", "Uyd Ted Kalan", "Uyd Pul", 100, "10.03.2024"]], SM, "orders")
    sid = _q(db_path, "SELECT id FROM suppliers WHERE name='Uyd Ted Tek'")[0][0]
    kid = _q(db_path, "SELECT id FROM suppliers WHERE name='Uyd Ted Kalan'")[0][0]
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO ayri_tutulan_kumeler(varlik, imza) VALUES('tedarikci', ?)",
              (f"tedarikci:{min(sid, 99999)},{max(sid, 99999)}",))
    c.execute("INSERT INTO ayri_tutulan_kumeler(varlik, imza) VALUES('tedarikci', ?)", (f"tedarikci:{kid},99998",))
    c.commit()
    c.close()
    kapsam = {"islem": "sil", "turler": ["siparis"], "firmalar": [_firma(db_path, "A1")]}
    sj, r = _uygula(admin_client, kapsam)
    assert {x["tablo"]: x["satir"] for x in sj["tablolar"]}.get("ayri_tutulan_kumeler") == 1, sj
    assert r.status_code == 200, r.text
    assert _q(db_path, "SELECT imza FROM ayri_tutulan_kumeler") == [(f"tedarikci:{kid},99998",)]


def test_s2_sifirla_firma_yetkisini_soyler(admin_client, db_path):
    _yukle(admin_client, SH, [["S-9", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Vida", 100, "10.03.2024"]], SM, "orders")
    c = sqlite3.connect(db_path)
    # Tur 32-A: firma yetkisi profilde (access_profile_companies); eski user_companies artık kaynak değil
    pid = c.execute("INSERT INTO access_profiles(name, builtin, tum_firmalar) VALUES('Uyd profil', NULL, 0)").lastrowid
    c.execute("INSERT INTO access_profile_companies(profile_id, company_id) VALUES(?, ?)", (pid, _firma(db_path, "A1")))
    c.commit()
    c.close()
    sj = admin_client.post("/api/settings/veri/sayim", json={"islem": "sifirla"}).json()
    # Tur 28-A (karar 2026-10-02): firma ve firma yetkisi sıfırlamada KORUNUR — sayım bunu açıkça söyler
    assert not {"user_companies", "access_profile_companies"} & {x["tablo"] for x in sj["tablolar"]}, sj
    assert "companies" not in {x["tablo"] for x in sj["tablolar"]}, sj
    assert not any("Firma yetkileri de gider" in u for u in sj["uyarilar"]), sj["uyarilar"]
    assert any("Firmalar ve firma yetkileri korunur" in b and "1 profil-firma" in b for b in sj["bilgiler"]), sj
    assert {x["tablo"]: x["satir"] for x in sj["kalan_tablolar"]}.get("access_profile_companies") == 1, sj


def test_s3_beklenen_toplam_zorunlu(admin_client, db_path):
    _yukle(admin_client, SH, [["S-9", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Vida", 100, "10.03.2024"]], SM, "orders")
    kapsam = {"islem": "sil", "turler": ["siparis"], "firmalar": [_firma(db_path, "A1")]}
    sj = admin_client.post("/api/settings/veri/sayim", json=kapsam).json()
    once = _sayimlar(db_path)
    r = admin_client.post("/api/settings/veri/uygula", json=dict(kapsam, onay=sj["onay_metni"]))
    assert r.status_code == 400 and "beklenen_toplam" in r.json()["detail"]
    assert _sayimlar(db_path) == once
