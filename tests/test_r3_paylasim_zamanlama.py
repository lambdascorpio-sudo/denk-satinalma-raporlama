"""Raporlar 3/3 (Mesaj 28 karar 7–8; karar 2026-10-04 şema, S2=A uygulama içi kutu). Yüzey: ŞEMA + YETKİ →
kırmızı-önce. Kapsar: göç (eski shared=1 → "Tüm kullanıcılar" BİREBİR, yedek, idempotent) · paylaşım (alıcı dışı göremez,
alıcı KENDİ yetkisiyle, profil hedefi) · "onun gözüyle" = hedef ∩ bakan (firma/tip dışı SAYI sızmaz) · zamanlama (sahte
saatle günlük/haftalık/aylık, kaçırılan vade BİR KEZ, boş yetkide gönderilmez + kurana bilgi, veri yoksa yine gönder) ·
gelen kutusu yalnız sahibine · denetim kaydı · yeni uçlar firma-yetki gezgininde. Veriler uydurma (detektör tohumu)."""
import json
import os
import sqlite3
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.services import rapor_paylasim as P
from tests import test_firma_yetki_detektor as D

SIFRE = "Gecici-1234"
HAZIR = "tedarikci-harcama"
TANIM = {"taban": "firma", "olculer": ["harcama"]}


def _istemci(ad, yeni):
    from app.main import app
    c = TestClient(app)
    D._giris(c, ad, SIFRE, yeni)
    return c


def _profil(admin, ad, firmalar=None, ekranlar=None):
    from app import yetki_profili as YP
    r = admin.post("/api/auth/profiller", json={
        "ad": ad, "tum_firmalar": firmalar is None, "firmalar": firmalar or [], "kurallar": [],
        "ekranlar": sorted(ekranlar if ekranlar is not None else YP.IZLEYICI_EKRANLARI)})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _kullanici(admin, ad, profil_id):
    r = admin.post("/api/auth/users", json={"username": ad, "password": SIFRE, "role": "viewer",
                                            "profile_id": profil_id})
    assert r.status_code == 200, r.text
    return next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == ad)


@pytest.fixture
def kur(admin_client, db_path):
    """admin (tüm firmalar) · ayse (yalnız A) · mert (yalnız A, ayrı kişi) · bos (hiç firma) · ekransiz (Raporlar kapalı)."""
    D._seed(db_path)
    a = admin_client
    p_a = _profil(a, "Firma A satinalma", [D.A])
    p_bos = _profil(a, "Firmasiz", [])
    from app import yetki_profili as YP
    p_ekr = _profil(a, "Raporsuz", None, sorted(set(YP.IZLEYICI_EKRANLARI) - {"raporlar"}))
    ids = {"ayse": _kullanici(a, "ayse", p_a), "mert": _kullanici(a, "mert", p_a),
           "bos": _kullanici(a, "bos", p_bos), "ekransiz": _kullanici(a, "ekransiz", p_ekr),
           "admin": next(u["id"] for u in a.get("/api/auth/users").json() if u["username"] == "admin")}
    return {"admin": a, "ids": ids, "p_a": p_a, "p_bos": p_bos, "db": db_path,
            "ayse": _istemci("ayse", "Ayse-Sifre-2026"), "mert": _istemci("mert", "Mert-Sifre-2026")}


def _metin(resp) -> str:
    return json.dumps(resp.json(), ensure_ascii=False)


def _isaretsiz(resp):
    t = _metin(resp)
    for i in D.ISARETLER:
        assert i not in t, (i, t[:400])


# ═══ 1. Göç — eski shared=1 BİREBİR ════════════════════════════════════════════════════════════════════════════════

def _eski_db(db_path):
    """init_db sonrası: R3 tabloları/tetikleyicileri düşürülür (göç öncesi şema) + eski raporlar."""
    from app.database import init_db
    init_db()
    c = sqlite3.connect(db_path)
    for t in ("trg_r3_kullanici_sil", "trg_r3_profil_sil"):
        c.execute(f"DROP TRIGGER IF EXISTS {t}")
    for t in ("gelen_raporlar", "rapor_zamanlama", "rapor_paylasim"):
        c.execute(f"DROP TABLE IF EXISTS {t}")
    uid = c.execute("SELECT id FROM users WHERE username='admin'").fetchone()[0]
    for ad, sh in (("Eski paylasilan", 1), ("Eski ozel", 0), ("Eski paylasilan 2", 1)):
        c.execute("INSERT INTO saved_reports(user_id, name, base, definition, shared) VALUES (?,?,?,?,?)",
                  (uid, ad, "firma", json.dumps(TANIM), sh))
    c.commit()
    c.close()


