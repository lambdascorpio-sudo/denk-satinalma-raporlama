"""Tur 47-O (YETKİ YÜZEYİ) — Talepler kendi ekran anahtarı (`talepler`).

KAPI kararı: karar 2026-10-12 "tüm sayfaları kullanıcı bazlı yetkilendirebiliyor olmamız gerekiyordu" — Mesaj 30 karar 12'yi
(Talepler Siparişler ekranıyla açılır) ezer. Tur 47-L acik_siparisler kalıbının aynısı:
(a) anahtar kapalı → yalnız Talepler'e özgü uçlar 403 (liste + Excel; tablo kataloğu 404), aramada ekran satırı yok,
    Siparişler uçları açık · (b) yalnız Talepler açık → liste + talep çekmecesi açık, Siparişler listesi kapalı
(c) geriye uyum: anahtar satırı HİÇ yazılmamış eski profil = Siparişler değeri (şema/veri yazımı yok).
"""
import sqlite3

from app import yetki_profili as YP
from app.services import tablo_filtre as TF
from tests import test_firma_yetki_detektor as D
from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil, _yerlesik

OZGU_UCLAR = ("/api/talepler/", "/api/export/talepler.xlsx")


def _ekran_kapali(r):
    return r.status_code == 403 and r.json().get("ekran_kapali") is True


def _ekran_satirlari(c, q="talepler"):
    r = c.get("/api/ara", params={"q": q})
    assert r.status_code == 200, r.text
    return [s for g in r.json()["gruplar"] if g["tur"] == "ekran" for s in g["sonuclar"]]


def _oturum(admin, ad, ekranlar):
    pid = _profil(admin, f"P47O {ad}", None, ekranlar=list(ekranlar) + ["export.excel"])
    _kullanici(admin, ad, pid)
    return pid, _istemci(ad)


def _talep_id(db_path):
    con = sqlite3.connect(db_path)
    try:
        return con.execute("SELECT id FROM requisitions ORDER BY id LIMIT 1").fetchone()[0]
    finally:
        con.close()


# ── katalog ──────────────────────────────────────────────────────────────────────────────────────────────────────

def test_katalog_esleme_cekmece_tablo_kapisi():
    assert {a: (ad, g) for a, ad, g in YP.EKRANLAR}["talepler"] == ("Talepler", "Kayıtlar")
    assert YP.ESLEME["GET /api/talepler/"] == (("talepler",),)
    assert YP.ESLEME["GET /api/export/talepler.xlsx"] == (("talepler",), ("export.excel",))
    assert "talepler" in YP.CEKMECE_EKRANLARI and "talepler" in YP.IZLEYICI_EKRANLARI
    assert YP.DEVRALAN_EKRANLAR["talepler"] == "siparisler"
    assert TF.TABLO_EKRANI["talepler"] == "talepler"


def test_profil_duzenleyici_katalogunda_siparislerin_altinda(admin_client):
    kat = admin_client.get("/api/auth/ekranlar").json()["ekranlar"]
    sira = [e["anahtar"] for e in kat]
    assert sira.index("siparisler") < sira.index("talepler")
    e = next(e for e in kat if e["anahtar"] == "talepler")
    assert e["ad"] == "Talepler" and e["grup"] == "Kayıtlar"


# ── (a) kapalı + (b) bağımsız ────────────────────────────────────────────────────────────────────────────────────

def test_kapali_yalniz_talep_uclari_403_ve_aramada_yok(admin_client, db_path):
    D._seed(db_path)
    _p, c = _oturum(admin_client, "o47sip", ["siparisler"])
    for yol in OZGU_UCLAR:
        assert _ekran_kapali(c.get(yol)), yol
    assert c.get("/api/tablolar/talepler/sutunlar").status_code == 404           # tablo kapısı: yetki = yokluk
    assert c.get("/api/tablolar/siparisler/sutunlar").status_code == 200
    assert "talepler" not in c.get("/api/auth/me").json()["ekranlar"]
    assert "Talepler" not in str(_ekran_satirlari(c))
    assert c.get("/api/orders/", params={"page_size": 5}).status_code == 200        # Siparişler açık kalır
    assert c.get(f"/api/talepler/{_talep_id(db_path)}").status_code == 200          # çekmece zinciri: Siparişler'den


def test_yalniz_talepler_acik_siparisler_kapali(admin_client, db_path):
    D._seed(db_path)
    _p, c = _oturum(admin_client, "o47tal", ["talepler"])
    r = c.get("/api/talepler/", params={"page_size": 5})
    assert r.status_code == 200, r.text[:200]
    assert c.get("/api/tablolar/talepler/sutunlar").status_code == 200
    assert not _ekran_kapali(c.get("/api/export/talepler.xlsx"))
    assert c.get(f"/api/talepler/{_talep_id(db_path)}").status_code == 200          # talep çekmecesi
    assert _ekran_kapali(c.get("/api/orders/", params={"page_size": 5}))            # Siparişler listesi kapalı
    assert c.get("/api/tablolar/siparisler/sutunlar").status_code == 404
    assert "Talepler" in str(_ekran_satirlari(c))


# ── (c) geriye uyum ──────────────────────────────────────────────────────────────────────────────────────────────

def _satiri_sil(db_path, pid):
    """Tur 47-O öncesi kaydedilmiş profili taklit eder: talepler satırı hiç yok."""
    con = sqlite3.connect(db_path)
    con.execute("DELETE FROM access_profile_screens WHERE profile_id=? AND screen_key='talepler'", (pid,))
    con.commit()
    con.close()


def test_geriye_uyum_satiri_olmayan_profil_siparisler_degerini_alir(admin_client, db_path):
    D._seed(db_path)
    p_ac, c_ac = _oturum(admin_client, "o47eskiac", ["siparisler"])
    p_ka, c_ka = _oturum(admin_client, "o47eskikapali", ["ozet"])
    _satiri_sil(db_path, p_ac)
    _satiri_sil(db_path, p_ka)
    assert "talepler" in c_ac.get("/api/auth/me").json()["ekranlar"]                  # açık olan kapanmaz
    assert c_ac.get("/api/talepler/", params={"page_size": 5}).status_code == 200
    assert "talepler" not in c_ka.get("/api/auth/me").json()["ekranlar"]              # kapalı olan açılmaz
    assert _ekran_kapali(c_ka.get("/api/talepler/"))
    assert "talepler" in admin_client.get(f"/api/auth/profiller/{p_ac}").json()["ekranlar"]


def test_geriye_uyum_kaydedilmis_kapali_satir_devralinmaz(admin_client, db_path):
    D._seed(db_path)
    _p, c = _oturum(admin_client, "o47talkapali", ["siparisler"])               # satır yazıldı: talepler=0
    assert "talepler" not in c.get("/api/auth/me").json()["ekranlar"]


def test_geriye_uyum_yerlesik_izleyici_ve_yonetici(admin_client, db_path):
    from app.database import get_db
    iz = _yerlesik(admin_client, "izleyici")
    _satiri_sil(db_path, iz)
    conn = get_db()
    try:
        assert "talepler" in YP.profil_acik(conn, iz)
        assert "talepler" in YP.profil_etkin(conn, YP.yerlesik_id(conn, "yonetici")).acik
    finally:
        conn.close()
