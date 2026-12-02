"""Tur 77: kayıtlı görünümde tesis süzgeci. Kimlikle değil firma kodu + tesis kodu + etiketle saklanır, OKUYANIN kapsamında
kimliğe çözülür. Yalnız uydurma veri (tests/test_tesis_yetki_detektor.py tohumu)."""
import itertools
import json
import sqlite3

from app.filters import STANDART_ALANLAR, kimlik_alani_mi
from app.routers.views import KIMLIK_ALANLARI
from tests.test_tesis_yetki_detektor import T_A01, T_A02, T_B01, T_YOK, kur  # noqa: F401  (fikstür)

GIZLI_AD = "GIZLI-T-A02-TESIS"
_SIRA = itertools.count(1)


def _kaydet(istemci, f, beklenen=200):
    r = istemci.post("/api/views", json={"name": f"Tesis gorunumu {next(_SIRA)}", "screen": "ozet", "shared": True,
                                       "state": {"f": f}})
    assert r.status_code == beklenen, r.text
    return r


def _gor(istemci, vid):
    r = istemci.get("/api/views")
    assert r.status_code == 200, r.text
    return next(g for g in r.json() if g["id"] == vid)


def _yaz(db_path, sql, *prm):
    c = sqlite3.connect(db_path)
    c.execute(sql, prm)
    c.commit()
    c.close()


def _oku(db_path, sql, *prm):
    c = sqlite3.connect(db_path)
    try:
        return c.execute(sql, prm).fetchone()[0]
    finally:
        c.close()


def _kapat(db_path):
    _yaz(db_path, "UPDATE settings SET value = ? WHERE key = ?", "kapali", "tesis_boyutu")


def _saklanan(db_path, vid):
    return json.loads(_oku(db_path, "SELECT state FROM saved_views WHERE id = ?", vid))


def test_sahip_kaydeder_geri_okur_f_ayni(kur, db_path):  # noqa: F811
    admin, _ = kur("s1")
    vid = _kaydet(admin, [f"tesis:{T_A02}"]).json()["id"]
    sahip = _gor(admin, vid)
    assert sahip["state"]["f"] == [f"tesis:{T_A02}"] and sahip["dropped"] == 0 and sahip["warnings"] == []
    fk = _saklanan(db_path, vid)["fk"]
    assert fk == [{"alan": "tesis", "bos": False,
                   "kodlar": [{"firma": "A01", "kod": "02", "ad": f"A01 / 02 - {GIZLI_AD}"}]}]


def test_bos_deger_kayitla_korunur(kur):  # noqa: F811
    admin, _ = kur("s1")
    vid = _kaydet(admin, [f"tesis:{T_A01}|"]).json()["id"]
    assert _gor(admin, vid)["state"]["f"] == [f"tesis:{T_A01}|"]


def test_tesis_kimligi_degisse_de_koddan_bulunur(kur, db_path):  # noqa: F811
    admin, _ = kur("s1")
    vid = _kaydet(admin, [f"tesis:{T_A02}"]).json()["id"]
    yeni = T_A02 + 100
    c = sqlite3.connect(db_path)
    c.execute("UPDATE tesisler SET id = ? WHERE id = ?", (yeni, T_A02))
    for tablo in ("order_items", "purchase_orders", "requisitions", "quotes"):
        c.execute(f"UPDATE {tablo} SET tesis_id = ? WHERE tesis_id = ?", (yeni, T_A02))
    c.commit()
    c.close()
    sahip = _gor(admin, vid)
    assert sahip["state"]["f"] == [f"tesis:{yeni}"] and sahip["dropped"] == 0


def test_iki_firmada_ayni_tesis_kodu_karismaz(kur):  # noqa: F811
    admin, _ = kur("s1")        # A01 / 01 ve B02 / 01: kod aynı, firma farklı
    for kimlik in (T_A01, T_B01):
        vid = _kaydet(admin, [f"tesis:{kimlik}"]).json()["id"]
        assert _gor(admin, vid)["state"]["f"] == [f"tesis:{kimlik}"]