def test_goc_eski_shared_birebir_yedekli_idempotent(db_path, monkeypatch):
    _eski_db(db_path)
    from app.database import init_db
    from app.services import backup
    cagri = []
    monkeypatch.setattr(backup, "create_backup", lambda reason="elle", protect=(): cagri.append(reason) or {})
    init_db()
    assert cagri == ["goc-r3"]
    c = sqlite3.connect(db_path)
    satir = c.execute("SELECT r.name, p.hedef_tur, p.hedef_id FROM rapor_paylasim p JOIN saved_reports r "
                      "ON r.id = p.rapor_id ORDER BY r.name").fetchall()
    assert satir == [("Eski paylasilan", "profil", 0), ("Eski paylasilan 2", "profil", 0)]
    # sahibi paylaşımı kaldırır → ikinci init_db GERİ GETİRMEZ (göç bir kez)
    c.execute("DELETE FROM rapor_paylasim WHERE rapor_id = (SELECT id FROM saved_reports WHERE name='Eski paylasilan')")
    c.commit()
    c.close()
    init_db()
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM rapor_paylasim").fetchone()[0] == 1
    assert cagri == ["goc-r3"]               # ikinci koşuda yedek de alınmaz
    c.close()


def test_goc_sonrasi_eski_paylasilan_herkese_gorunur(client, db_path):
    _eski_db(db_path)
    from app.database import init_db
    init_db()
    a = client
    D._giris(a, "admin", "admin123", "Test-Sifre-2026")
    _kullanici(a, "veli", _profil(a, "Tum firma", None))
    v = _istemci("veli", "Veli-Sifre-2026")
    adlar = {r["name"]: r for r in v.get("/api/raporlar").json()}
    assert set(adlar) == {"Eski paylasilan", "Eski paylasilan 2"}
    assert all(r["shared"] and not r["mine"] for r in adlar.values())
    # Sonra açılan kullanıcı da görür ("Tüm kullanıcılar" = bugün ve sonra)
    _kullanici(a, "yeni", _profil(a, "Sonra", None))
    assert len(_istemci("yeni", "Yeni-Sifre-2026").get("/api/raporlar").json()) == 2


# ═══ 2. Paylaşım ═══════════════════════════════════════════════════════════════════════════════════════════════════

def _rapor(c, ad="Ortak harcama"):
    r = c.post("/api/raporlar", json={"name": ad, "tanim": TANIM})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_paylasim_alici_disi_goremez_alici_kendi_yetkisiyle(kur):
    a, ayse, mert = kur["admin"], kur["ayse"], kur["mert"]
    rid = _rapor(a)
    r = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": kur["ids"]["ayse"]}]})
    assert r.status_code == 200, r.text
    assert r.json()["alici_sayisi"] == 1
    # alıcı dışı: listede yok, çalıştırma 404, paylaşım ucu 404
    assert mert.get("/api/raporlar").json() == []
    assert mert.get("/api/raporlar/calistir", params={"rapor_id": rid}).status_code == 404
    assert mert.get(f"/api/raporlar/{rid}/paylasim").status_code == 404
    # alıcı: görür, KENDİ yetkisiyle (B yok), değiştiremez
    lst = ayse.get("/api/raporlar").json()
    assert [x["id"] for x in lst] == [rid] and lst[0]["owner"] is None and not lst[0]["mine"]
    cal = ayse.get("/api/raporlar/calistir", params={"rapor_id": rid})
    assert cal.status_code == 200
    _isaretsiz(cal)
    assert ayse.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": []}).status_code == 403
    # yönetici kendi raporunda B'yi görür (aynı rapor, farklı yetki)
    assert "GIZLI-B" in _metin(a.get("/api/raporlar/calistir", params={"rapor_id": rid}))


