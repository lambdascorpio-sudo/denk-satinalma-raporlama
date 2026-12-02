"""Tur 94-G A5: önekli PBKDF2 özeti (`pbkdf2_sha256$<tur>$<hex>`), öneksiz eski özet = 200 bin tur, başarılı girişte
önekli güncel turla yeniden yazılır; bozuk önek istisnasız reddedilir. Ad/şifreler UYDURMADIR (kırmızı çizgi 2)."""
import hashlib
import sqlite3

import pytest

SIFRE = "Uyd-Ozet-2026"
TUZ = "uydurmatuz0123456789abcdef"
TEST_TUR = "1000"


@pytest.fixture(autouse=True)
def hizli_tur(monkeypatch):
    monkeypatch.setenv("DENK_PBKDF2_TUR", TEST_TUR)


def _eski(sifre=SIFRE, tuz=TUZ, tur=200_000):
    return hashlib.pbkdf2_hmac("sha256", sifre.encode(), tuz.encode(), tur).hex()


def _kullanici_ekle(db_path, ozet, ad="uyd_ozet"):
    con = sqlite3.connect(db_path)
    con.execute("INSERT INTO users(username, password_hash, salt, role, must_change_password, is_active) "
                "VALUES(?,?,?,'viewer',0,1)", (ad, ozet, TUZ))
    con.commit()
    con.close()


def _ozet_oku(db_path, ad="uyd_ozet"):
    con = sqlite3.connect(db_path)
    try:
        return con.execute("SELECT password_hash, salt FROM users WHERE username=?", (ad,)).fetchone()
    finally:
        con.close()


def _giris(c, ad="uyd_ozet", sifre=SIFRE):
    return c.post("/api/auth/login", json={"username": ad, "password": sifre})


def test_uretim_turu_600_bin_ve_ortam_degiskeni_yalniz_pytestte(monkeypatch):
    import sys
    from app import auth
    assert auth.PBKDF2_TUR == 600_000
    assert auth.guncel_tur() == 1000
    monkeypatch.delitem(sys.modules, "pytest")                     # üretim yolu: pytest yüklü değil
    assert auth.guncel_tur() == 600_000
    assert auth.SAHTE_OZET.startswith("pbkdf2_sha256$600000$")     # A2 sahte doğrulama 600 bin


def test_yeni_ozet_onekli():
    from app import auth
    tuz, ozet = auth.hash_password(SIFRE)
    assert ozet.startswith("pbkdf2_sha256$1000$") and len(ozet.split("$")[2]) == 64
    assert auth.verify_password(SIFRE, tuz, ozet)


def test_eski_ozetle_giris_basarili_ve_satir_onekliye_doner(client, db_path):
    eski = _eski()
    _kullanici_ekle(db_path, eski)
    r = _giris(client)
    assert r.status_code == 200, r.text
    yeni, tuz = _ozet_oku(db_path)
    assert tuz == TUZ                                                  # tuz kendi sütununda kalır
    assert yeni.startswith("pbkdf2_sha256$1000$") and yeni != eski
    client.post("/api/auth/logout")
    assert _giris(client).status_code == 200                           # yeni özetle de girer
    assert _ozet_oku(db_path)[0] == yeni                               # güncel turdaki özet yeniden yazılmaz


def test_onekli_ozetle_giris(client, db_path):
    from app import auth
    _, ozet = auth.hash_password(SIFRE, TUZ)
    _kullanici_ekle(db_path, ozet)
    assert _giris(client).status_code == 200
    assert _ozet_oku(db_path)[0] == ozet


@pytest.mark.parametrize("bicim", ["eski", "onekli"])
def test_yanlis_sifre_iki_bicimde_reddedilir(client, db_path, bicim):
    from app import auth
    ozet = _eski() if bicim == "eski" else auth.hash_password(SIFRE, TUZ)[1]
    _kullanici_ekle(db_path, ozet)
    assert _giris(client, sifre="Uyd-Yanlis-2026").status_code == 401
    assert _ozet_oku(db_path)[0] == ozet                               # hatalı girişte özet değişmez


def test_tur_sayisi_onekten_okunur(client, db_path):
    from app import auth
    ozet = f"pbkdf2_sha256$1500${_eski(tur=1500)}"
    assert auth.verify_password(SIFRE, TUZ, ozet)
    assert not auth.verify_password(SIFRE, TUZ, f"pbkdf2_sha256$1501${_eski(tur=1500)}")
    assert not auth.verify_password(SIFRE, TUZ, f"pbkdf2_sha256$1500${_eski(tur=200_000)}")
    _kullanici_ekle(db_path, ozet)
    assert _giris(client).status_code == 200
    assert _ozet_oku(db_path)[0] == ozet                               # güncel turdan (1000) yüksek: yeniden yazılmaz


def test_dusuk_turlu_onekli_ozet_yukseltilir(client, db_path, monkeypatch):
    monkeypatch.setenv("DENK_PBKDF2_TUR", "2000")
    ozet = f"pbkdf2_sha256$1000${_eski(tur=1000)}"
    _kullanici_ekle(db_path, ozet)
    assert _giris(client).status_code == 200
    assert _ozet_oku(db_path)[0].startswith("pbkdf2_sha256$2000$")


@pytest.mark.parametrize("bozuk", [
    "pbkdf2_sha256$abc$" + "0" * 64,
    "pbkdf2_sha256$$" + "0" * 64,
    "pbkdf2_sha256$1000$",
    "pbkdf2_sha256$1000",
    "pbkdf2_sha256$1000$aa$bb",
    "pbkdf2_sha256$0$" + "0" * 64,
    "pbkdf2_sha256$-5$" + "0" * 64,
    "pbkdf2_sha256$99999999999$" + "0" * 64,
    "bcrypt$1000$" + "0" * 64,
    "pbkdf2_sha256$1000$ğüşıöç",
    "ğüşıöç",
    "",
])
def test_bozuk_onek_guvenli_reddedilir(client, db_path, bozuk):
    from app import auth
    assert auth.verify_password(SIFRE, TUZ, bozuk) is False
    assert auth.yeniden_ozet_gerekli(bozuk) is False
    _kullanici_ekle(db_path, bozuk)
    assert _giris(client).status_code == 401                           # 500 değil
    assert _ozet_oku(db_path)[0] == bozuk
