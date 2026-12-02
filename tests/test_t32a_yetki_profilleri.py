"""Tur 32-A — yetki profilleri (Mesaj 22 sunucu yarısı). Yüzey: kimlik/yetki + şema → kırmızı-önce, atlama yok.

Kapsar: göç (eski şema → profil; kullanıcı × firma × kural × ekran etkin yetki EŞİTLİĞİ, yedek, SAVEPOINT, idempotans) ·
ekran-uç eşleme detektörü (anahtarsız uç kırmızı) · ekran 403 / kapsam-dışı 404 ayrımı · sipariş tipi kapsamı PROFİL
yolundan (firma-yetki detektörünün gezgini; hiçbir uç atlanmaz) · yönetim uçları 401/403/2xx · önizleme salt-okunur ·
son yönetici · profil silme · yerleşik koruması · kapsam sürümü · Ekip kişi anahtarı · /me (S1, S2) · evrensellik.
Tüm veriler uydurma (test_firma_yetki_detektor tohumu)."""
import os
import re
import sqlite3

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from app import yetki_profili as YP
from tests import test_firma_yetki_detektor as D

SIFRE, YENI = "Gecici-1234", "Profil-Kul-2026"
VERI_TUM = sorted(YP.IZLEYICI_EKRANLARI)


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _istemci(ad, sifre=SIFRE, yeni=YENI):
    from app.main import app
    c = TestClient(app)
    D._giris(c, ad, sifre, yeni)
    return c


def _kullanici(admin, ad, profil_id=None):
    govde = {"username": ad, "password": SIFRE, "role": "viewer"}
    if profil_id is not None:
        govde["profile_id"] = profil_id
    r = admin.post("/api/auth/users", json=govde)
    assert r.status_code == 200, r.text
    return next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == ad)


def _profil(admin, ad, firmalar=None, kurallar=(), ekranlar=VERI_TUM):
    r = admin.post("/api/auth/profiller", json={
        "ad": ad, "tum_firmalar": firmalar is None, "firmalar": firmalar or [], "kurallar": list(kurallar),
        "ekranlar": list(ekranlar)})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _yerlesik(admin, tur):
    return next(p["id"] for p in admin.get("/api/auth/profiller").json()["profiller"]
                if p["yerlesik"] == tur)


# ═══ 1. GÖÇ — eski şema → profil, etkin yetki önce = sonra ═════════════════════════════════════════════════════════

def _eski_sema(db_path, monkeypatch):
    """32-A öncesi veritabanı: göç ve varsayılan yönetici kapalı init_db (eski _migrate'in BİREBİR çıktısı)."""
    from app import database
    with monkeypatch.context() as m:
        m.setattr(YP, "goc_t32a", lambda conn: 0)
        m.setattr(database, "_ensure_default_admin", lambda: None)
        database.init_db()
    c = sqlite3.connect(db_path)
    assert "profile_id" not in {r[1] for r in c.execute("PRAGMA table_info(users)")}
    assert not c.execute("SELECT name FROM sqlite_master WHERE name='access_profiles'").fetchone()
    return c


# (ad, rol, all_companies, firmalar, kurallar, aktif)
SENARYO = [
    ("y1", "admin", 1, [], {}, 1),
    ("y2", "admin", 0, [2], {"evrak_tipi": ["PO001"]}, 1),          # yöneticide eski kural etkisizdi
    ("i_tum", "viewer", 1, [], {}, 1),
    ("i_hic", "viewer", 0, [], {}, 1),                               # yeni izleyici: hiçbir firma
    ("i_a", "viewer", 0, [1], {}, 1),
    ("i_ab_kural", "viewer", 0, [1, 2], {"evrak_tipi": ["PO001", "PO003"], "talep_eden": ["Ali"]}, 1),
    ("i_tum_kural", "viewer", 1, [], {"evrak_tipi": ["PO002"]}, 1),
    ("i_pasif", "viewer", 0, [3], {}, 0),
    ("i_bilinmeyen", "patron", 1, [], {}, 1),                        # bilinmeyen rol izleyici gibi
    ("i_silinen_firma", "viewer", 0, [99], {}, 1),                   # var olmayan firma satırı sayılmaz
]


def _eski_etkin(c, uid, kisi_roller):
    """ESKİ kod (auth.izinli_firmalar / sutun_kurallari / RequireAdmin menüsü / ekip.kisi_izni) — birebir kopya."""
    from app.database import sutun_kurallari_normalle
    rol, tum = c.execute("SELECT role, all_companies FROM users WHERE id=?", (uid,)).fetchone()
    if rol == "admin":
        firmalar, kural = None, ()
    else:
        firmalar = None if tum else frozenset(r[0] for r in c.execute(
            "SELECT uc.company_id FROM user_companies uc JOIN companies co ON co.id = uc.company_id "
            "WHERE uc.user_id=?", (uid,)))
        k = {}
        for f, v in c.execute("SELECT field, value FROM user_field_rules WHERE user_id=?", (uid,)):
            k.setdefault(f, []).append(v)
        kural = sutun_kurallari_normalle(k.items())
    ekran = set(YP.TUM_ANAHTARLAR) if rol == "admin" else set(YP.IZLEYICI_EKRANLARI)
    if rol not in kisi_roller:
        ekran.discard("ekip.kisi")
    elif rol == "viewer":
        ekran.add("ekip.kisi")
    return firmalar, kural, frozenset(ekran), rol == "admin"