def test_paylasim_profil_hedefi_ve_denetim(kur):
    a, mert = kur["admin"], kur["mert"]
    rid = _rapor(a)
    r = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "profil", "id": kur["p_a"]}]})
    assert r.status_code == 200 and r.json()["alici_sayisi"] == 2      # ayse + mert
    assert [x["id"] for x in mert.get("/api/raporlar").json()] == [rid]
    # geçersiz alıcı (Denk dışı / olmayan) 400
    assert a.put(f"/api/raporlar/{rid}/paylasim",
                 json={"hedefler": [{"tur": "eposta", "id": 1}]}).status_code == 400
    assert a.put(f"/api/raporlar/{rid}/paylasim",
                 json={"hedefler": [{"tur": "kullanici", "id": 999999}]}).status_code == 400
    c = sqlite3.connect(kur["db"])
    k = c.execute("SELECT detail FROM audit_log WHERE action='rapor_paylasim' AND ok=1").fetchall()
    assert len(k) == 1 and "profil" in k[0][0]


def test_eski_shared_alani_tum_kullanicilar_hedefi(kur):
    a, mert = kur["admin"], kur["mert"]
    rid = _rapor(a)
    assert a.put(f"/api/raporlar/{rid}", json={"shared": True}).json()["shared"] is True
    assert {"tur": "profil", "id": 0} in [{"tur": h["tur"], "id": h["id"]}
                                           for h in a.get(f"/api/raporlar/{rid}/paylasim").json()["hedefler"]]
    assert [x["id"] for x in mert.get("/api/raporlar").json()] == [rid]
    a.put(f"/api/raporlar/{rid}", json={"shared": False})
    assert mert.get("/api/raporlar").json() == []


def test_kullanici_silinince_paylasim_satiri_duser(kur):
    """Kimlik yeniden kullanılırsa paylaşım yeni kişiye KAYMAZ: tetikleyici satırı siler."""
    c = sqlite3.connect(kur["db"])
    c.execute("PRAGMA foreign_keys=ON")
    rid = _rapor(kur["admin"])
    uid = kur["ids"]["mert"]
    c.execute("INSERT INTO rapor_paylasim(rapor_id, hedef_tur, hedef_id) VALUES (?, 'kullanici', ?)", (rid, uid))
    c.execute("INSERT INTO rapor_zamanlama(hazir_id, siklik, saat, alicilar, sahip, olusma) VALUES (?,?,?,?,?,?)",
              (HAZIR, "gunluk", "08:00", json.dumps([{"tur": "kullanici", "id": uid}, {"tur": "profil", "id": 0}]),
               kur["ids"]["admin"], "2026-01-01 00:00"))
    c.commit()
    c.execute("DELETE FROM sessions WHERE user_id = ?", (uid,))
    c.execute("DELETE FROM users WHERE id = ?", (uid,))
    c.commit()
    assert c.execute("SELECT COUNT(*) FROM rapor_paylasim WHERE hedef_tur='kullanici' AND hedef_id=?",
                     (uid,)).fetchone()[0] == 0
    assert json.loads(c.execute("SELECT alicilar FROM rapor_zamanlama").fetchone()[0]) == [{"tur": "profil", "id": 0}]


# ═══ 3. "Onun gözüyle" — hedef ∩ bakan; SAYI sızmaz ════════════════════════════════════════════════════════════════

def _sayilar(resp):
    return [(s["ad"], s["deger"]) for s in resp.json()["sayilar"]]


def test_onun_gozuyle_yonetici_alicinin_yetkisiyle_gorur(kur):
    a, ayse = kur["admin"], kur["ayse"]
    kendi = ayse.get(f"/api/raporlar/hazir/{HAZIR}").json()
    r = a.get("/api/raporlar/alici-gorunumu", params={"hedef_tur": "kullanici", "hedef_id": kur["ids"]["ayse"],
                                                      "hazir_id": HAZIR, "tam": 1})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["ayni"] is False and "A01" in j["kapsam"] and "B02" not in j["kapsam"]
    assert [s["deger"] for s in j["rapor"]["sayilar"]] == [s["deger"] for s in kendi["sayilar"]]
    _isaretsiz(r)
    # tam görünüm denetim kaydına düşer
    c = sqlite3.connect(kur["db"])
    assert c.execute("SELECT COUNT(*) FROM audit_log WHERE action='rapor_onun_gozuyle'").fetchone()[0] == 1