def test_ayni_kimlikte_kategori_varken_kategori_saklanmaz(kur, db_path):  # noqa: F811
    admin, _ = kur("s1")
    _yaz(db_path, "INSERT INTO product_categories(id, name) VALUES (?, ?)", T_A02, "YANLIS-KATEGORI")
    vid = _kaydet(admin, [f"tesis:{T_A02}"]).json()["id"]
    assert "YANLIS-KATEGORI" not in json.dumps(_saklanan(db_path, vid), ensure_ascii=False)
    assert _gor(admin, vid)["state"]["f"] == [f"tesis:{T_A02}"]


def test_eski_kayittaki_kategori_adi_tesise_cozulmez_sayilir(kur, db_path):  # noqa: F811
    admin, _ = kur("s1")
    vid = _kaydet(admin, [f"tesis:{T_A02}"]).json()["id"]
    d = _saklanan(db_path, vid)
    d["fk"][0]["kodlar"] = [{"ad": "Kategori A"}]     # düzeltme öncesi biçim
    _yaz(db_path, "UPDATE saved_views SET state = ? WHERE id = ?", json.dumps(d), vid)
    sahip = _gor(admin, vid)
    assert sahip["state"]["f"] == [] and sahip["dropped"] == 1
    assert any("bulunamadı" in u for u in sahip["warnings"])


def test_kisitli_okuyan_gormez_duser_ad_sizmaz(kur):  # noqa: F811
    admin, izleyici = kur("s1")
    vid = _kaydet(admin, [f"tesis:{T_A02}"]).json()["id"]
    gorunum = _gor(izleyici, vid)
    assert gorunum["state"]["f"] == [] and gorunum["dropped"] == 1
    metin = izleyici.get("/api/views").text
    assert GIZLI_AD not in metin and "A01 / 02" not in metin


def test_kisitli_okuyan_gordugu_tesise_cozer(kur):  # noqa: F811
    admin, izleyici = kur("s1")
    vid = _kaydet(admin, [f"tesis:{T_A01}|{T_A02}"]).json()["id"]
    baskasi = _gor(izleyici, vid)
    assert baskasi["state"]["f"] == [f"tesis:{T_A01}"] and baskasi["dropped"] == 1


def test_kapi_kapali_duser_sayilir_kayit_kapiyi_acmaz(kur, db_path):  # noqa: F811
    admin, izleyici = kur("s1")
    onceki = _kaydet(admin, [f"tesis:{T_A01}"]).json()["id"]
    _kapat(db_path)
    sonraki = _kaydet(admin, [f"tesis:{T_A01}"]).json()["id"]
    assert _oku(db_path, "SELECT value FROM settings WHERE key = ?", "tesis_boyutu") == "kapali"
    for vid in (onceki, sonraki):
        sahip = _gor(admin, vid)
        assert sahip["state"]["f"] == [] and sahip["dropped"] == 1
        assert any("kapalı" in u for u in sahip["warnings"])
        baskasi = _gor(izleyici, vid)
        assert baskasi["state"]["f"] == [] and baskasi["dropped"] == 1
    assert _oku(db_path, "SELECT value FROM settings WHERE key = ?", "tesis_boyutu") == "kapali"


def test_kaydedenin_goremedigi_ya_da_olmayan_tesis_400(kur):  # noqa: F811
    admin, izleyici = kur("s1")
    for kimlik in (T_A02, T_B01, T_YOK):
        r = _kaydet(izleyici, [f"tesis:{kimlik}"], 400)
        assert GIZLI_AD not in r.text
    _kaydet(admin, [f"tesis:{T_YOK}"], 400)
    _kaydet(izleyici, [f"tesis:{T_A01}"])


def test_kanonik_olmayan_kimlik_baska_tesise_saklanmaz(kur):  # noqa: F811
    admin, _ = kur("s1")
    _kaydet(admin, [f"tesis:0{T_A02}"], 400)


def test_detektor_her_kimlik_alani_kodla_saklanir():
    """Aynı hata ürün (Tur 45-C) ve tesiste yaşandı: yeni kimlik alanı listeye girmeden sessizce düşemez."""
    assert set(KIMLIK_ALANLARI) == {a for a in STANDART_ALANLAR if kimlik_alani_mi(a)}
