"""Tur 32-C — 32-A taze göz denetiminin (DENETIM-32A) bulguları. Yüzey: kimlik/yetki → kırmızı-önce.

1) rol düşürme kapsamı genişletmez (yeni kullanıcıyla aynı güvenli varsayılan ya da açık profile_id)
3) önizlemede rol kontrolleri ETKİN profilin yöneticiliğinden (önizleme profilden fazlasını göstermez)
4) rol↔profil eşliği (MC) ve silinmiş firma süzgeci (MF) korumaları
5b) göçten gelen bilinmeyen alanlı MEVCUT kural düzenlemede korunur, yenisi eklenemez
5c) göç art arda hata verirse aynı gün tek `goc-t32a` yedeği
Ekran-uç matrisi (bulgu 2) ayrı dosyada: tests/test_t32c_uc_ekran_matrisi.py. Tüm veriler uydurma."""
import sqlite3

import pytest

from app import yetki_profili as YP
from tests import test_firma_yetki_detektor as D
from tests.test_t32a_yetki_profilleri import SIFRE, _eski_sema, _istemci, _kullanici, _profil, _yerlesik


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _uid(admin, ad):
    return next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == ad)


def _profil_satiri(db_path, uid):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    try:
        return c.execute("SELECT u.role, u.profile_id, p.builtin, p.tum_firmalar FROM users u "
                         "LEFT JOIN access_profiles p ON p.id = u.profile_id WHERE u.id=?", (uid,)).fetchone()
    finally:
        c.close()


# ═══ 1. ROL DÜŞÜRME — kapsam GENİŞLEMEZ ═════════════════════════════════════════════════════════════════════════════

def test_rol_dusurme_kisitli_izleyiciyi_tum_firmalara_acmaz(admin_client, db_path):
    """DENETIM-32A bulgu 1 tetiği: firma A'ya kısıtlı izleyici → yönetici → izleyici ⇒ B firması 403 KALIR."""
    D._seed(db_path)
    uid = _kullanici(admin_client, "dusen")
    _firma_ver(admin_client, uid, [D.A], tum=False)
    iz = _istemci("dusen")
    assert iz.get("/api/analytics/kpis", params={"company_id": D.B}).status_code == 403
    assert admin_client.put(f"/api/auth/users/{uid}", json={"role": "admin"}).status_code == 200
    assert admin_client.put(f"/api/auth/users/{uid}", json={"role": "viewer"}).status_code == 200
    # aynı oturum, bir sonraki istek: B hâlâ kapalı; yeni kullanıcıyla AYNI güvenli varsayılan
    assert iz.get("/api/analytics/kpis", params={"company_id": D.B}).status_code == 403
    me = iz.get("/api/auth/me").json()
    assert me["kapsam"]["tum_firmalar"] is False and me["kapsam"]["firmalar"] == []
    assert me["profil"]["tur"] == "ozel" and me["profil"]["yonetici"] is False
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    try:
        izleyici_acik = YP.profil_acik(c, YP.yerlesik_id(c, "izleyici"))
    finally:
        c.close()
    assert set(me["ekranlar"]) | set(me["ozel_anahtarlar"]) == set(izleyici_acik)
    r = _profil_satiri(db_path, uid)
    assert r["role"] == "viewer" and r["builtin"] == "ozel" and r["tum_firmalar"] == 0
    # yeni kullanıcının varsayılanıyla birebir aynı etkin yetki
    yeni = _kullanici(admin_client, "yeni_izci")
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    try:
        a, b = YP.kullanici_etkin(c, uid), YP.kullanici_etkin(c, yeni)
    finally:
        c.close()
    assert (a.firmalar, a.kurallar, a.acik, a.yonetici) == (b.firmalar, b.kurallar, b.acik, b.yonetici)


def test_rol_dusurme_acik_profile_id_ile_o_profile(admin_client, db_path):
    D._seed(db_path)
    hedef = _profil(admin_client, "Dusus A", [D.A], ekranlar=["siparisler"])
    uid = _kullanici(admin_client, "dusen2", _yerlesik(admin_client, "yonetici"))
    assert _profil_satiri(db_path, uid)["role"] == "admin"
    r = admin_client.put(f"/api/auth/users/{uid}", json={"role": "viewer", "profile_id": hedef})
    assert r.status_code == 200, r.text
    s = _profil_satiri(db_path, uid)
    assert s["role"] == "viewer" and s["profile_id"] == hedef


@pytest.mark.parametrize("govde, durum", [
    ({"role": "viewer", "profile_id": "x"}, 400),
    ({"role": "viewer", "profile_id": 987654}, 400),
    ({"role": "viewer", "profile_id": True}, 400),
])
def test_rol_dusurme_gecersiz_profile_id_400_hicbir_sey_yazilmaz(admin_client, db_path, govde, durum):
    uid = _kullanici(admin_client, "dusen3", _yerlesik(admin_client, "yonetici"))
    once = tuple(_profil_satiri(db_path, uid))
    assert admin_client.put(f"/api/auth/users/{uid}", json=govde).status_code == durum
    assert tuple(_profil_satiri(db_path, uid)) == once