def test_onun_gozuyle_veri_tarihi_tablonun_kapsamindan(kur):
    """DENETIM-FILTRE şüphesi: "Onun gözüyle" tablosu HEDEF ∩ BAKAN kapsamıyla üretilir (rapor_paylasim.hesapla →
    gecici_kapsam(kesişim)); tablonun göreli tarih filtresinin veri tarihi (reference_date) de AYNI kapsamdan gelmeli —
    bakanın geniş kapsamından değil. Firma B'ye ileri tarihli sipariş: yönetici (A+B) Ayşe'yi (yalnız A) seçince
    reference_date Ayşe'nin kendi hazır raporundakiyle aynı (A'nın veri tarihi), yöneticininkiyle değil."""
    c = sqlite3.connect(kur["db"])
    try:
        c.execute("INSERT INTO purchase_orders(order_no, company_id, supplier_id, approval_date) "
                  "VALUES ('REF-B', ?, (SELECT MIN(id) FROM suppliers), '2030-01-15')", (D.B,))
        c.commit()
    finally:
        c.close()
    a, ayse = kur["admin"], kur["ayse"]
    kendi = ayse.get(f"/api/raporlar/hazir/{HAZIR}").json()["reference_date"]
    yonetici = a.get(f"/api/raporlar/hazir/{HAZIR}").json()["reference_date"]
    assert kendi and yonetici == "2030-01-15" and kendi != yonetici
    for tam in (0, 1):
        r = a.get("/api/raporlar/alici-gorunumu", params={"hedef_tur": "kullanici", "hedef_id": kur["ids"]["ayse"],
                                                          "hazir_id": HAZIR, "tam": tam})
        assert r.status_code == 200, r.text
        assert r.json()["reference_date"] == kendi
    # dar bakan geniş hedef: kesişim = bakanın kendi kapsamı → kendi veri tarihi
    r = ayse.get("/api/raporlar/alici-gorunumu", params={"hedef_tur": "kullanici", "hedef_id": kur["ids"]["admin"],
                                                         "hazir_id": HAZIR, "tam": 1})
    assert r.json()["reference_date"] == kendi


def test_onun_gozuyle_dar_bakan_genis_hedefin_fazlasini_goremez(kur):
    """Firma A'lı bakan, tüm firmalı yöneticiyi hedef seçer: sonuç bakanın KENDİ sayıları (B sayısı sızmaz)."""
    ayse = kur["ayse"]
    kendi = ayse.get(f"/api/raporlar/hazir/{HAZIR}").json()
    for tam in (0, 1):
        r = ayse.get("/api/raporlar/alici-gorunumu", params={"hedef_tur": "kullanici", "hedef_id": kur["ids"]["admin"],
                                                             "hazir_id": HAZIR, "tam": tam})
        assert r.status_code == 200, r.text
        _isaretsiz(r)
        assert [s["deger"] for s in r.json()["sayilar"]] == [s["deger"] for s in kendi["sayilar"][:2]]
        assert r.json()["ayni"] is True
    # profil hedefi de aynı kural; "Tüm kullanıcılar" sayı vermez
    r = ayse.get("/api/raporlar/alici-gorunumu", params={"hedef_tur": "profil", "hedef_id": 0, "hazir_id": HAZIR})
    assert r.json()["sayilar"] == [] and r.json()["ayni"] is None


def test_onun_gozuyle_bos_yetkili_hedef(kur):
    r = kur["admin"].get("/api/raporlar/alici-gorunumu", params={
        "hedef_tur": "kullanici", "hedef_id": kur["ids"]["bos"], "hazir_id": HAZIR})
    assert r.status_code == 200 and r.json()["bos"] and r.json()["sayilar"] == []