@pytest.mark.parametrize("kisi_roller", [["admin"], ["admin", "viewer"]])
def test_goc_etkin_yetki_once_sonra_birebir(db_path, monkeypatch, kisi_roller):
    import json
    from app import database
    from app.services import backup
    c = _eski_sema(db_path, monkeypatch)
    c.executescript("""INSERT INTO companies(id, code, name) VALUES (1,'A01','Firma A'),(2,'B02','Firma B'),
                       (3,'C03','Firma C');
                       INSERT INTO purchase_orders(order_no, company_id, order_type) VALUES ('S1', 1, 'PO001');""")
    c.execute("INSERT INTO settings(key, value) VALUES('ekip_ayar', ?)",
              (json.dumps({"kisi_izinli_roller": kisi_roller, "az_veri_esik": 3}),))
    for ad, rol, tum, firmalar, kural, aktif in SENARYO:
        uid = c.execute("INSERT INTO users(username, password_hash, salt, role, all_companies, is_active) "
                        "VALUES(?,?,?,?,?,?)", (ad, "h", "s", rol, tum, aktif)).lastrowid
        c.executemany("INSERT INTO user_companies(user_id, company_id) VALUES(?,?)", [(uid, f) for f in firmalar])
        c.executemany("INSERT INTO user_field_rules(user_id, field, value) VALUES(?,?,?)",
                      [(uid, f, v) for f, d in kural.items() for v in d])
    c.commit()
    once = {ad: _eski_etkin(c, uid, kisi_roller) for uid, ad in c.execute("SELECT id, username FROM users")}
    c.close()
    sayi_once = len(backup.list_backups())

    database.init_db()                                                      # GÖÇ

    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    sonra = {}
    for uid, ad in c.execute("SELECT id, username FROM users").fetchall():
        e = YP.kullanici_etkin(c, uid)
        sonra[ad] = (e.firmalar, e.kurallar, e.acik, e.yonetici)
    assert sonra == once                                                    # kullanıcı × firma × kural × ekran
    assert c.execute("SELECT COUNT(*) FROM users WHERE profile_id IS NULL").fetchone()[0] == 0
    # admin → Yönetici, kuralsız + tüm firmalı izleyici → İzleyici, diğerleri kendine özel profil
    tur = {r["username"]: r["builtin"] for r in c.execute(
        "SELECT u.username, p.builtin FROM users u JOIN access_profiles p ON p.id = u.profile_id")}
    assert tur["y1"] == tur["y2"] == "yonetici" and tur["i_tum"] == "izleyici"
    # bilinmeyen rol: kişi izni rol adıyla verilirdi → İzleyici kişiye açıksa kişisiz özel profil (genişlemez)
    assert tur["i_bilinmeyen"] == ("ozel" if "viewer" in kisi_roller else "izleyici")
    assert {tur[a] for a in ("i_hic", "i_a", "i_ab_kural", "i_tum_kural", "i_pasif", "i_silinen_firma")} == {"ozel"}
    assert len(backup.list_backups()) == sayi_once + 1
    assert any(b["reason"] == "goc-t32a" for b in backup.list_backups())
    profiller = c.execute("SELECT COUNT(*) FROM access_profiles").fetchone()[0]
    c.close()

    database.init_db()                                                      # idempotans
    database.init_db()
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM access_profiles").fetchone()[0] == profiller
    assert len(backup.list_backups()) == sayi_once + 1                      # ikinci yedek yok
    # eski tablolar KALIR (yalnız göçte okunur)
    assert c.execute("SELECT COUNT(*) FROM user_companies").fetchone()[0] > 0
    c.close()


def test_goc_hata_verirse_hicbir_kullanici_yarim_gocmez(db_path, monkeypatch):
    from app import database
    c = _eski_sema(db_path, monkeypatch)
    c.execute("INSERT INTO companies(id, code, name) VALUES (1,'A01','Firma A')")
    for ad in ("g1", "g2", "g3"):
        uid = c.execute("INSERT INTO users(username, password_hash, salt, role, all_companies) "
                        "VALUES(?,?,?,'viewer',0)", (ad, "h", "s")).lastrowid
        c.execute("INSERT INTO user_companies(user_id, company_id) VALUES(?,1)", (uid,))
    c.commit()
    c.close()
    gercek = YP._ata
    sayac = {"n": 0}

    def bozuk(conn, uid):
        sayac["n"] += 1
        if sayac["n"] == 2:
            raise RuntimeError("göç ortasında hata")
        return gercek(conn, uid)
    monkeypatch.setattr(YP, "_ata", bozuk)
    with pytest.raises(RuntimeError):
        database.init_db()
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM users WHERE profile_id IS NOT NULL").fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM access_profiles WHERE builtin='ozel'").fetchone()[0] == 0
    c.close()
    monkeypatch.setattr(YP, "_ata", gercek)
    database.init_db()
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM users WHERE profile_id IS NULL").fetchone()[0] == 0
    c.close()