def test_rol_dusurme_yonetici_profili_ya_da_baskasinin_ozeli_verilemez(admin_client, db_path):
    D._seed(db_path)
    uid = _kullanici(admin_client, "dusen4", _yerlesik(admin_client, "yonetici"))
    diger = _kullanici(admin_client, "diger_ozel")
    ozel = _profil_satiri(db_path, diger)["profile_id"]
    for pid in (_yerlesik(admin_client, "yonetici"), ozel):
        assert admin_client.put(f"/api/auth/users/{uid}", json={"role": "viewer", "profile_id": pid}).status_code == 400
    assert _profil_satiri(db_path, uid)["role"] == "admin"


# ═══ 3. ÖNİZLEME — rol kontrolü ETKİN profilden ═════════════════════════════════════════════════════════════════════

UCLAR_ONIZLEME = ("/api/settings/sozluk", "/api/bulgular/", "/api/analiz/risk-turleri")


def test_onizleme_rol_kontrolleri_profilden_gercek_kullaniciyla_ayni(admin_client, db_path):
    """Önizleme profilden FAZLASINI göstermez: yönetici bir profili önizlerken aldığı yanıt, o profildeki gerçek
    kullanıcının yanıtıyla aynıdır (sözlük tam listesi, bulgular yazabilir, kilit kişi adı)."""
    D._seed(db_path)
    pid = _profil(admin_client, "Onizle 3", None, ekranlar=["bulgular", "risk", "siparisler"])
    _kullanici(admin_client, "onz_gercek", pid)
    gercek = _istemci("onz_gercek")
    beklenen = {u: gercek.get(u).json() for u in UCLAR_ONIZLEME}
    yonetici_yaniti = {u: admin_client.get(u).json() for u in UCLAR_ONIZLEME}
    assert admin_client.post("/api/auth/profil-onizle", json={"profile_id": pid}).status_code == 200
    try:
        onizleme = {u: admin_client.get(u).json() for u in UCLAR_ONIZLEME}
    finally:
        admin_client.post("/api/auth/profil-onizle/cik")
    assert onizleme["/api/bulgular/"]["basis"]["yazabilir"] is False
    for u in UCLAR_ONIZLEME:
        assert onizleme[u] == beklenen[u], u
    # yönetici kendi yetkisinde tam görür (test kör değil: en az bir uçta fark var)
    assert any(yonetici_yaniti[u] != beklenen[u] for u in UCLAR_ONIZLEME)


def test_onizleme_yonetici_profili_yonetici_sayilir(admin_client, db_path):
    D._seed(db_path)
    yon = _yerlesik(admin_client, "yonetici")
    kendi = admin_client.get("/api/bulgular/").json()["basis"]["yazabilir"]
    assert admin_client.post("/api/auth/profil-onizle", json={"profile_id": yon}).status_code == 200
    try:
        assert admin_client.get("/api/bulgular/").json()["basis"]["yazabilir"] is kendi is True
    finally:
        admin_client.post("/api/auth/profil-onizle/cik")


# ═══ 4. TESTSİZ KORUMALAR (DENETIM MC / MF) ═════════════════════════════════════════════════════════════════════════

def test_rol_profil_esligi_bozuksa_dar_olan_kazanir(admin_client, db_path):
    """MC: users.role='viewer' ama profile_id = Yönetici (ham SQL / yarım yazma) → HİÇBİR şey (Yönetici geçmez)."""
    D._seed(db_path)
    uid = _kullanici(admin_client, "esliksiz")
    iz = _istemci("esliksiz")
    c = sqlite3.connect(db_path)
    c.execute("UPDATE users SET profile_id=(SELECT id FROM access_profiles WHERE builtin='yonetici') WHERE id=?", (uid,))
    c.commit()
    c.close()
    me = iz.get("/api/auth/me").json()
    assert me["ekranlar"] == [] and (me["profil"] is None or me["profil"]["yonetici"] is False)
    assert iz.get("/api/orders/").status_code == 403
    assert iz.get("/api/auth/profiller").status_code == 403


def test_silinmis_firma_satiri_kapsama_girmez(admin_client, db_path):
    """MF: profilin firma satırı var olmayan firmayı gösteriyorsa (FK kapalıyken kalan satır) sayılmaz."""
    D._seed(db_path)
    pid = _profil(admin_client, "Hayalet firma", [D.A])
    _kullanici(admin_client, "hayaletci", pid)
    c = sqlite3.connect(db_path)
    c.execute("PRAGMA foreign_keys = OFF")
    c.execute("INSERT INTO access_profile_companies(profile_id, company_id) VALUES(?, 424242)", (pid,))
    c.commit()
    c.row_factory = sqlite3.Row
    try:
        firmalar, _k = YP.profil_kapsami(c, pid, 0)
    finally:
        c.close()
    assert firmalar == frozenset({D.A})
    me = _istemci("hayaletci").get("/api/auth/me").json()
    assert [f["id"] for f in me["kapsam"]["firmalar"]] == [D.A]


# ═══ 5b. BİLİNMEYEN ALANLI MEVCUT KURAL — düzenlemede korunur, yenisi eklenemez ════════════════════════════════════