def test_onun_gozuyle_gorunmeyen_kayitli_rapor_404(kur):
    rid = _rapor(kur["admin"])
    r = kur["mert"].get("/api/raporlar/alici-gorunumu", params={
        "hedef_tur": "kullanici", "hedef_id": kur["ids"]["ayse"], "rapor_id": rid})
    assert r.status_code == 404


# ═══ 4. Zamanlama — sahte saat ═════════════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("siklik,gun,simdi,beklenen,sonraki", [
    ("gunluk", None, "2026-10-05 09:00", "2026-10-05 08:00", "2026-10-06 08:00"),
    ("gunluk", None, "2026-10-05 07:59", "2026-10-04 08:00", "2026-10-05 08:00"),
    ("haftalik", 0, "2026-10-07 10:00", "2026-10-05 08:00", "2026-10-12 08:00"),    # Çar → son Pzt
    ("haftalik", 0, "2026-10-05 07:00", "2026-09-28 08:00", "2026-10-05 08:00"),
    ("aylik", 1, "2026-10-15 00:00", "2026-10-01 08:00", "2026-11-01 08:00"),
    ("aylik", 1, "2026-01-01 07:00", "2025-12-01 08:00", "2026-01-01 08:00"),       # yıl dönümü
])
def test_vade_hesabi(siklik, gun, simdi, beklenen, sonraki):
    t = datetime.strptime(simdi, P.ZAMAN_BICIMI)
    assert P.son_vade(siklik, gun, "08:00", t).strftime(P.ZAMAN_BICIMI) == beklenen
    assert P.sonraki_vade(siklik, gun, "08:00", t).strftime(P.ZAMAN_BICIMI) == sonraki


def _zamanla(c, **ek):
    govde = {"hazir_id": HAZIR, "siklik": "gunluk", "saat": "08:00", "kayan_donem": "tum", "bicim": "xlsx",
             "alicilar": [], **ek}
    r = c.post("/api/raporlar/zamanlamalar", json=govde)
    assert r.status_code == 200, r.text
    return r.json()


def _geri_al(db, zid, gun=40):
    """Zamanlamayı geçmişte kurulmuş say (sahte saat testleri için)."""
    c = sqlite3.connect(db)
    c.execute("UPDATE rapor_zamanlama SET olusma = ? WHERE id = ?",
              ((datetime.now() - timedelta(days=gun)).strftime(P.ZAMAN_BICIMI), zid))
    c.commit()
    c.close()


@pytest.mark.parametrize("siklik,gun", [("gunluk", None), ("haftalik", 2), ("aylik", 15)])
def test_zamanlama_tetik_ve_kacirilan_bir_kez(kur, siklik, gun):
    a = kur["admin"]
    z = _zamanla(a, siklik=siklik, gun=gun, alicilar=[{"tur": "kullanici", "id": kur["ids"]["ayse"]}])
    simdi = (datetime.now() + timedelta(days=1)).replace(hour=12, minute=0)
    # kurulmadan önceki vade çalışmaz
    assert P.vadesi_gelenler(datetime.now() - timedelta(days=60)) == []
    _geri_al(kur["db"], z["id"])
    ilk = P.vadesi_gelenler(simdi)                               # birden çok kaçırılan vade → TEK koşu
    assert len(ilk) == 1 and ilk[0]["gonderilen"] == 1
    assert P.vadesi_gelenler(simdi) == []                        # aynı vade ikinci kez çalışmaz (idempotent)
    assert P.vadesi_gelenler(simdi + timedelta(minutes=5)) == []
    kutu = kur["ayse"].get("/api/raporlar/gelen").json()
    assert kutu["okunmamis"] == 1 and len(kutu["kayitlar"]) == 1
    # bir sonraki dönemde yeniden çalışır
    ileri = {"gunluk": 1, "haftalik": 7, "aylik": 31}[siklik]
    assert len(P.vadesi_gelenler(simdi + timedelta(days=ileri))) == 1