def test_init_db_sonrasi_ham_eklenen_kullanici_istekte_goc_eder(admin_client, db_path):
    """profile_id NULL = göç öncesi kayıt: ilk istekte aynı kuralla profil alır (eski firma kümesi korunur)."""
    D._seed(db_path)
    from app.auth import hash_password
    salt, h = hash_password(SIFRE)
    c = sqlite3.connect(db_path)
    uid = c.execute("INSERT INTO users(username, password_hash, salt, role, all_companies) VALUES('ham',?,?,"
                    "'viewer',0)", (h, salt)).lastrowid
    c.execute("INSERT INTO user_companies(user_id, company_id) VALUES(?,?)", (uid, D.A))
    c.commit()
    c.close()
    iz = _istemci("ham")
    assert iz.get("/api/analytics/kpis", params={"company_id": D.B}).status_code == 403
    assert iz.get("/api/analytics/kpis", params={"company_id": D.A}).status_code == 200


# ═══ 2. EKRAN–UÇ EŞLEME DETEKTÖRÜ ═══════════════════════════════════════════════════════════════════════════════════

def _eslemesiz(app):
    """Her /api rotası (her yöntem) ESLEME'de; fazlalık yok; YONETICI → require_admin; ekran koşullu → ekran_kapisi."""
    from app.auth import ekran_kapisi, require_admin
    hatalar, gorulen = [], set()
    for r in app.routes:
        if not isinstance(r, APIRoute) or not r.path.startswith("/api/"):
            continue
        zincir = D._bagimliliklar(r.dependant)
        for m in r.methods:
            k = f"{m} {r.path}"
            gorulen.add(k)
            d = YP.ESLEME.get(k)
            if d is None:
                hatalar.append(f"anahtarsız uç: {k}")
            elif d == YP.YONETICI and require_admin not in zincir:
                hatalar.append(f"YONETICI ama require_admin yok: {k}")
            elif d not in (YP.ORTAK, YP.YONETICI):
                if ekran_kapisi not in zincir:
                    hatalar.append(f"ekran koşullu ama ekran_kapisi yok: {k}")
                bilinmeyen = {x for g in d for x in g} - set(YP.TUM_ANAHTARLAR)
                if bilinmeyen:
                    hatalar.append(f"bilinmeyen anahtar {bilinmeyen}: {k}")
    return hatalar, gorulen


def test_detektor_her_api_ucu_bir_ekran_anahtarina_bagli():
    from app.main import app
    hatalar, gorulen = _eslemesiz(app)
    assert hatalar == []
    assert set(YP.ESLEME) - gorulen == set(), "eşlemede artık olmayan uç"


def test_detektor_anahtarsiz_ucu_yakalar(monkeypatch):
    from app.main import app
    k = "GET /api/orders/"
    monkeypatch.delitem(YP.ESLEME, k)
    hatalar, _ = _eslemesiz(app)
    assert f"anahtarsız uç: {k}" in hatalar


def test_eslemesiz_uc_calisma_aninda_kapali(admin_client, monkeypatch):
    """Fail-closed: eşlemede olmayan uç (yönetici dahil) 403 ekran_kapali."""
    monkeypatch.delitem(YP.ESLEME, "GET /api/analytics/kpis")
    r = admin_client.get("/api/analytics/kpis")
    assert r.status_code == 403 and r.json()["ekran_kapali"] is True


def test_katalog_13_ekran_ve_ozel_anahtarlar(admin_client):
    # Tur 36-E: 13. ekran Yönetici Göstergeleri (Yönetici kataloğunda; kapalı profilin kataloğunda yok — test_t36e)
    k = admin_client.get("/api/auth/ekranlar").json()
    assert [e["anahtar"] for e in k["ekranlar"]] == list(YP.EKRAN_ANAHTARLARI) and k["ekran_toplam"] == 16   # Tur 47-L: + Açık siparişler · 47-O: + Talepler · 53-P6: + Tanımlar
    # Tur 53-P6 (S1=B): İçeri aktar verilebilir (tam kapsamlı rolde) — yalnız Ayarlar yönetici kilitli
    assert {e["anahtar"] for e in k["ekranlar"] if e["yalniz_yonetici"]} == {"ayarlar"}
    assert {o["anahtar"]: o["bagli_ekran"] for o in k["ozel_anahtarlar"]} == {"ekip.kisi": "ekip", "export.excel": None,
                                                                         # Tur 50-C: rapor yazma izinleri (Diğer)
                                                                         "rapor.paylas": None, "rapor.zamanla": None,
                                                                         "rapor.kur": None,
                                                                         # Tur 53-P5: satınalmacı adı anahtarı (Diğer)
                                                                         "kisi.satinalmaci_adi": None}


