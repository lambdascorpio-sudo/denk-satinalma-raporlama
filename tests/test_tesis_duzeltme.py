"""Tur 77 düzeltme paketi (D1-D6) kapatma kanıtı. Tüm veri UYDURMA.

D1 sıfırlama/silme/geri alma tesis ve profile dokunmaz · D2 firma birleşince tesis birleşir, yetim kalmaz, geri alınır ·
D3 firma adı yalnız başlıkla bağlanır · D4 teklif değiştirmede tesis uydurulmaz · D5 boş kolon/boş firma tesisi silmez ·
D6 tesis izinli profil eski yedekten dönüşte kırılmaz.
"""
import json
import sqlite3

import pytest

from app import database
from app.services import backup, birlestir as B, veri_yonetimi as vy
from app.services.tanima.atama import tani_hepsi
from tests.test_t14f_veri_yonetimi import XLSX, _uygula, _xlsx, _yukle as _dosya_yukle
from tests.test_tesis_cekirdek import (SIPARIS_BASLIK, SIPARIS_ESLEME, TALEP_BASLIK, TALEP_ESLEME, TEKLIF_BASLIK,
                                       TEKLIF_ESLEME, TESIS_BASLIK, _s, _sor, _yukle)

YETIM_TABLOLAR = ("order_items", "purchase_orders", "requisitions", "requisition_items", "quotes",
                  "access_profile_tesisler")
TURLER = ("orders", "requisitions", "quotes")
AD_SUTUNLARI = ("id", "company_id", "tesis_id", "tesis_durumu", "tesis_kaynak")


def _talep_satir(no, firma, urun, *ek):
    return [no, firma, urun, f"Uyd Urun {urun}", "2", "ADET", *ek]


def _teklif_satir(no, firma, urun, *ek, fiyat="10"):
    return [no, firma, "Uyd Ted", urun, f"Uyd Urun {urun}", fiyat, "TRY", "2", *ek]


SATIR = {"orders": _s, "requisitions": _talep_satir, "quotes": _teklif_satir}
BASLIK = {"orders": SIPARIS_BASLIK, "requisitions": TALEP_BASLIK, "quotes": TEKLIF_BASLIK}
ESLEME = {"orders": SIPARIS_ESLEME, "requisitions": TALEP_ESLEME, "quotes": TEKLIF_ESLEME}
NO = {"orders": "S", "requisitions": "T", "quotes": "D"}
KALEM_DURUMU = {
    "orders": "SELECT c.code, p.code, t.tesis_kodu FROM order_items k JOIN purchase_orders b ON b.id = k.order_id "
              "JOIN companies c ON c.id = b.company_id JOIN products p ON p.id = k.product_id "
              "LEFT JOIN tesisler t ON t.id = k.tesis_id ORDER BY 1, 2",
    "requisitions": "SELECT c.code, p.code, t.tesis_kodu FROM requisition_items k "
                    "JOIN requisitions b ON b.id = k.requisition_id JOIN companies c ON c.id = b.company_id "
                    "JOIN products p ON p.id = k.product_id LEFT JOIN tesisler t ON t.id = k.tesis_id ORDER BY 1, 2",
    "quotes": "SELECT c.code, p.code, t.tesis_kodu FROM quotes k JOIN companies c ON c.id = k.company_id "
              "JOIN products p ON p.id = k.product_id LEFT JOIN tesisler t ON t.id = k.tesis_id ORDER BY 1, 2",
}


def _tesis_baslik(tur):
    return BASLIK[tur] + TESIS_BASLIK


def _tesis_esleme(tur):
    n = len(BASLIK[tur])
    return dict(ESLEME[tur], tesis_kodu=n, tesis_aciklamasi=n + 1)


def _tesisli_yukle(c, tur, satirlar, mode="merge"):
    """satirlar: (belge sonu, firma, ürün, kod, açıklama)"""
    return _yukle(c, [SATIR[tur](f"{NO[tur]}-{no}", firma, urun, kod, ack) for no, firma, urun, kod, ack in satirlar],
                  _tesis_baslik(tur), _tesis_esleme(tur), data_type=tur, mode=mode)


def _yaz(db_path, sql, *prm):
    c = sqlite3.connect(db_path)
    try:
        cur = c.execute(sql, prm)
        c.commit()
        return cur.lastrowid
    finally:
        c.close()


def _tek(db_path, sql, *prm):
    return _sor(db_path, sql, *prm)[0][0]


def _yetim(db_path):
    return {t: _tek(db_path, f"SELECT COUNT(*) FROM {t} WHERE tesis_id IS NOT NULL AND "
                             "tesis_id NOT IN (SELECT id FROM tesisler)") for t in YETIM_TABLOLAR}


YETIM_YOK = dict.fromkeys(YETIM_TABLOLAR, 0)


def _tesis_id(db_path, firma, anahtar):
    return _tek(db_path, "SELECT t.id FROM tesisler t JOIN companies c ON c.id = t.company_id "
                         "WHERE c.code=? AND t.tesis_anahtari=?", firma, anahtar)