def test_zamanlama_alici_kendi_yetkisiyle_bos_yetkide_gitmez(kur):
    a, ids = kur["admin"], kur["ids"]
    z = _zamanla(a, alicilar=[{"tur": "kullanici", "id": i} for i in (ids["ayse"], ids["bos"], ids["ekransiz"])]
                 + [{"tur": "kullanici", "id": ids["admin"]}])
    _geri_al(kur["db"], z["id"])
    s = P.vadesi_gelenler(datetime.now() + timedelta(days=1))[0]
    assert (s["gonderilen"], s["bos_yetki"]) == (2, 2)
    # ayse: kendi yetkisiyle — sayılar /hazir ile aynı, B yok
    kutu = kur["ayse"].get("/api/raporlar/gelen").json()["kayitlar"]
    g = kur["ayse"].get(f"/api/raporlar/gelen/{kutu[0]['id']}")
    _isaretsiz(g)
    kendi = kur["ayse"].get(f"/api/raporlar/hazir/{HAZIR}").json()
    assert [x["deger"] for x in g.json()["ozet"]["sayilar"]] == [x["deger"] for x in kendi["sayilar"][:4]]
    assert len(g.json()["ozet"]["satirlar"]) <= P.GORUNTU_SATIR      # Tur 83-E: görüntü raporun tablosu (eski sabit 5)
    # kurana bilgi (admin aynı zamanda alıcı: 1 rapor + 1 bilgi)
    ak = a.get("/api/raporlar/gelen").json()["kayitlar"]
    bilgi = [x for x in ak if x["tur"] == "bilgi"]
    assert len(bilgi) == 1 and "2 alıcıya boş olduğu için gitmedi" in bilgi[0]["cevap"]
    # bos ve ekransiz kişinin kutusu boş
    c = sqlite3.connect(kur["db"])
    assert c.execute("SELECT COUNT(*) FROM gelen_raporlar WHERE kullanici_id IN (?,?)",
                     (ids["bos"], ids["ekransiz"])).fetchone()[0] == 0
    # zamanlama listesinde son sonuç
    zl = a.get("/api/raporlar/zamanlamalar").json()
    assert zl[0]["son_sonuc"]["bos_yetki"] == 2


def test_zamanlama_profil_alici_ve_firma_disi_kapsam(kur):
    """Profil hedefi = profilin her kişisi; zamanlamanın firması alıcının kapsamı dışındaysa (B) gitmez."""
    a = kur["admin"]
    z = _zamanla(a, alicilar=[{"tur": "profil", "id": kur["p_a"]}], kapsam={"firma": D.B})
    _geri_al(kur["db"], z["id"])
    s = P.vadesi_gelenler(datetime.now() + timedelta(days=1))[0]
    assert (s["alici"], s["gonderilen"], s["bos_yetki"]) == (2, 0, 2)
    # dar kullanıcı kendi yetkisi dışındaki firmayla zamanlama kuramaz
    r = kur["ayse"].post("/api/raporlar/zamanlamalar", json={
        "hazir_id": HAZIR, "siklik": "gunluk", "saat": "08:00", "alicilar": [{"tur": "kullanici", "id": 1}],
        "kapsam": {"firma": D.B}})
    assert r.status_code == 403


def test_zamanlama_veri_yoksa_gonder_ya_da_gonderme(client):
    """Boş veritabanı: varsayılan yine gönder ("veri yok"); 'gonderme' → gitmez, kurana not."""
    a = client
    D._giris(a, "admin", "admin123", "Test-Sifre-2026")
    z1 = _zamanla(a, alicilar=[{"tur": "kullanici", "id": 1}])
    z2 = _zamanla(a, alicilar=[{"tur": "kullanici", "id": 1}], veri_yoksa="gonderme")
    from app import database
    for z in (z1, z2):
        _geri_al(database.DB_PATH, z["id"])
    sonuc = {s["zamanlama_id"]: s for s in P.vadesi_gelenler(datetime.now() + timedelta(days=1))}
    assert sonuc[z1["id"]]["gonderilen"] == 1 and sonuc[z1["id"]]["veri_yok"] == 1
    assert sonuc[z2["id"]]["gonderilen"] == 0 and sonuc[z2["id"]]["gonderilmeyen_veri_yok"] == 1
    kutu = a.get("/api/raporlar/gelen").json()["kayitlar"]
    assert any(k["veri_yok"] and k["tur"] == "hazir" for k in kutu)
    assert any(k["tur"] == "bilgi" and "gönderilmedi: veri yok" in k["cevap"] for k in kutu)