# ═══ 3. EKRAN 403 · KAPSAM-DIŞI 404 · /me ═══════════════════════════════════════════════════════════════════════════

def test_kapali_ekran_403_kapsam_disi_kayit_404_ayrimli(admin_client, db_path):
    D._seed(db_path)
    # Tur 53-P6: satınalmacı adı kapalı rolde Ekip satınalmacı rolü 403 — bu testin niyeti ad görünür profil
    yalniz_ekip = _profil(admin_client, "Yalniz ekip", [D.A], ekranlar=["ekip", "kisi.satinalmaci_adi"])
    _kullanici(admin_client, "ekipci", yalniz_ekip)
    iz = _istemci("ekipci")
    r = iz.get("/api/orders/")
    assert r.status_code == 403 and r.json()["ekran_kapali"] is True and "siparisler" in r.json()["gereken_ekranlar"]
    assert iz.get("/api/ekip/ozet", params={"rol": "satinalmaci"}).status_code == 200
    assert iz.get(f"/api/icgoru/siparis/{D.PO_A1}").status_code == 200       # çekmece: herhangi veri ekranı
    assert iz.get("/api/export/orders.xlsx").status_code == 403              # ekran + Excel ikisi de kapalı
    me = iz.get("/api/auth/me").json()
    assert me["ekranlar"] == ["ekip"] and me["ozel_anahtarlar"] == ["kisi.satinalmaci_adi"]   # 53-P6: ad anahtarı açık verildi
    # Siparişler açık, firma A: B siparişi 404 (kapsam dışı), ekran kapısı değil
    sip = _profil(admin_client, "Siparis A", [D.A], ekranlar=["siparisler"])
    _kullanici(admin_client, "sipci", sip)
    iz2 = _istemci("sipci")
    assert iz2.get("/api/orders/").status_code == 200
    r = iz2.get(f"/api/orders/{D.PO_B}")
    assert r.status_code == 404 and "ekran_kapali" not in r.json()
    assert iz2.get("/api/export/orders.xlsx").status_code == 403             # Excel'e aktarma kapalı
    assert iz2.get("/api/export/orders.xlsx").json()["gereken_ekranlar"] == ["export.excel", "siparisler"]


def test_me_kapsam_s1_s2_ve_yonetici_adlari(admin_client, db_path):
    D._seed(db_path)
    _kullanici(admin_client, "izci", _yerlesik(admin_client, "izleyici"))
    me = _istemci("izci").get("/api/auth/me").json()
    assert me["kapsam_kisitli"] is False and me["kapsam"]["tum_firmalar"] is True       # S1: çip gizli
    assert me["profil"]["ad"] == YP.IZLEYICI_ADI and me["profil"]["tur"] == "yerlesik"
    assert "ayarlar" not in me["ekranlar"] and "iceri_aktar" not in me["ekranlar"]
    assert me["yonetici_adlari"] == ["admin"] and me["onizleme"] is None                  # S2: yalnız ad
    assert "onizleme_profil_id" not in me and not any("mail" in k for k in me)
    pid = _profil(admin_client, "Tip A", [D.A], [{"field": "evrak_tipi", "values": ["PO001"]}])
    _kullanici(admin_client, "tipci", pid)
    me = _istemci("tipci").get("/api/auth/me").json()
    assert me["kapsam_kisitli"] is True and me["kapsam"]["siparis_tipleri"] == ["PO001"]
    assert me["kapsam"]["firmalar"] == [{"id": D.A, "ad": "Firma A"}] and me["kapsam"]["ek_kurallar"] == []


def test_kapsam_degisince_bir_sonraki_istekte_gecerli_oturum_kapanmaz(admin_client, db_path):
    D._seed(db_path)
    pid = _profil(admin_client, "Degisen", [D.A])
    _kullanici(admin_client, "degisen", pid)
    iz = _istemci("degisen")
    s1 = iz.get("/api/auth/me").json()["kapsam_surumu"]
    assert iz.get("/api/analytics/kpis").json()["order_count"] == 2
    r = admin_client.put(f"/api/auth/profiller/{pid}", json={
        "ad": "Degisen", "tum_firmalar": False, "firmalar": [D.A], "ekranlar": VERI_TUM,
        "kurallar": [{"field": "evrak_tipi", "values": ["YOK-TIP"]}]})
    assert r.status_code == 200, r.text
    me = iz.get("/api/auth/me")
    assert me.status_code == 200 and me.json()["kapsam_surumu"] != s1                      # oturum kapanmadı
    assert iz.get("/api/analytics/kpis").json()["order_count"] == 0


# ═══ 4. SİPARİŞ TİPİ KAPSAMI — PROFİL YOLUNDAN firma-yetki detektörü ═══════════════════════════════════════════════

def _profil_izleyici(admin, db_path, ad, firmalar, kurallar):
    D._seed_sutun(db_path)
    pid = _profil(admin, f"P-{ad}", firmalar, kurallar)
    _kullanici(admin, ad, pid)
    c = _istemci(ad)
    D._listeleri_kur(admin, c)
    return c


