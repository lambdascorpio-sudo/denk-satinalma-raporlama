"""Küçük işler 1 (karar 2026-10-04 — şema alanı onaylı). Yüzey: ŞEMA + YETKİ → kırmızı-önce.
Kapsar: users.display_name göçü (idempotent) · kullanıcı oluştur/güncelle uçları görünen adı alır (yalnız yönetici) ·
rapor yerlerinde görünen ad (boşsa kullanıcı adı, tek yardımcı) · zamanlanmış koşu denetim kaydı ALICI adına "baktı"
düşmez, kurucu adına tek "zamanlanmis_kosu" kaydı (hedef alıcı) · bağlam anahtarı istekten sokulamaz · kapsam boşken
hazır rapor "şu sütunu yükle" demez. Veriler uydurma."""
import json
import sqlite3
from datetime import datetime, timedelta

from app.services import rapor_paylasim as P
from tests import test_firma_yetki_detektor as D
from tests.test_r3_paylasim_zamanlama import HAZIR, _geri_al, _istemci, _kullanici, _profil, _rapor, _zamanla, kur  # noqa: F401

YARIN = timedelta(days=1)


def _db(kur):
    return sqlite3.connect(kur["db"])


def _ad_ver(a, uid, ad):
    return a.put(f"/api/auth/users/{uid}", json={"display_name": ad})


# ═══ Şema ══════════════════════════════════════════════════════════════════════════════════════════════════════════

def test_goc_display_name_sutunu_idempotent(kur, tmp_path):
    from app import database as DB
    c = _db(kur)
    assert "display_name" in {r[1] for r in c.execute("PRAGMA table_info(users)")}
    c.close()
    eski = sqlite3.connect(tmp_path / "eski.db")
    eski.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT)")
    eski.execute("INSERT INTO users(id, username) VALUES (1, 'eski')")
    eski.commit()
    assert DB.goc_gorunen_ad(eski) is True
    assert DB.goc_gorunen_ad(eski) is False                       # ikinci açılış: hiçbir şey yapmaz
    assert eski.execute("SELECT username, display_name FROM users").fetchall() == [("eski", None)]
    eski.close()


# ═══ Uçlar ═════════════════════════════════════════════════════════════════════════════════════════════════════════

def test_olustur_ve_guncelle_gorunen_ad(kur):
    a = kur["admin"]
    r = a.post("/api/auth/users", json={"username": "zeynep", "password": "Zeynep-Gecici-2026", "role": "viewer",
                                        "display_name": "  Zeynep Kaya  "})
    assert r.status_code == 200, r.text
    u = next(x for x in a.get("/api/auth/users").json() if x["username"] == "zeynep")
    assert u["display_name"] == "Zeynep Kaya"
    assert _ad_ver(a, u["id"], "Zeynep K.").status_code == 200
    assert next(x for x in a.get("/api/auth/users").json() if x["id"] == u["id"])["display_name"] == "Zeynep K."
    assert _ad_ver(a, u["id"], "   ").status_code == 200           # boş → NULL (kullanıcı adına döner)
    assert next(x for x in a.get("/api/auth/users").json() if x["id"] == u["id"])["display_name"] is None
    assert _ad_ver(a, u["id"], "x" * 81).status_code == 400
    assert _ad_ver(a, u["id"], "a\nb").status_code == 400
    assert _ad_ver(a, u["id"], 5).status_code == 400
    # yönetici kendi görünen adını değiştirebilir (kilit riski yok)
    assert _ad_ver(a, kur["ids"]["admin"], "Patron").status_code == 200
    # yönetici olmayan başkasınınkini (ve kendisininkini) değiştiremez
    assert kur["ayse"].put(f"/api/auth/users/{kur['ids']['mert']}", json={"display_name": "X"}).status_code == 403
    c = _db(kur)
    n = c.execute("SELECT COUNT(*) FROM audit_log WHERE action = 'kullanici_gorunen_ad' AND ok = 1").fetchone()[0]
    c.close()
    assert n >= 3