def test_zamanlama_yalniz_sahibi_ya_da_yonetici_degistirir_ve_denetim(kur):
    a, ayse, mert = kur["admin"], kur["ayse"], kur["mert"]
    z = _zamanla(ayse, alicilar=[{"tur": "kullanici", "id": kur["ids"]["ayse"]}])
    assert mert.put(f"/api/raporlar/zamanlamalar/{z['id']}", json={"saat": "09:00"}).status_code == 404
    assert mert.delete(f"/api/raporlar/zamanlamalar/{z['id']}").status_code == 404
    assert [x["id"] for x in mert.get("/api/raporlar/zamanlamalar").json()] == []
    assert ayse.put(f"/api/raporlar/zamanlamalar/{z['id']}", json={"saat": "09:30"}).json()["saat"] == "09:30"
    assert [x["id"] for x in a.get("/api/raporlar/zamanlamalar").json()] == [z["id"]]       # yönetici hepsini görür
    assert a.delete(f"/api/raporlar/zamanlamalar/{z['id']}").status_code == 200
    c = sqlite3.connect(kur["db"])
    eylem = [r[0] for r in c.execute("SELECT action FROM audit_log WHERE action LIKE 'rapor_zamanlama%' AND ok=1")]
    assert eylem == ["rapor_zamanlama_ekle", "rapor_zamanlama_degistir", "rapor_zamanlama_sil"]


def test_kayitli_raporu_yalniz_sahibi_zamanlar(kur):
    rid = _rapor(kur["admin"])
    kur["admin"].put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "kullanici",
                                                                          "id": kur["ids"]["ayse"]}]})
    r = kur["ayse"].post("/api/raporlar/zamanlamalar", json={
        "rapor_id": rid, "siklik": "gunluk", "saat": "08:00", "alicilar": [{"tur": "kullanici", "id": 1}]})
    assert r.status_code == 403
    z = _zamanla(kur["admin"], hazir_id=None, rapor_id=rid,
                 alicilar=[{"tur": "kullanici", "id": kur["ids"]["ayse"]}])
    _geri_al(kur["db"], z["id"])
    assert P.vadesi_gelenler(datetime.now() + timedelta(days=1))[0]["gonderilen"] == 1
    g = kur["ayse"].get("/api/raporlar/gelen").json()["kayitlar"][0]
    _isaretsiz(kur["ayse"].get(f"/api/raporlar/gelen/{g['id']}"))


# ═══ 5. Gelen kutusu yalnız sahibine ══════════════════════════════════════════════════════════════════════════════

def test_gelen_kutusu_yalniz_sahibine_dosya_ve_okundu(kur):
    a, ayse, mert = kur["admin"], kur["ayse"], kur["mert"]
    z = _zamanla(a, alicilar=[{"tur": "kullanici", "id": kur["ids"]["ayse"]}])
    _geri_al(kur["db"], z["id"])
    P.vadesi_gelenler(datetime.now() + timedelta(days=1))
    g = ayse.get("/api/raporlar/gelen").json()["kayitlar"][0]
    assert g["dosya"] is True
    for baska in (mert, a):                                   # yönetici dahil başkası göremez
        assert baska.get(f"/api/raporlar/gelen/{g['id']}").status_code == 404
        assert baska.get(f"/api/raporlar/gelen/{g['id']}/dosya").status_code == 404
        assert baska.post(f"/api/raporlar/gelen/{g['id']}/okundu").status_code == 404
        assert all(x["id"] != g["id"] for x in baska.get("/api/raporlar/gelen").json()["kayitlar"])
    d = ayse.get(f"/api/raporlar/gelen/{g['id']}/dosya")
    assert d.status_code == 200 and d.content[:2] == b"PK"
    assert b"GIZLI-B" not in d.content
    assert ayse.get("/api/raporlar/gelen/sayi").json()["okunmamis"] == 1
    assert ayse.post(f"/api/raporlar/gelen/{g['id']}/okundu").status_code == 200
    assert ayse.get("/api/raporlar/gelen/sayi").json()["okunmamis"] == 0