def _hazir_rapor_kapali(path, deger, acik) -> bool:
    """Mesaj 28: hazır rapor ucu Raporlar ekranıyla açılır ama raporun KAYNAK ekranları / izni (Yönetici, ekip.kisi)
    profilde yoksa o rapor kapalıdır (yetki = yokluk) — bu profil için beklenen 403, detektör atlaması değil."""
    if not path.startswith("/api/raporlar/hazir/"):
        return False
    from app.services.hazir_raporlar import RAPOR, gorunur
    return not gorunur(RAPOR[deger], acik)


def _ekran_kapali_yok(izleyici, yol):
    """Detektör hiçbir ucu atlamaz: tam veri ekranlı profilde, yalnız-yönetici ekranı (Ayarlar / İçeri aktar)
    gerektirmeyen HİÇBİR uç ekran kapısına takılmaz (takılsaydı sızıntı denetimi o ucu körlemesine geçerdi)."""
    acik = frozenset(VERI_TUM)
    kapali = [url for p, _y, url, q, r, _b, _v in D._gez(izleyici, yol)
              if YP.kosul_saglanir(YP.ESLEME[f"GET {p}"], acik) and not _hazir_rapor_kapali(p, _v, acik)
              and r.status_code == 403 and "json" in (r.headers.get("content-type") or "")
              and r.json().get("ekran_kapali")]
    assert kapali == []


def test_detektor_profil_firma_a_ve_siparis_tipi_hicbir_uc_sizdirmaz(admin_client, db_path):
    iz = _profil_izleyici(admin_client, db_path, "tip_a", [D.A], [{"field": "evrak_tipi", "values": ["PO001"]}])
    D._detektor_gez_ve_denetle(iz, D._yol_sutun_firma_a)
    _ekran_kapali_yok(iz, D._yol_sutun_firma_a)


def test_detektor_profil_tum_firma_yalniz_siparis_tipi_hicbir_uc_sizdirmaz(admin_client, db_path):
    """Firma kısıtı YOK, yalnız sipariş tipi (firma kısıtsız gölge görünüm yolu): B'nin tüm siparişleri tip dışı
    (PO001 olanı tohumdan sonra başka tipe çekilir) → B'ye ve A'nın tip dışı/boş tipli siparişine ait HİÇBİR değer ve
    777777 tutarı sızmaz; B firmasının adı meşru görünür (firma yetkisi var)."""
    iz = _profil_izleyici(admin_client, db_path, "tip_tum", None, [{"field": "evrak_tipi", "values": ["PO001"]}])
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET order_type='PO009' WHERE id=?", (D.PO_B_ORTAK,))
    c.commit()
    c.close()
    # Tur 49-Y2 (karar C): yalnız sipariş tipi kuralı teklif/talebe girmez → B'nin teklifi VE talebi (tüm firma yetkisi)
    # meşru görünür; işaretsizleştirilir, talep çekmecesi 2 de kapsamda
    D.b_teklif_isaretsiz(db_path, talep=True)

    def yol(ad):
        return ([1, 2], []) if ad == "req_id" else D._yol_sutun_tum_firma(ad)
    D._detektor_gez_ve_denetle(iz, yol, D.ISARETLER_TUM_FIRMA)


def test_siparis_tipi_toplamlar_yalniz_kapsam_ici(admin_client, db_path):
    iz = _profil_izleyici(admin_client, db_path, "tip_top", [D.A], [{"field": "evrak_tipi", "values": ["PO001"]}])
    k = iz.get("/api/analytics/kpis").json()
    assert k["order_count"] == 2 and k["total_spend"] == 1500


# ═══ 5. YÖNETİM UÇLARI — 401 / 403 / 2xx ═══════════════════════════════════════════════════════════════════════════

YONETIM = [("get", "/api/auth/profiller", None), ("get", "/api/auth/profiller/{pid}", None),
           ("post", "/api/auth/profiller", {"ad": "x", "tum_firmalar": True, "firmalar": [], "kurallar": [],
                                            "ekranlar": []}),
           ("put", "/api/auth/profiller/{pid}", {"ad": "y", "tum_firmalar": True, "firmalar": [], "kurallar": [],
                                                 "ekranlar": []}),
           ("post", "/api/auth/profiller/{pid}/kopyala", {}), ("delete", "/api/auth/profiller/{pid}", None),
           ("post", "/api/auth/profiller/kapsam-onizleme", {"tum_firmalar": True, "firmalar": [], "kurallar": []}),
           ("put", "/api/auth/users/{uid}/profil", {"profile_id": 1}),
           ("post", "/api/auth/users/{uid}/ozel-kapsam/profil-yap", {"ad": "z"}),
           ("post", "/api/auth/profil-onizle", {"profile_id": 1})]


def _cagir(c, m, yol, govde):
    kw = {"json": govde} if govde is not None else {}
    return getattr(c, m)(yol, **kw) if m != "delete" else c.delete(yol)