def _firma_id(db_path, kod):
    return _tek(db_path, "SELECT id FROM companies WHERE code=?", kod)


def _profil(db_path, ad="Uyd Profil", tesisler=(), kapsam=(), ekranlar=("uyd_ekran_1", "uyd_ekran_2")):
    c = sqlite3.connect(db_path)
    try:
        pid = c.execute("INSERT INTO access_profiles(name, builtin, tum_firmalar, tum_tesisler) "
                        "VALUES(?, 'ozel', 0, 0)", (ad,)).lastrowid
        c.executemany("INSERT INTO access_profile_screens(profile_id, screen_key, enabled) VALUES(?, ?, 1)",
                      [(pid, e) for e in ekranlar])
        c.executemany("INSERT INTO access_profile_tesisler(profile_id, tesis_id) VALUES(?, ?)",
                      [(pid, t) for t in tesisler])
        c.executemany("INSERT INTO access_profile_tesis_firmalari(profile_id, company_id) VALUES(?, ?)",
                      [(pid, f) for f in kapsam])
        c.commit()
        return pid
    finally:
        c.close()


def _profil_durumu(db_path):
    return {t: _sor(db_path, f"SELECT * FROM {t} ORDER BY 1, 2") for t in
            ("access_profiles", "access_profile_screens", "access_profile_tesisler", "access_profile_tesis_firmalari")}


# ── D1: sıfırlama, silme, geri alma ───────────────────────────────────────────────────────────────────────────────────

def test_d1_sema_tesis_bagimli_izin_sifirlamada_kalir_yukleme_damgasi_yok(db_path):
    database.init_db()
    conn = sqlite3.connect(db_path)
    try:
        sema = vy.Sema(conn)
        assert sema.sinifi("tesisler") == "bagimli"
        assert sema.sinifi("access_profile_tesis_firmalari") == "bagimli"
        assert sema.sinifi("access_profile_tesisler") == "sifirlamada_kalir"
        assert sema.ortak == {"companies", "suppliers", "products"}
        assert "import_run_id" not in {r[1] for r in conn.execute("PRAGMA table_info(tesisler)")}
    finally:
        conn.close()


def test_d1_sifirla_profil_ekran_tesis_ad_panel_ve_admin_me_degismez(admin_client, db_path):
    _tesisli_yukle(admin_client, "orders", [("1", "A01", "U1", "01", "Örnek Tesis"), ("2", "A01", "U2", "02", "İkinci")])
    t1, t2 = _tesis_id(db_path, "A01", "1"), _tesis_id(db_path, "A01", "2")
    _yaz(db_path, "UPDATE tesisler SET ad_panel='Uyd Panel Adı' WHERE id=?", t1)
    _profil(db_path, tesisler=[t1, t2], kapsam=[_firma_id(db_path, "A01")])
    tesis_once, profil_once = _sor(db_path, "SELECT * FROM tesisler ORDER BY id"), _profil_durumu(db_path)
    me_once = admin_client.get("/api/auth/me").json()
    _sj, r = _uygula(admin_client, {"islem": "sifirla"})
    assert r.status_code == 200, r.text[:500]
    assert _tek(db_path, "SELECT COUNT(*) FROM purchase_orders") == 0
    assert _sor(db_path, "SELECT * FROM tesisler ORDER BY id") == tesis_once
    assert _profil_durumu(db_path) == profil_once
    assert len(profil_once["access_profile_screens"]) >= 2
    # Tur 94-C: /me.ornek_veri.kendi_verisi veriden hesaplanır (ornek_veri.durum) — sıfırlamada veri gittiği için
    # True → False olması DOĞRU; profil/ekran/kimlik alanlarının geri kalanı değişmez
    me_sonra = admin_client.get("/api/auth/me").json()
    assert me_once.pop("ornek_veri") == {"var": False, "kendi_verisi": True}
    assert me_sonra.pop("ornek_veri") == {"var": False, "kendi_verisi": False}
    assert me_sonra == me_once
    assert _yetim(db_path) == YETIM_YOK


def test_d1_sifirla_sonrasi_yeniden_yukleme_ayni_tesis_kimligine_baglanir(admin_client, db_path):
    satir = [("1", "A01", "U1", "01", "Örnek Tesis")]
    _tesisli_yukle(admin_client, "orders", satir)
    t1 = _tesis_id(db_path, "A01", "1")
    _sj, r = _uygula(admin_client, {"islem": "sifirla"})
    assert r.status_code == 200, r.text[:500]
    _tesisli_yukle(admin_client, "orders", satir)
    assert _sor(db_path, "SELECT DISTINCT tesis_id FROM order_items") == [(t1,)]
    assert _tek(db_path, "SELECT COUNT(*) FROM tesisler") == 1