def test_budama_eski_kayit_ve_dosyasini_siler(kur, monkeypatch):
    a = kur["admin"]
    z = _zamanla(a, alicilar=[{"tur": "kullanici", "id": kur["ids"]["ayse"]}])
    _geri_al(kur["db"], z["id"])
    P.vadesi_gelenler(datetime.now() + timedelta(days=1))
    c = sqlite3.connect(kur["db"])
    ad = c.execute("SELECT dosya_yolu FROM gelen_raporlar").fetchone()[0]
    assert os.path.isfile(P.dosya_yolu(ad))
    c.execute("UPDATE gelen_raporlar SET olusma = '2000-01-01 00:00'")
    c.commit()
    from app.database import get_db
    conn = get_db()
    assert P.budama(conn) == 1
    conn.commit()
    conn.close()
    assert not os.path.isfile(P.dosya_yolu(ad))


def test_dosya_yolu_klasor_disina_cikamaz():
    assert P.dosya_yolu("../procurement.db") is None
    assert P.dosya_yolu(None) is None


@pytest.mark.skipif(os.name != "nt", reason="Windows yolu: ters eğik çizgi yalnız Windows'ta ayırıcı (program yalnız Windows)")
def test_dosya_yolu_ters_bolu_ile_klasor_disina_cikamaz():
    assert P.dosya_yolu("..\\x.xlsx") is None


# ═══ 6. Yeni uçlar firma-yetki gezgininde ═════════════════════════════════════════════════════════════════════════

@pytest.fixture
def ortam_r3(admin_client, db_path):
    D._seed(db_path)
    uid = D._izleyici_ac(admin_client, "izle_a", [D.A])
    D._gizli_ekranlari_ac(admin_client, uid)
    from app.main import app
    izleyici = TestClient(app)
    D._giris(izleyici, "izle_a", "Gecici-1234", "Izleyici-A-2026")
    D._listeleri_kur(admin_client, izleyici)
    return admin_client, izleyici, uid


def test_detektor_gelen_ve_paylasim_uclari_b_sizdirmaz(ortam_r3):
    """Yönetici her hazır raporu izleyiciye ve kendine zamanlar, vadeler çalışır; gezgin TÜM GET uçlarını (yeni gelen/
    zamanlama/alıcı uçları dahil) izleyiciyle gezer — izleyicinin kutusu A, yöneticinin kutusu B kimliği sayılır."""
    from app.services.hazir_raporlar import RAPOR
    admin, izleyici, uid = ortam_r3
    rid = _rapor(admin, "GIZLI-B-RAPOR")
    for hid in RAPOR:
        z = _zamanla(admin, hazir_id=hid, alicilar=[{"tur": "kullanici", "id": uid}, {"tur": "kullanici", "id": 1}])
        from app import database
        _geri_al(database.DB_PATH, z["id"])
    P.vadesi_gelenler(datetime.now() + timedelta(days=1))
    benim = [g["id"] for g in izleyici.get("/api/raporlar/gelen").json()["kayitlar"]]
    onun = [g["id"] for g in admin.get("/api/raporlar/gelen").json()["kayitlar"]]
    assert benim and onun and not set(benim) & set(onun)
    zids = [z["id"] for z in admin.get("/api/raporlar/zamanlamalar").json()]

    def yol(ad):
        if ad == "gelen_id":
            return benim[:3], onun[:3]
        if ad == "zamanlama_id":
            return [], zids[:2]
        if ad == "rapor_id":
            return [], [rid]
        return D._yol_degerleri(ad)
    D._detektor_gez_ve_denetle(izleyici, yol)


def test_z5_onun_gozuyle_veri_tarihi(kur):
    """KAPI Z5-2: "Onun gözüyle" rapor tablosu göreli tarihi veri tarihine göre süzer → yanıt `reference_date` taşır
    (hazır rapor ucuyla aynı hesap)."""
    a = kur["admin"]
    kendi = a.get(f"/api/raporlar/hazir/{HAZIR}").json()
    r = a.get("/api/raporlar/alici-gorunumu", params={"hedef_tur": "kullanici", "hedef_id": kur["ids"]["ayse"],
                                                      "hazir_id": HAZIR, "tam": 1}).json()
    assert r["reference_date"] is not None and r["reference_date"] == kendi["reference_date"]