def test_yonetim_uclari_girissiz_401_izleyici_ozel_403(admin_client, db_path):
    D._seed(db_path)
    pid = _profil(admin_client, "Hedef", [D.A])
    uid = _kullanici(admin_client, "ozelci")                 # profil verilmedi → kendine özel (firmasız)
    _kullanici(admin_client, "izci2", _yerlesik(admin_client, "izleyici"))
    from app.main import app
    girissiz, iz, oz = TestClient(app), _istemci("izci2"), _istemci("ozelci")
    for m, yol, govde in YONETIM:
        y = yol.replace("{pid}", str(pid)).replace("{uid}", str(uid))
        assert _cagir(girissiz, m, y, govde).status_code == 401, y
        assert _cagir(iz, m, y, govde).status_code == 403, y
        assert _cagir(oz, m, y, govde).status_code == 403, y
    assert girissiz.get("/api/auth/ekranlar").status_code == 401


def test_yonetici_profil_yasam_dongusu_ve_denetim(admin_client, db_path):
    D._seed(db_path)
    pid = _profil(admin_client, "Yasam", [D.A], [{"field": "evrak_tipi", "values": ["PO001"]}])
    liste = {p["id"]: p for p in admin_client.get("/api/auth/profiller").json()["profiller"]}
    p = liste[pid]
    assert p["ekran_sayisi"] == 12 and p["ekran_toplam"] == 15 and p["kullanici_sayisi"] == 0   # 53-P6: + Tanımlar
    assert p["siparis_tipleri"] == ["PO001"] and p["firmalar"] == [{"id": D.A, "ad": "Firma A"}]
    assert admin_client.post("/api/auth/profiller", json=dict(
        ad="Yasam", tum_firmalar=True, firmalar=[], kurallar=[], ekranlar=[])).status_code == 409     # ad tekil
    kopya = admin_client.post(f"/api/auth/profiller/{pid}/kopyala", json={}).json()
    assert kopya["ad"] == "Yasam kopyası" and kopya["siparis_tipleri"] == ["PO001"]
    uid = _kullanici(admin_client, "yasamci", pid)
    r = admin_client.delete(f"/api/auth/profiller/{pid}")
    assert r.status_code == 409 and r.json()["kullanicilar"] == ["yasamci"]                          # kullanımda
    assert admin_client.put(f"/api/auth/users/{uid}/profil", json={"profile_id": kopya["id"]}).status_code == 200
    assert admin_client.delete(f"/api/auth/profiller/{pid}").status_code == 200
    c = sqlite3.connect(db_path)
    eylemler = {r[0] for r in c.execute("SELECT action FROM audit_log WHERE ok=1")}
    c.close()
    assert {"profil_olustur", "profil_kopyala", "kullanici_profil", "profil_sil"} <= eylemler


def test_yerlesik_duzenlenmez_silinmez_kopyalanir(admin_client, db_path):
    yon, izl = _yerlesik(admin_client, "yonetici"), _yerlesik(admin_client, "izleyici")
    govde = {"ad": "X", "tum_firmalar": True, "firmalar": [], "kurallar": [], "ekranlar": []}
    for p in (yon, izl):
        assert admin_client.put(f"/api/auth/profiller/{p}", json=govde).status_code == 403
        assert admin_client.delete(f"/api/auth/profiller/{p}").status_code == 403
    k = admin_client.post(f"/api/auth/profiller/{yon}/kopyala", json={"ad": "Yonetici kopya"}).json()
    assert k["yonetici"] is False and "ayarlar" not in k["ekranlar"] and k["duzenlenebilir"] is True


@pytest.mark.parametrize("ekranlar,beklenen", [(["ayarlar"], 400), (["iceri_aktar"], 400), (["ekip.kisi"], 400),
                                               (["yok"], 400), (["ekip", "ekip.kisi"], 200)])
def test_ekran_dogrulama(admin_client, ekranlar, beklenen):
    r = admin_client.post("/api/auth/profiller", json={"ad": f"E{len(ekranlar)}{ekranlar[0]}", "tum_firmalar": True,
                                                       "firmalar": [], "kurallar": [], "ekranlar": ekranlar})
    assert r.status_code == beklenen, r.text


@pytest.mark.parametrize("eksik", ["ad", "tum_firmalar", "firmalar", "kurallar", "ekranlar"])
def test_kismi_govde_kapsami_silmez(admin_client, eksik):
    govde = {"ad": "K", "tum_firmalar": True, "firmalar": [], "kurallar": [], "ekranlar": []}
    govde.pop(eksik)
    assert admin_client.post("/api/auth/profiller", json=govde).status_code == 400


# ═══ 6. SON YÖNETİCİ ════════════════════════════════════════════════════════════════════════════════════════════════