def test_rapor_yerlerinde_gorunen_ad(kur):
    a, ayse = kur["admin"], kur["ayse"]
    assert _ad_ver(a, kur["ids"]["admin"], "Genel Müdür").status_code == 200
    assert _ad_ver(a, kur["ids"]["mert"], "Mert Yılmaz").status_code == 200
    # /alicilar: görünen ad, boşsa kullanıcı adı
    adlar = {u["ad"] for u in ayse.get("/api/raporlar/alicilar").json()["kullanicilar"]}
    assert {"Mert Yılmaz", "ayse", "Genel Müdür"} <= adlar and "mert" not in adlar
    # "X paylaştı": paylaşılan raporun sahibi görünen adla
    rid = _rapor(a)
    assert a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": kur["ids"]["ayse"]}]}
                 ).status_code == 200
    satir = next(r for r in ayse.get("/api/raporlar").json() if r["id"] == rid)
    assert satir["owner"] == "Genel Müdür", satir
    # zamanlama "sahip" + Gelen "kurulan"
    z = _zamanla(a, alicilar=[{"tur": "kullanici", "id": kur["ids"]["ayse"]}])
    _geri_al(kur["db"], z["id"])
    P.vadesi_gelenler(datetime.now() + YARIN)
    g = ayse.get("/api/raporlar/gelen").json()["kayitlar"][0]
    assert g["kurulan"] == "Genel Müdür"
    zl = a.get("/api/raporlar/zamanlamalar").json()
    assert next(x for x in zl if x["id"] == z["id"])["sahip"] == "Genel Müdür"
    # ad sonradan değişirse Gelen satırı güncel adı gösterir (anlık çözüm, kayıtta ad saklı kalsa da)
    assert _ad_ver(a, kur["ids"]["admin"], "Yeni Ad").status_code == 200
    assert ayse.get("/api/raporlar/gelen").json()["kayitlar"][0]["kurulan"] == "Yeni Ad"
    # görünen ad boşsa alıcıya sahibin kullanıcı adı DÖNMEZ ("Size paylaşıldı"); sahibine kullanıcı adı
    assert _ad_ver(a, kur["ids"]["admin"], "").status_code == 200
    assert next(r for r in ayse.get("/api/raporlar").json() if r["id"] == rid)["owner"] is None
    assert next(r for r in a.get("/api/raporlar").json() if r["id"] == rid)["owner"] == "admin"


# ═══ Zamanlanmış koşu denetim kaydı ════════════════════════════════════════════════════════════════════════════════

def _izleyici_gizli(kur, ad, firmalar):
    uid = D._izleyici_ac(kur["admin"], ad, firmalar)
    from tests.test_firma_yetki_detektor import _gizli_ekranlari_ac
    _gizli_ekranlari_ac(kur["admin"], uid)
    return uid


def test_zamanlanmis_kosu_alici_adina_bakti_kaydi_dusmez(kur):
    a = kur["admin"]
    uid = _izleyici_gizli(kur, "gizli_alici", [D.A, D.B])
    c = _db(kur)
    once = c.execute("SELECT COALESCE(MAX(id), 0) FROM audit_log").fetchone()[0]
    z = _zamanla(a, hazir_id="kural-disi", alicilar=[{"tur": "kullanici", "id": uid}])
    _geri_al(kur["db"], z["id"])
    P.vadesi_gelenler(datetime.now() + YARIN)
    rows = c.execute("SELECT user_id, username, action, target, detail FROM audit_log WHERE id > ?", (once,)).fetchall()
    c.close()
    assert not [x for x in rows if x[0] == uid], rows             # alıcı bakmadı — onun adına kayıt yok
    assert not [x for x in rows if x[2] == "yonetici_goster"], rows
    kosu = [x for x in rows if x[2] == "zamanlanmis_kosu"]
    assert len(kosu) == 1, rows                                   # tek kayıt / koşu-alıcı
    assert kosu[0][0] == kur["ids"]["admin"] and kosu[0][3] == "gizli_alici"
    d = json.loads(kosu[0][4])
    assert d["zamanlama_id"] == z["id"] and d["alici_id"] == uid and d["vade"] and d["sonuc"]
    assert "yonetici_goster" in d.get("kaynak_eylemleri", []), d
    # ikinci koşu (aynı vade) alıcıya yeniden üretmez → yeni kayıt da yok
    P.vadesi_gelenler(datetime.now() + YARIN)
    c = _db(kur)
    assert c.execute("SELECT COUNT(*) FROM audit_log WHERE id > ? AND action = 'zamanlanmis_kosu'",
                     (once,)).fetchone()[0] == 1
    c.close()