def _bilinmeyen_kurallu_profil(admin, db_path):
    D._seed(db_path)
    pid = _profil(admin, "Eski kural", [D.A], kurallar=[{"field": "evrak_tipi", "values": ["PO001"]}])
    c = sqlite3.connect(db_path)
    # göçün user_field_rules'tan aynen taşıdığı, bugün doğrulanamayan alan (silinmiş serbest alan)
    c.execute("INSERT INTO access_profile_rules(profile_id, field, value) VALUES(?, 'alan:silinen', 'X1')", (pid,))
    c.execute("INSERT INTO access_profile_rules(profile_id, field, value) VALUES(?, 'alan:silinen', 'X2')", (pid,))
    c.commit()
    c.close()
    return pid


def _kural_kumesi(db_path, pid):
    c = sqlite3.connect(db_path)
    try:
        return {(f, v) for f, v in c.execute("SELECT field, value FROM access_profile_rules WHERE profile_id=?", (pid,))}
    finally:
        c.close()


def test_bilinmeyen_mevcut_kural_arayuzden_geri_gelince_kaydedilir_ve_korunur(admin_client, db_path):
    pid = _bilinmeyen_kurallu_profil(admin_client, db_path)
    p = admin_client.get(f"/api/auth/profiller/{pid}").json()
    govde = {"ad": "Eski kural (2)", "aciklama": None, "tum_firmalar": p["tum_firmalar"],
             "firmalar": [f["id"] for f in p["firmalar"]],
             "kurallar": [{"field": k["field"], "values": [v["value"] for v in k["values"]]} for k in p["kurallar"]],
             "ekranlar": p["ekranlar"] + p["ozel_anahtarlar"]}
    assert any(k["field"] == "alan:silinen" for k in govde["kurallar"])
    r = admin_client.put(f"/api/auth/profiller/{pid}", json=govde)
    assert r.status_code == 200, r.text
    assert ("alan:silinen", "X1") in _kural_kumesi(db_path, pid) and ("alan:silinen", "X2") in _kural_kumesi(db_path, pid)
    # daraltma (değer çıkarma) serbest
    govde["kurallar"] = [k if k["field"] != "alan:silinen" else {"field": "alan:silinen", "values": ["X1"]}
                         for k in govde["kurallar"]]
    assert admin_client.put(f"/api/auth/profiller/{pid}", json=govde).status_code == 200
    assert {v for f, v in _kural_kumesi(db_path, pid) if f == "alan:silinen"} == {"X1"}


@pytest.mark.parametrize("ek", [
    {"field": "alan:silinen", "values": ["X1", "YENI"]},        # mevcut bilinmeyen alana yeni değer
    {"field": "alan:baska_yok", "values": ["Z"]},               # yeni bilinmeyen alan
])
def test_bilinmeyen_alana_yeni_kural_eklenemez(admin_client, db_path, ek):
    pid = _bilinmeyen_kurallu_profil(admin_client, db_path)
    once = _kural_kumesi(db_path, pid)
    kurallar = [{"field": "evrak_tipi", "values": ["PO001"]}, ek]
    if ek["field"] != "alan:silinen":
        kurallar.append({"field": "alan:silinen", "values": ["X1", "X2"]})
    govde = {"ad": "Eski kural", "tum_firmalar": False, "firmalar": [D.A], "kurallar": kurallar,
             "ekranlar": sorted(YP.IZLEYICI_EKRANLARI)}
    assert admin_client.put(f"/api/auth/profiller/{pid}", json=govde).status_code == 400
    assert _kural_kumesi(db_path, pid) == once
    # yeni profilde bilinmeyen alan hiç kabul edilmez
    govde["ad"] = "Yeni profil"
    assert admin_client.post("/api/auth/profiller", json=govde).status_code == 400


# ═══ 5c. GÖÇ ART ARDA HATA → AYNI GÜN TEK YEDEK ══════════════════════════════════════════════════════════════════════

def test_goc_art_arda_hata_ayni_gun_tek_yedek(db_path, monkeypatch):
    from app import database
    from app.services import backup
    c = _eski_sema(db_path, monkeypatch)
    c.execute("INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Firma A')")
    c.execute("INSERT INTO purchase_orders(order_no, company_id) VALUES ('S1', 1)")
    c.execute("INSERT INTO users(username, password_hash, salt, role, all_companies) VALUES('i1','h','s','viewer',0)")
    c.commit()
    c.close()

    def patla(conn, uid):
        raise RuntimeError("göç sırasında yapay hata")

    with monkeypatch.context() as m:
        m.setattr(YP, "_ata", patla)
        for _ in range(3):
            with pytest.raises(RuntimeError):
                database.init_db()
    goc = [b for b in backup.list_backups() if b["reason"] == "goc-t32a"]
    assert len(goc) == 1
    database.init_db()                                          # hata giderildi: göç tamamlanır, yeni yedek yok
    assert len([b for b in backup.list_backups() if b["reason"] == "goc-t32a"]) == 1
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM users WHERE profile_id IS NULL").fetchone()[0] == 0
    c.close()