def test_son_yonetici_yonetici_profilinden_cikarilamaz(admin_client, db_path):
    izl, yon = _yerlesik(admin_client, "izleyici"), _yerlesik(admin_client, "yonetici")
    me = admin_client.get("/api/auth/me").json()
    r = admin_client.put(f"/api/auth/users/{me['id']}/profil", json={"profile_id": izl})
    assert r.status_code == 409
    uid2 = _kullanici(admin_client, "yon2", yon)
    assert admin_client.put(f"/api/auth/users/{me['id']}/profil", json={"profile_id": izl}).status_code == 400
    r = admin_client.put(f"/api/auth/users/{uid2}/profil", json={"profile_id": izl})
    assert r.status_code == 200 and r.json()["role"] == "viewer"
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT role FROM users WHERE id=?", (uid2,)).fetchone()[0] == "viewer"
    c.close()


# ═══ 7. ÖNİZLEME — salt okunur ══════════════════════════════════════════════════════════════════════════════════════

def test_onizleme_salt_okunur_kapsam_ve_cikis(admin_client, db_path):
    D._seed(db_path)
    pid = _profil(admin_client, "Onizlenen", [D.A], ekranlar=["siparisler", "ozet"])
    r = admin_client.post("/api/auth/profil-onizle", json={"profile_id": pid})
    assert r.status_code == 200, r.text
    me = admin_client.get("/api/auth/me").json()
    assert me["onizleme"] == {"profil_id": pid, "profil_adi": "Onizlenen"} and me["ekranlar"] == ["ozet", "siparisler"]
    assert admin_client.get("/api/analytics/kpis").json()["order_count"] == 2           # yalnız A
    assert admin_client.get("/api/analytics/kpis", params={"company_id": D.B}).status_code == 403
    assert admin_client.get("/api/analiz/fiyat").json()["ekran_kapali"] is True
    for m, yol, govde in [("post", "/api/views", {"ad": "v", "durum": {}}),
                          ("post", "/api/auth/profiller", {"ad": "x", "tum_firmalar": True, "firmalar": [],
                                                           "kurallar": [], "ekranlar": []}),
                          ("post", "/api/auth/change-password", {"old_password": "a", "new_password": "b" * 9}),
                          ("delete", f"/api/auth/profiller/{pid}", None)]:
        r = _cagir(admin_client, m, yol, govde)
        assert r.status_code == 403, (yol, r.text)
    assert admin_client.get("/api/auth/profiller").status_code == 403                  # yönetim GET de kapalı
    assert admin_client.post("/api/auth/profil-onizle/cik").json()["onizleme_vardi"] is True
    assert admin_client.get("/api/auth/me").json()["onizleme"] is None
    assert admin_client.get("/api/analytics/kpis").json()["order_count"] == 4
    c = sqlite3.connect(db_path)
    eylemler = [r[0] for r in c.execute("SELECT action FROM audit_log ORDER BY id")]
    c.close()
    assert "profil_onizleme_basla" in eylemler and "profil_onizleme_bitir" in eylemler


def test_onizleme_yazma_403_govdesi_ayrimli(admin_client, db_path):
    pid = _profil(admin_client, "Yazma", None)
    admin_client.post("/api/auth/profil-onizle", json={"profile_id": pid})
    r = admin_client.post("/api/listeler/", json={"ad": "L", "tur": "urun", "kayit_ids": []})
    assert r.status_code == 403 and r.json()["onizleme"] is True
    admin_client.post("/api/auth/logout")                                                # çıkış önizlemeyi bitirir
    from app import auth
    assert auth._ONIZLEME == {}


# ═══ 8. EKİP KİŞİ ANAHTARI · ÖZEL KAPSAM · ÖNİZLEME CÜMLESİ ═════════════════════════════════════════════════════════

def test_ekip_kisi_anahtari_profilden(admin_client, db_path):
    D._seed(db_path)
    # Tur 53-P6: satınalmacı adı açık (ad kapalı rolde Ekip satınalmacı rolü 403 — test_t53_yetki_devri)
    kisisiz = _profil(admin_client, "Kisisiz", None, ekranlar=["ekip", "kisi.satinalmaci_adi"])
    kisili = _profil(admin_client, "Kisili", None, ekranlar=["ekip", "ekip.kisi", "kisi.satinalmaci_adi"])
    _kullanici(admin_client, "k0", kisisiz)
    _kullanici(admin_client, "k1", kisili)
    d0 = _istemci("k0").get("/api/ekip/ozet", params={"rol": "satinalmaci"}).json()
    d1 = _istemci("k1").get("/api/ekip/ozet", params={"rol": "satinalmaci"}).json()
    assert d0["kisi_izni"] is False and d0["kisiler"] == [] and d0["kilit_notu"]
    assert d1["kisi_izni"] is True and d1["kilit_notu"] is None
    assert _istemci("k0", YENI, None).get("/api/ekip/kisi/abc").status_code == 403