def test_d1_sil_firma_tesisi_ve_izni_gider_oteki_firma_ve_profil_ayni_yetim_yok(admin_client, db_path):
    _tesisli_yukle(admin_client, "orders", [("1", "A01", "U1", "01", "Örnek A"), ("2", "B01", "U1", "05", "Örnek B")])
    ta, tb = _tesis_id(db_path, "A01", "1"), _tesis_id(db_path, "B01", "5")
    fa, fb = _firma_id(db_path, "A01"), _firma_id(db_path, "B01")
    pid = _profil(db_path, tesisler=[ta, tb], kapsam=[fa, fb])
    a_once = _sor(db_path, "SELECT * FROM tesisler WHERE id=?", ta)
    _sj, r = _uygula(admin_client, {"islem": "sil", "firmalar": [fb], "turler": list(vy.TURLER)})
    assert r.status_code == 200, r.text[:500]
    assert _sor(db_path, "SELECT id FROM tesisler") == [(ta,)]
    assert _sor(db_path, "SELECT * FROM tesisler WHERE id=?", ta) == a_once
    assert _sor(db_path, "SELECT profile_id, tesis_id FROM access_profile_tesisler") == [(pid, ta)]
    assert _sor(db_path, "SELECT profile_id, company_id FROM access_profile_tesis_firmalari") == [(pid, fa)]
    assert _tek(db_path, "SELECT COUNT(*) FROM access_profiles WHERE id=?", pid) == 1
    assert _yetim(db_path) == YETIM_YOK


def test_d1_sil_tek_veri_turu_tesisi_ve_profili_bozmaz(admin_client, db_path):
    _tesisli_yukle(admin_client, "orders", [("1", "A01", "U1", "01", "Örnek A")])
    _tesisli_yukle(admin_client, "quotes", [("1", "A01", "U1", "01", "Örnek A")])
    ta = _tesis_id(db_path, "A01", "1")
    _profil(db_path, tesisler=[ta], kapsam=[_firma_id(db_path, "A01")])
    tesis_once, profil_once = _sor(db_path, "SELECT * FROM tesisler"), _profil_durumu(db_path)
    _sj, r = _uygula(admin_client, {"islem": "sil", "firmalar": [_firma_id(db_path, "A01")], "turler": ["teklif"]})
    assert r.status_code == 200, r.text[:500]
    assert _tek(db_path, "SELECT COUNT(*) FROM quotes") == 0
    assert _sor(db_path, "SELECT DISTINCT tesis_id FROM order_items") == [(ta,)]
    assert _sor(db_path, "SELECT * FROM tesisler") == tesis_once
    assert _profil_durumu(db_path) == profil_once
    assert _yetim(db_path) == YETIM_YOK


def test_d1_geri_al_ilk_yukleme_basvurulari_doner_acilan_tesis_kalir_profil_ayni_yetim_yok(admin_client, db_path):
    baslik, esleme = _tesis_baslik("orders"), _tesis_esleme("orders")
    _dosya_yukle(admin_client, baslik, [_s("S-1", "A01", "U1", "01", "Örnek Tesis")], esleme, "orders")
    t1 = _tesis_id(db_path, "A01", "1")
    _yaz(db_path, "UPDATE tesisler SET ad_panel='Uyd Panel Adı' WHERE id=?", t1)
    pid = _profil(db_path, tesisler=[t1], kapsam=[_firma_id(db_path, "A01")])
    r2 = _dosya_yukle(admin_client, baslik, [_s("S-1", "A01", "U1", "02", "İkinci"), _s("S-2", "A01", "U2", "02", "İkinci")],
                      esleme, "orders")["import_run_id"]
    t2 = _tesis_id(db_path, "A01", "2")
    assert _sor(db_path, "SELECT DISTINCT tesis_id FROM order_items") == [(t2,)]
    profil_once = _profil_durumu(db_path)
    _sj, r = _uygula(admin_client, {"islem": "geri_al", "run_id": r2})
    assert r.status_code == 200, r.text[:500]
    assert _sor(db_path, "SELECT po.order_no, oi.tesis_id, po.tesis_id FROM order_items oi "
                         "JOIN purchase_orders po ON po.id = oi.order_id") == [("S-1", t1, t1)]
    # ikinci yüklemenin açtığı, artık kullanılmayan tesis satırı firma yaşadığı için KALIR (sabit kural)
    assert _sor(db_path, "SELECT id, ad_panel FROM tesisler ORDER BY id") == [(t1, "Uyd Panel Adı"), (t2, None)]
    assert _profil_durumu(db_path) == profil_once
    assert _sor(db_path, "SELECT profile_id, tesis_id FROM access_profile_tesisler") == [(pid, t1)]
    assert _yetim(db_path) == YETIM_YOK


# ── D2: firma birleştirme ─────────────────────────────────────────────────────────────────────────────────────────────