def test_zamanlama_baglam_anahtari_istekten_sokulamaz(kur):
    """Oturumdan gelen kullanıcı `_zamanlama` taşımaz: sorgu/başlık/çerezle verilse de kayıt bastırılmaz."""
    uid = _izleyici_gizli(kur, "gizli_bakan", [D.A, D.B])
    izl = _istemci("gizli_bakan", "Gizli-Sifre-2026")
    izl.cookies.set("_zamanlama", "1")
    c = _db(kur)
    once = c.execute("SELECT COALESCE(MAX(id), 0) FROM audit_log").fetchone()[0]
    r = izl.get("/api/raporlar/hazir/kural-disi", params={"_zamanlama": "1"}, headers={"_zamanlama": "1"})
    assert r.status_code == 200
    rows = c.execute("SELECT user_id, action FROM audit_log WHERE id > ?", (once,)).fetchall()
    c.close()
    assert (uid, "yonetici_goster") in rows, rows
    assert not [x for x in rows if x[1] == "zamanlanmis_kosu"], rows


# ═══ Kapsam boş ═══════════════════════════════════════════════════════════════════════════════════════════════════

def test_kapsam_bos_hazir_rapor_sutun_yukle_demez(kur):
    c = _db(kur)
    c.execute("INSERT INTO companies(id, code, name) VALUES (99, 'Z99', 'Bos Firma')")
    c.commit()
    c.close()
    _kullanici(kur["admin"], "cci", _profil(kur["admin"], "Firma Z", [99]))
    cci = _istemci("cci", "Cci-Sifre-2026")
    b = cci.get(f"/api/raporlar/hazir/{HAZIR}").json()
    t = json.dumps(b, ensure_ascii=False)
    assert "Şu sütunu yükle" not in t, b["cevap"]
    assert b["cevap"] == "Bu kapsamda veri yok", b["cevap"]
    assert all(s["deger"] is None for s in b["sayilar"])
    kat = cci.get("/api/raporlar/katalog").json()["konular"]
    satir = next(x for k in kat for x in k["raporlar"] if x["id"] == HAZIR)
    assert satir["kilit"] == "Bu kapsamda veri yok", satir
    # gerçekten yüklenmemiş sütun kapsam boşken de "şu sütunu yükle" der (kilit korunur)
    tum = kur["admin"].get("/api/raporlar/katalog").json()["konular"]
    gercek = {x["id"]: x["kilit"] for k in tum for x in k["raporlar"] if x["kilit"]}
    assert gercek and all(v.startswith("Şu sütunu yükle") for v in gercek.values())
    bizim = {x["id"]: x["kilit"] for k in kat for x in k["raporlar"]}
    for rid, metin in gercek.items():
        if rid in bizim:
            assert bizim[rid] == metin, (rid, bizim[rid])
    # Yönetici aynı raporu tüm kapsamda görür: kilit yok (sütun yüklü)
    assert kur["admin"].get(f"/api/raporlar/hazir/{HAZIR}").json()["kilit"] is None


def test_gorunen_ad_taklit_ve_gorunmez_reddedilir(kur):
    """DENETIM-KUCUK1 B1/B2: başka kullanıcının görünen adı ya da kullanıcı adı (büyük/küçük, NFKC), alfabe karışımı
    ("аdmin" Kiril а), görünmez harf (Hangul dolgu, Braille boşluğu), satır ayırıcı reddedilir; kendi adını korumak serbest."""
    a, ids = kur["admin"], kur["ids"]
    assert _ad_ver(a, ids["ayse"], "Ali").status_code == 200
    assert _ad_ver(a, ids["mert"], "ali").status_code == 400            # başkasının görünen adı
    assert _ad_ver(a, ids["mert"], "ADMIN").status_code == 400          # başkasının kullanıcı adı
    assert _ad_ver(a, ids["mert"], "аdmin").status_code == 400     # Kiril а + Latin
    for ad in ("ㅤ", "⠀", "Ali Veli", "ﾠᅟ"):
        assert _ad_ver(a, ids["mert"], ad).status_code == 400, ad
    assert _ad_ver(a, ids["ayse"], "Ali").status_code == 200            # kendi adı
    assert _ad_ver(a, ids["mert"], "Мерт").status_code == 200           # tek alfabe Kiril serbest