def test_ozel_kapsam_profil_duzenlemesiyle_yazilir_ve_profil_yap(admin_client, db_path):
    """Tur 37-C: eski `PUT /users/{id}/firmalar` kaldırıldı (arayüzde çağıran yoktu). Özel kapsam profil düzenlemesiyle
    yazılır; eski tablo yazılmaz; yönetici profili düzenlenemez; profil-yap aynen çalışır. Eski ucun 'paylaşılan
    profilde kullanıcıya kopya aç' davranışı uçla birlikte gitti (yeni modelde kullanıcıya başka profil atanır)."""
    D._seed(db_path)
    uid = _kullanici(admin_client, "eski_uc")
    _firma_ver(admin_client, uid, [D.A], tum=False)
    u = next(x for x in admin_client.get("/api/auth/users").json() if x["id"] == uid)
    assert u["profil"]["tur"] == "ozel" and u["firmalar"] == [D.A] and u["all_companies"] is False
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM user_companies").fetchone()[0] == 0          # eski tablo yazılmaz
    c.close()
    me_id = admin_client.get("/api/auth/me").json()["id"]
    assert admin_client.put(f"/api/auth/users/{me_id}/firmalar", json={"tum": True}).status_code in (404, 405)
    yon = next(x for x in admin_client.get("/api/auth/users").json() if x["id"] == me_id)["profil"]["id"]
    assert admin_client.put(f"/api/auth/profiller/{yon}", json={"ad": "x", "tum_firmalar": True, "firmalar": [],
                            "kurallar": [], "ekranlar": []}).status_code == 403
    r = admin_client.post(f"/api/auth/users/{uid}/ozel-kapsam/profil-yap", json={"ad": "Firma A ekibi"})
    assert r.status_code == 200 and r.json()["tur"] == "normal" and r.json()["kullanicilar"] == ["eski_uc"]
    uid2 = _kullanici(admin_client, "eski_uc2", r.json()["id"])
    assert admin_client.put(f"/api/auth/users/{uid2}/firmalar", json={"tum": True}).status_code in (404, 405)
    p = admin_client.get(f"/api/auth/profiller/{r.json()['id']}").json()
    assert p["firmalar"] == [{"id": D.A, "ad": "Firma A"}] and set(p["kullanicilar"]) == {"eski_uc", "eski_uc2"}


def test_kapsam_onizleme_cumlesi(admin_client, db_path):
    D._seed(db_path)
    r = admin_client.post("/api/auth/profiller/kapsam-onizleme", json={
        "tum_firmalar": False, "firmalar": [D.A], "kurallar": [{"field": "evrak_tipi", "values": ["PO001"]}],
        "ekranlar": ["ozet", "siparisler", "export.excel"]}).json()
    assert r["siparis_sayisi"] == 2 and r["firmalar"] == [{"id": D.A, "ad": "Firma A"}]
    assert r["siparis_tipleri"] == ["PO001"] and r["ekran_sayisi"] == 2 and r["ekran_toplam"] == 15
    assert {t["value"]: t["count"] for t in r["tip_sayilari"]} == {"PO001": 2}
    assert "gizlendi" not in str(r).lower()


def test_kapsam_onizleme_ekran_sayisi_gizliyi_saymaz(admin_client, db_path):
    """Tur 37-M: önizleme ucu liste ucuyla aynı yardımcıdan sayar — gizli ekran (Yönetici Göstergeleri) ne sayıda ne
    toplamda (Mesaj 26 karar 3: "… / 12")."""
    D._seed(db_path)
    govde = {"tum_firmalar": True, "firmalar": [], "kurallar": [], "ekranlar": ["ozet", "siparisler"]}
    r0 = admin_client.post("/api/auth/profiller/kapsam-onizleme", json=govde).json()
    r1 = admin_client.post("/api/auth/profiller/kapsam-onizleme", json=dict(govde, ekranlar=["ozet", "siparisler", "yonetici"])).json()
    assert (r0["ekran_sayisi"], r0["ekran_toplam"]) == (2, 15)   # Tur 47-O: + Talepler · 53-P6: + Tanımlar
    assert (r1["ekran_sayisi"], r1["ekran_toplam"]) == (2, 15)
    pid = admin_client.post("/api/auth/profiller", json=dict(govde, ad="gizli sayim", ekranlar=["ozet", "siparisler", "yonetici"]))
    assert pid.status_code in (200, 201), pid.text
    liste = {p["ad"]: p for p in admin_client.get("/api/auth/profiller").json()["profiller"]}
    assert (liste["gizli sayim"]["ekran_sayisi"], liste["gizli sayim"]["ekran_toplam"]) == (r1["ekran_sayisi"], r1["ekran_toplam"])


# ═══ 9. EVRENSELLİK ═════════════════════════════════════════════════════════════════════════════════════════════════

def test_evrensellik_sabit_erp_sirket_adi_yok():
    kok = os.path.join(os.path.dirname(__file__), "..", "app")
    for ad in ("yetki_profili.py", os.path.join("routers", "yetki_profilleri.py")):
        metin = open(os.path.join(kok, ad), encoding="utf-8").read()
        assert not re.search(r"canias|logo\b|mikro\b|netsis|\bsap\b|denk ambalaj", metin, re.I), ad