def _birlestir(db_path):
    conn = sqlite3.connect(db_path, isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN")
        plan = B.birlestir(conn)
        conn.execute("COMMIT")
        return plan
    finally:
        conn.close()


def _birlestirmeyi_geri_al(db_path, plan):
    kayit = json.loads(json.dumps(plan["birlesen"][0], default=str))
    conn = sqlite3.connect(db_path, isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN")
        B.geri_al(conn, kayit)
        conn.execute("COMMIT")
    finally:
        conn.close()


def _ayni_koda_indir(db_path, kodlar):
    """Kodlar: {eski kod: yeni kod}; firma birleşmesinin kimlik eşitliği uydurulur, ad aynı."""
    for eski, yeni in kodlar.items():
        _yaz(db_path, "UPDATE companies SET code=?, name='Uyd Firma' WHERE code=?", yeni, eski)


def _uc_turde_yukle(c, satirlar):
    for tur in TURLER:
        _tesisli_yukle(c, tur, satirlar)


def _kurulum_d2(c, db_path, ack_a="Örnek A", ack_b="Örnek B"):
    _uc_turde_yukle(c, [("1", "A01", "U1", "01", ack_a), ("2", "B01", "U2", "1", ack_b)])
    ta, tb = _tesis_id(db_path, "A01", "1"), _tesis_id(db_path, "B01", "1")
    assert ta < tb
    _yaz(db_path, "UPDATE tesisler SET created_at='2026-01-01 10:00:00' WHERE id=?", tb)
    _ayni_koda_indir(db_path, {"A01": "07", "B01": "7"})
    return ta, tb


def _tesis_goruntusu(db_path):
    sonuc = {"companies": _sor(db_path, "SELECT id, code, name FROM companies ORDER BY id"),
             "tesisler": _sor(db_path, "SELECT * FROM tesisler ORDER BY id"),
             "izin": _sor(db_path, "SELECT * FROM access_profile_tesisler ORDER BY 1, 2")}
    for t in YETIM_TABLOLAR[:-1]:
        sutun = [r[1] for r in _sor(db_path, f"PRAGMA table_info({t})") if r[1] in AD_SUTUNLARI]
        sonuc[t] = _sor(db_path, f"SELECT {', '.join(sutun)} FROM {t} ORDER BY id")
    return sonuc


def test_d2_ayni_anahtarli_tesisler_birlesir_aciklama_ve_tarih_farki_engel_degil_yetim_yok(admin_client, db_path):
    ta, tb = _kurulum_d2(admin_client, db_path)
    plan = _birlestir(db_path)
    assert plan["atlanan"] == [] and len(plan["birlesen"]) == 1
    assert _sor(db_path, "SELECT id FROM companies") == [(_firma_id(db_path, "07"),)]
    assert _sor(db_path, "SELECT id, aciklama FROM tesisler") == [(ta, "Örnek A")]
    assert _yetim(db_path) == YETIM_YOK
    for t in YETIM_TABLOLAR[:-1]:
        assert _sor(db_path, f"SELECT DISTINCT tesis_id FROM {t}") == [(ta,)], t


def test_d2_baslik_silinen_tesisten_kalana_yeniden_turer(admin_client, db_path):
    ta, tb = _kurulum_d2(admin_client, db_path)
    assert _sor(db_path, "SELECT tesis_id FROM purchase_orders WHERE order_no='S-2'") == [(tb,)]
    assert _sor(db_path, "SELECT tesis_id FROM requisitions WHERE req_no='T-2'") == [(tb,)]
    _birlestir(db_path)
    assert _sor(db_path, "SELECT tesis_id FROM purchase_orders WHERE order_no='S-2'") == [(ta,)]
    assert _sor(db_path, "SELECT tesis_id FROM requisitions WHERE req_no='T-2'") == [(ta,)]


def test_d2_profil_izni_kalana_tasinir_kalanda_varsa_cift_olmaz(admin_client, db_path):
    ta, tb = _kurulum_d2(admin_client, db_path)
    p1 = _profil(db_path, ad="Uyd Yalnız Silinen", tesisler=[tb])
    p2 = _profil(db_path, ad="Uyd İkisi", tesisler=[ta, tb])
    _birlestir(db_path)
    assert _sor(db_path, "SELECT profile_id, tesis_id FROM access_profile_tesisler ORDER BY 1") == [(p1, ta), (p2, ta)]
    assert _yetim(db_path) == YETIM_YOK


def test_d2_kalanin_dolu_degeri_kalir_bosken_gelenin_dolusu_alinir(admin_client, db_path):
    ta, tb = _kurulum_d2(admin_client, db_path)
    _yaz(db_path, "UPDATE tesisler SET aciklama=NULL, ad_panel='Uyd Kalan Panel' WHERE id=?", ta)
    _yaz(db_path, "UPDATE tesisler SET aciklama='Uyd Gelen', ad_panel='Uyd Gelen Panel' WHERE id=?", tb)
    _birlestir(db_path)
    assert _sor(db_path, "SELECT aciklama, ad_panel FROM tesisler") == [("Uyd Gelen", "Uyd Kalan Panel")]


def test_d2_kalan_panel_adi_bosken_gelenin_panel_adi_alinir(admin_client, db_path):
    ta, tb = _kurulum_d2(admin_client, db_path)
    _yaz(db_path, "UPDATE tesisler SET ad_panel='Uyd Gelen Panel' WHERE id=?", tb)
    _birlestir(db_path)
    assert _sor(db_path, "SELECT aciklama, ad_panel FROM tesisler") == [("Örnek A", "Uyd Gelen Panel")]


def test_d2_iki_firmada_birebir_ayni_siparis_birlesmeyi_atlatmaz(admin_client, db_path):
    _tesisli_yukle(admin_client, "orders", [("9", "A01", "U1", "01", "Örnek A"), ("9", "B01", "U1", "1", "Örnek B")])
    ta = _tesis_id(db_path, "A01", "1")
    _ayni_koda_indir(db_path, {"A01": "07", "B01": "7"})
    plan = _birlestir(db_path)
    assert plan["atlanan"] == [] and len(plan["birlesen"]) == 1
    assert _sor(db_path, "SELECT order_no, tesis_id FROM purchase_orders") == [("S-9", ta)]
    assert _sor(db_path, "SELECT tesis_id FROM order_items") == [(ta,)]
    assert _yetim(db_path) == YETIM_YOK


def test_d2_sonraki_yeni_tesis_silinen_kimligi_almaz(admin_client, db_path):
    _ta, tb = _kurulum_d2(admin_client, db_path)
    _birlestir(db_path)
    _tesisli_yukle(admin_client, "orders", [("5", "07", "U1", "09", "Yeni")])
    assert _tesis_id(db_path, "07", "9") > tb


def test_d2_zincir_uc_firma_anahtar_yalniz_birlesen_ikisinde_tek_tesise_iner_ve_geri_alinir(admin_client, db_path):
    _uc_turde_yukle(admin_client, [("1", "A01", "U1", "01", "Örnek A"), ("2", "B01", "U2", "05", "Örnek B"),
                                   ("3", "C01", "U3", "5", "Örnek C")])
    ta, tb, tc = _tesis_id(db_path, "A01", "1"), _tesis_id(db_path, "B01", "5"), _tesis_id(db_path, "C01", "5")
    p = _profil(db_path, tesisler=[tc])
    _ayni_koda_indir(db_path, {"A01": "07", "B01": "7", "C01": "007"})
    once = _tesis_goruntusu(db_path)
    plan = _birlestir(db_path)
    assert plan["atlanan"] == [] and len(plan["birlesen"]) == 1
    kalan = _firma_id(db_path, "07")
    assert _sor(db_path, "SELECT id, company_id, aciklama FROM tesisler ORDER BY id") == [(ta, kalan, "Örnek A"),
                                                                                          (tb, kalan, "Örnek B")]
    assert _sor(db_path, "SELECT profile_id, tesis_id FROM access_profile_tesisler") == [(p, tb)]
    assert _yetim(db_path) == YETIM_YOK
    for t in YETIM_TABLOLAR[:-1]:
        assert _sor(db_path, f"SELECT DISTINCT tesis_id FROM {t} ORDER BY 1") == [(ta,), (tb,)], t
    _birlestirmeyi_geri_al(db_path, plan)
    assert _tesis_goruntusu(db_path) == once


def test_d2_birlestirme_geri_alinca_eski_tesis_ve_basvurular_birebir_doner(admin_client, db_path):
    ta, tb = _kurulum_d2(admin_client, db_path)
    _yaz(db_path, "UPDATE tesisler SET aciklama=NULL WHERE id=?", ta)       # doldurulan alan da geri dönmeli
    p1 = _profil(db_path, ad="Uyd Yalnız Silinen", tesisler=[tb])
    p2 = _profil(db_path, ad="Uyd İkisi", tesisler=[ta, tb])
    once = _tesis_goruntusu(db_path)
    assert (p1, tb) in once["izin"] and (p2, tb) in once["izin"]
    plan = _birlestir(db_path)
    assert _tek(db_path, "SELECT COUNT(*) FROM tesisler") == 1
    _birlestirmeyi_geri_al(db_path, plan)
    assert _tesis_goruntusu(db_path) == once
    assert _yetim(db_path) == YETIM_YOK


# ── D3: firma adı yalnız başlıkla ─────────────────────────────────────────────────────────────────────────────────────

def _az_cesitli_firma_dosyasi():
    baslik = [f"Kolon{i}" for i in range(4)]
    satir = [[f"Uyd-{i}", "A01", "Uyd Sanayi A.Ş." if i % 2 else "Uyd Ticaret LTD", i + 1] for i in range(24)]
    return baslik, satir


def test_d3_talep_teklif_az_cesitli_sirket_kolonu_firma_adina_dusmez_sipariste_duser():
    baslik, satir = _az_cesitli_firma_dosyasi()
    turler = tani_hepsi(baslik, satir)["turler"]
    assert turler["orders"]["company_name"]["sutun"] == 2         # pozitif kontrol: sezgi kolonu görüyor
    assert turler["requisitions"]["company_name"]["sutun"] != 2
    assert turler["quotes"]["company_name"]["sutun"] != 2


def test_d3_onizleme_suggested_mappings_talep_teklifte_basliksiz_kolonu_firma_adi_yapmaz(admin_client, db_path):
    baslik, satir = _az_cesitli_firma_dosyasi()
    r = admin_client.post("/api/import/preview", files={"file": ("v.xlsx", _xlsx(baslik, satir), XLSX)})
    assert r.status_code == 200, r.text[:500]
    sm = r.json()["suggested_mappings"]
    assert sm["requisitions"].get("company_name") != 2
    assert sm["quotes"].get("company_name") != 2


def _ad_yukle(c, tur, no, firma, ad, kolon_basligi):
    n = len(BASLIK[tur])
    return _yukle(c, [SATIR[tur](f"{NO[tur]}-{no}", firma, "U1", ad)], BASLIK[tur] + [kolon_basligi],
                  dict(ESLEME[tur], company_name=n), data_type=tur)


@pytest.mark.parametrize("tur", TURLER)
def test_d3_baska_baslikla_esli_kolon_mevcut_adi_degistirmez_yeni_firmaya_ad_yazar(admin_client, db_path, tur):
    _ad_yukle(admin_client, tur, "1", "A01", "Örnek Firma", "Firma Açıklaması")
    j = _ad_yukle(admin_client, tur, "1", "A01", "Uyd Karşı Taraf", "Tedarikçi Ünvanı")
    assert _sor(db_path, "SELECT name FROM companies WHERE code='A01'") == [("Örnek Firma",)]
    assert "aciklama_degisti" not in j["quality"]
    _ad_yukle(admin_client, tur, "2", "B01", "Uyd Yeni Firma", "Tedarikçi Ünvanı")
    assert _sor(db_path, "SELECT name FROM companies WHERE code='B01'") == [("Uyd Yeni Firma",)]


@pytest.mark.parametrize("tur", TURLER)
def test_d3_firma_aciklamasi_baslikli_kolon_mevcut_adi_gunceller(admin_client, db_path, tur):
    _ad_yukle(admin_client, tur, "1", "A01", "Örnek Firma", "Firma Açıklaması")
    j = _ad_yukle(admin_client, tur, "1", "A01", "Yeni Örnek Firma", "Firma Açıklaması")
    assert _sor(db_path, "SELECT name FROM companies WHERE code='A01'") == [("Yeni Örnek Firma",)]
    assert j["quality"]["aciklama_degisti"]["fields"] == {"company_name": 1}


# ── D4: teklif değiştirmede tesis korunması ───────────────────────────────────────────────────────────────────────────

def _teklif_grubu(c, satirlar, tesisli):
    baslik, esleme = (_tesis_baslik("quotes"), _tesis_esleme("quotes")) if tesisli else (BASLIK["quotes"], ESLEME["quotes"])
    return _yukle(c, [_teklif_satir("D-1", "A01", urun, *([kod, ""] if tesisli else []), fiyat=fiyat)
                      for urun, fiyat, kod in satirlar], baslik, esleme, data_type="quotes", mode="replace")


def _teklif_durumu(db_path):
    return {(u, f): k for u, f, k in _sor(db_path, "SELECT p.code, q.price, t.tesis_kodu FROM quotes q "
                                                   "JOIN products p ON p.id = q.product_id "
                                                   "LEFT JOIN tesisler t ON t.id = q.tesis_id")}


def test_d4_teklif_replace_tam_eslesme_null_kalir_null_veya_iki_tesisli_grup_uydurmaz_tek_tesis_fiyat_degisiminde_korunur(
        admin_client, db_path):
    _teklif_grubu(admin_client, [("U1", "10", "01"), ("U2", "20", ""), ("U3", "30", "01"), ("U3", "31", "01"),
                                 ("U4", "40", "01"), ("U4", "41", "02"), ("U5", "50", "01"), ("U5", "51", ""),
                                 ("U6", "60", "")], tesisli=True)
    once = _teklif_durumu(db_path)
    assert once == {("U1", 10.0): "01", ("U2", 20.0): None, ("U3", 30.0): "01", ("U3", 31.0): "01", ("U4", 40.0): "01",
                    ("U4", 41.0): "02", ("U5", 50.0): "01", ("U5", 51.0): None, ("U6", 60.0): None}
    j = _teklif_grubu(admin_client, [("U1", "10", None), ("U2", "20", None), ("U3", "35", None), ("U4", "45", None),
                                     ("U5", "55", None), ("U6", "65", None), ("U7", "70", None)], tesisli=False)
    assert _teklif_durumu(db_path) == {("U1", 10.0): "01", ("U2", 20.0): None, ("U3", 35.0): "01", ("U4", 45.0): None,
                                       ("U5", 55.0): None, ("U6", 65.0): None, ("U7", 70.0): None}
    assert j["quality"]["tesis_korunamadi"]["fields"] == {"quotes": 3}      # U4, U5, U7


def test_d4_grup_tamamen_eski_null_ise_fiyat_degisse_de_tesis_korunamadi_sayaci_artmaz(admin_client, db_path):
    _teklif_grubu(admin_client, [("U1", "10", "01"), ("U2", "20", ""), ("U6", "60", "")], tesisli=True)
    j = _teklif_grubu(admin_client, [("U1", "10", None), ("U2", "20", None), ("U6", "65", None)], tesisli=False)
    assert _teklif_durumu(db_path) == {("U1", 10.0): "01", ("U2", 20.0): None, ("U6", 65.0): None}
    assert "tesis_korunamadi" not in j["quality"]


# ── D5: boş kolon ve boş firma ────────────────────────────────────────────────────────────────────────────────────────

D5_DURUM = [(tur, mode, bos) for tur in TURLER for mode in ("merge", "replace") for bos in ("", "-")]


def _d5_kur(c, tur):
    _tesisli_yukle(c, tur, [("A", "A01", "U1", "01", ""), ("B", "B01", "U1", "05", "")])


@pytest.mark.parametrize("tur,mode,bos", D5_DURUM)
def test_d5_bir_firma_tumu_bos_tesisi_korunur_uyari_digeri_dosyadan(admin_client, db_path, tur, mode, bos):
    _d5_kur(admin_client, tur)
    j = _tesisli_yukle(admin_client, tur, [("A", "A01", "U1", "02", ""), ("B", "B01", "U1", bos, "")], mode=mode)
    assert _sor(db_path, KALEM_DURUMU[tur]) == [("A01", "U1", "02"), ("B01", "U1", "05")]
    assert j["quality"]["tesis_firma_bos"]["fields"] == {"tesis_kodu": 1}
    assert "B01" in str(j["quality"]["tesis_firma_bos"]) and "A01" not in str(j["quality"]["tesis_firma_bos"])


@pytest.mark.parametrize("tur,mode,bos", D5_DURUM)
def test_d5_dosyanin_tumu_bos_tesis_korunur_kolon_uyarisi(admin_client, db_path, tur, mode, bos):
    _d5_kur(admin_client, tur)
    j = _tesisli_yukle(admin_client, tur, [("A", "A01", "U1", bos, ""), ("B", "B01", "U1", bos, "")], mode=mode)
    assert _sor(db_path, KALEM_DURUMU[tur]) == [("A01", "U1", "01"), ("B01", "U1", "05")]
    assert "tesis_kolonu_bos" in j["quality"]
    assert "tesis_firma_bos" not in j["quality"]


@pytest.mark.parametrize("tur,mode,bos", D5_DURUM)
def test_d5_karisik_firmada_dosya_esastir_bos_hucre_null_firma_uyarisi_yok(admin_client, db_path, tur, mode, bos):
    _tesisli_yukle(admin_client, tur, [("B", "B01", "U1", "05", ""), ("B", "B01", "U2", "05", "")])
    j = _tesisli_yukle(admin_client, tur, [("B", "B01", "U1", bos, ""), ("B", "B01", "U2", "06", "")], mode=mode)
    assert _sor(db_path, KALEM_DURUMU[tur]) == [("B01", "U1", None), ("B01", "U2", "06")]
    assert "tesis_firma_bos" not in j["quality"]


def test_d5_karisik_dosyada_noktalama_kod_gecersiz_sayilir_tesis_acmaz(admin_client, db_path):
    j = _tesisli_yukle(admin_client, "orders", [("A", "A01", "U1", "01", ""), ("B", "A01", "U2", "--", "")])
    assert _sor(db_path, KALEM_DURUMU["orders"]) == [("A01", "U1", "01"), ("A01", "U2", None)]
    assert j["quality"]["tesis_kodu_gecersiz"]["fields"] == {"tesis_kodu": 1}
    assert "tesis_kolonu_bos" not in j["quality"]


@pytest.mark.parametrize("tur", TURLER)
@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_d5_yeni_firma_tumu_bos_firma_uyarisi_yok_hucre_uyarisi_var(admin_client, db_path, tur, mode):
    _tesisli_yukle(admin_client, tur, [("A", "A01", "U1", "01", "")])
    j = _tesisli_yukle(admin_client, tur, [("A", "A01", "U1", "02", ""), ("C", "C01", "U1", "", "")], mode=mode)
    assert _sor(db_path, KALEM_DURUMU[tur]) == [("A01", "U1", "02"), ("C01", "U1", None)]
    assert "tesis_firma_bos" not in j["quality"]
    assert "tesis_kodu_bos" in j["quality"]


# ── D6: yedekten dönüş ────────────────────────────────────────────────────────────────────────────────────────────────

def _yedek(c):
    r = c.post("/api/settings/backups")
    assert r.status_code == 200, r.text[:500]
    return r.json()["name"]


def _don(c, ad):
    r = c.post(f"/api/settings/backups/{ad}/restore")
    assert r.status_code == 200, r.text[:500]
    assert c.get("/api/auth/me").status_code == 200


def _goc_oncesine_cevir(yol):
    c = sqlite3.connect(yol)
    try:
        c.executescript("DROP TABLE access_profile_tesisler; DROP TABLE access_profile_tesis_firmalari;"
                        "DROP TABLE tesisler; DROP INDEX idx_items_tesis; DROP INDEX idx_po_tesis;"
                        "DROP INDEX idx_req_tesis; DROP INDEX idx_q_tesis;"
                        "DELETE FROM settings WHERE key='tesis_boyutu';"
                        "ALTER TABLE access_profiles DROP COLUMN tum_tesisler;")
        for tablo, sutun, _ in database.TESIS_SUTUNLARI:
            c.execute(f"ALTER TABLE {tablo} DROP COLUMN {sutun}")
        c.commit()
    finally:
        c.close()


def test_d6_yedekten_donus_sonradan_acilan_firmanin_izni_duser_profil_ve_eski_izin_kalir(admin_client, db_path):
    _tesisli_yukle(admin_client, "orders", [("1", "A01", "U1", "01", "Örnek A")])
    ta, fa = _tesis_id(db_path, "A01", "1"), _firma_id(db_path, "A01")
    pid = _profil(db_path, tesisler=[ta], kapsam=[fa])
    ad = _yedek(admin_client)
    _tesisli_yukle(admin_client, "orders", [("2", "Z01", "U1", "01", "Örnek Z")])
    tz, fz = _tesis_id(db_path, "Z01", "1"), _firma_id(db_path, "Z01")
    _yaz(db_path, "INSERT INTO access_profile_tesisler(profile_id, tesis_id) VALUES(?, ?)", pid, tz)
    _yaz(db_path, "INSERT INTO access_profile_tesis_firmalari(profile_id, company_id) VALUES(?, ?)", pid, fz)
    _don(admin_client, ad)
    assert _sor(db_path, "SELECT code FROM companies") == [("A01",)]
    assert _sor(db_path, "SELECT id FROM access_profiles WHERE id=?", pid) == [(pid,)]
    assert _sor(db_path, "SELECT profile_id, tesis_id FROM access_profile_tesisler") == [(pid, ta)]
    assert _sor(db_path, "SELECT profile_id, company_id FROM access_profile_tesis_firmalari") == [(pid, fa)]
    assert _yetim(db_path) == YETIM_YOK


def test_d6_goc_oncesi_yedekten_donus_500_vermez_profil_kalir_kopuk_izin_temizlenir(admin_client, db_path):
    _tesisli_yukle(admin_client, "orders", [("1", "A01", "U1", "01", "Örnek A")])
    ta, fa = _tesis_id(db_path, "A01", "1"), _firma_id(db_path, "A01")
    pid = _profil(db_path, tesisler=[ta], kapsam=[fa])
    ad = _yedek(admin_client)
    _goc_oncesine_cevir(backup.resolve_backup(ad))
    _don(admin_client, ad)
    assert _sor(db_path, "SELECT id FROM access_profiles WHERE id=?", pid) == [(pid,)]
    assert _tek(db_path, "SELECT COUNT(*) FROM access_profile_tesisler") == 0
    assert _tek(db_path, "SELECT COUNT(*) FROM order_items") == 1
    assert _tek(db_path, "SELECT COUNT(*) FROM order_items WHERE tesis_id IS NOT NULL") == 0
    assert _yetim(db_path) == YETIM_YOK


def test_d6_tesisi_olmayan_yedekten_donus_500_vermez_profil_kalir_kopuk_izin_temizlenir(admin_client, db_path):
    _yukle(admin_client, [_s("S-1", "A01", "U1")], SIPARIS_BASLIK, SIPARIS_ESLEME)
    ad = _yedek(admin_client)
    _tesisli_yukle(admin_client, "orders", [("2", "A01", "U1", "01", "Örnek A")])
    pid = _profil(db_path, tesisler=[_tesis_id(db_path, "A01", "1")])
    _don(admin_client, ad)
    assert _sor(db_path, "SELECT id FROM access_profiles WHERE id=?", pid) == [(pid,)]
    assert _tek(db_path, "SELECT COUNT(*) FROM tesisler") == 0
    assert _tek(db_path, "SELECT COUNT(*) FROM access_profile_tesisler") == 0
    assert _yetim(db_path) == YETIM_YOK


def test_d6_yedekte_ayni_kimlik_baska_tesisi_gosterirse_izin_duser_digeri_kalir(admin_client, db_path):
    _tesisli_yukle(admin_client, "orders", [("1", "A01", "U1", "01", "Örnek A"), ("2", "A01", "U2", "02", "İkinci")])
    t1, t2 = _tesis_id(db_path, "A01", "1"), _tesis_id(db_path, "A01", "2")
    pid = _profil(db_path, tesisler=[t1, t2])
    ad = _yedek(admin_client)
    _yaz(db_path, "UPDATE tesisler SET tesis_anahtari='99', tesis_kodu='99' WHERE id=?", t2)
    _don(admin_client, ad)
    assert _sor(db_path, "SELECT profile_id, tesis_id FROM access_profile_tesisler") == [(pid, t1)]
    assert _sor(db_path, "SELECT id FROM access_profiles WHERE id=?", pid) == [(pid,)]
