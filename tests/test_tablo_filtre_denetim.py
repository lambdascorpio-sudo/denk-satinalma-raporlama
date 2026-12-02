"""Z4 — Denetim kaydı sunucu tablo filtresi (`tf`): katalog `denetim`, /api/settings/denetim tf + tablo_ozet, değer listesi.
Yetki: Denetim kaydı YÖNETİCİ tablosudur — uç `require_admin` AYNEN; katalog/değer listesi yönetici değilse 404 (yokluk).
Fixture UYDURMA (gerçek kullanıcı/IP yok)."""
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from tests.test_tablo_filtre import _izleyici

SUTUNLAR = {"zaman", "username", "action", "target", "ip", "ok", "detail"}


def _utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _seed(db_path):
    simdi = datetime.now().astimezone()
    c = sqlite3.connect(db_path)
    try:
        c.execute("DELETE FROM audit_log")
        c.execute("INSERT INTO companies(id, code, name) VALUES(1, 'A1', 'Uyd Firma A')")
        rows = [(_utc(simdi), "uyd_a", "uyd_giris", "t-1", "10.0.0.1", 1, '{"neden": "Çamkıya"}'),
                (_utc(simdi - timedelta(minutes=5)), "uyd_b", "uyd_giris", "t-2", "10.0.0.2", 0, None),
                (_utc(simdi - timedelta(minutes=9)), "uyd_a", "uyd_sil", "t-3", "10.0.0.1", 1, "{}"),
                ("2020-01-15 10:00:00", "uyd_c", "uyd_sil", "t-4", "10.0.0.3", 0, '{"neden": "eski"}')]
        c.executemany("INSERT INTO audit_log(ts, username, action, target, ip, ok, detail) VALUES (?,?,?,?,?,?,?)",
                      rows)
        c.commit()
    finally:
        c.close()


@pytest.fixture
def denetim(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _tf(*xs, **k):
    return [("tf", x) for x in xs] + list(k.items())


def test_katalog_yonetici(denetim):
    r = denetim.get("/api/tablolar/denetim/sutunlar")
    assert r.status_code == 200, r.text
    d = r.json()
    assert {s["anahtar"] for s in d["sutunlar"]} == SUTUNLAR
    tur = {s["anahtar"]: s["tur"] for s in d["sutunlar"]}
    assert tur["zaman"] == "tarih" and tur["action"] == "durum" and tur["ok"] == "durum"   # Tur 62-A5 EK: sonuç kodu


def test_tf_suzer_ve_ozet_verir(denetim):
    r = denetim.get("/api/settings/denetim", params=_tf("action:in:uyd_giris"))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["toplam"] == 2
    assert {k["target"] for k in d["kayitlar"]} == {"t-1", "t-2"}
    assert d["tablo_ozet"]["satir"] == 2 and d["tablo_ozet"]["toplam_satir"] == 4
    assert d["tablo_ozet"]["toplam_try"] is None
    # zaman = yerel saatle (datetime(ts, 'localtime'))
    assert all(isinstance(k["zaman"], str) and len(k["zaman"]) == 19 for k in d["kayitlar"])


def test_tf_eski_suzgecle_birlesir_ve_sayfalar(denetim):
    d = denetim.get("/api/settings/denetim", params=_tf("username:in:uyd_a", boyut=1, sayfa=2)).json()
    assert d["toplam"] == 2 and [k["target"] for k in d["kayitlar"]] == ["t-1"]   # en yeni önce: 1. sayfa t-3
    d = denetim.get("/api/settings/denetim", params=_tf("username:in:uyd_a", basarili="false")).json()
    assert d["toplam"] == 0 and d["tablo_ozet"]["toplam_satir"] == 2


def test_tf_evet_hayir_ve_metin(denetim):
    d = denetim.get("/api/settings/denetim", params=_tf("ok:in:basarisiz")).json()   # Tur 62-A5 EK: tek sonuç tanımı
    assert {k["target"] for k in d["kayitlar"]} == {"t-2", "t-4"}
    d = denetim.get("/api/settings/denetim", params=_tf("detail:icerir:camkiya")).json()   # ham JSON metni, katlamalı
    assert [k["target"] for k in d["kayitlar"]] == ["t-1"]


def test_goreli_tarih_bugune_gore(denetim):
    """Denetim kaydı ERP verisi değil, sistem olayı: göreli tarih referansı BUGÜN (veri tarihi değil)."""
    d = denetim.get("/api/settings/denetim", params=_tf("zaman:son_30:")).json()
    assert {k["target"] for k in d["kayitlar"]} == {"t-1", "t-2", "t-3"}
    d = denetim.get("/api/settings/denetim", params=_tf("zaman:gecen_yil:")).json()
    assert d["toplam"] == 0


def test_deger_listesi(denetim):
    r = denetim.get("/api/tablolar/denetim/degerler", params={"sutun": "action"})
    assert r.status_code == 200, r.text
    assert {v["deger"]: v["sayi"] for v in r.json()["degerler"]} == {"uyd_giris": 2, "uyd_sil": 2}
    r = denetim.get("/api/tablolar/denetim/degerler", params=[("sutun", "action"), ("tf", "username:in:uyd_c")])
    assert {v["deger"]: v["sayi"] for v in r.json()["degerler"]} == {"uyd_sil": 1}


def test_gecersiz_tf_400(denetim):
    assert denetim.get("/api/settings/denetim", params=_tf("yok_sutun:in:x")).status_code == 400
    assert denetim.get("/api/settings/denetim", params=_tf(*["ok:dolu:"] * 31)).status_code == 400


def test_izleyici_denetime_erisemez(denetim):
    iz, _ = _izleyici(denetim, "iz_denetim")
    assert iz.get("/api/tablolar/denetim/sutunlar").status_code == 404
    assert iz.get("/api/tablolar/denetim/degerler", params={"sutun": "action"}).status_code == 404
    assert iz.get("/api/settings/denetim").status_code == 403          # require_admin AYNEN
    assert iz.get("/api/settings/denetim", params=_tf("action:in:uyd_giris")).status_code == 403


def test_yonetici_profili_onizlemesinde_katalog_ve_degerler_404(denetim, db_path):
    """DENETIM-FILTRE B4: ekran kapısı AÇIK ama `require_admin` reddediyor — yönetici "Yönetici" profilini önizlerken
    (etkin yetki = Yönetici profili → ayarlar ekranı açık; önizleme yönetim ucunu kapatır). Katalog / değer listesi
    yalnız tablolar._tablo'daki yönetici kapısıyla 404 olur: o kapı kapatılırsa bu test kırmızıdır."""
    c = sqlite3.connect(db_path)
    try:
        pid = c.execute("SELECT id FROM access_profiles WHERE name = 'Yönetici'").fetchone()[0]
    finally:
        c.close()
    assert denetim.get("/api/tablolar/denetim/sutunlar").status_code == 200       # önizleme dışında yönetici görür
    assert denetim.post("/api/auth/profil-onizle", json={"profile_id": pid}).status_code == 200
    try:
        assert denetim.get("/api/settings/denetim").status_code == 403             # uç require_admin: önizleme reddedilir
        assert denetim.get("/api/tablolar/denetim/sutunlar").status_code == 404
        assert denetim.get("/api/tablolar/denetim/degerler", params={"sutun": "action"}).status_code == 404
    finally:
        denetim.post("/api/auth/profil-onizle/cik")
    assert denetim.get("/api/tablolar/denetim/sutunlar").status_code == 200


def test_degerler_ve_katalog_eski_suzgeci_izler(denetim):
    """DENETIM-FILTRE B5: değer listesi ve katalog sayımı (veri_yok) /api/settings/denetim'in eski süzgecini
    (eylem/kullanici/basarili/baslangic/bitis) AYNI WHERE ile uygular — liste ucuyla aynı satır kümesi."""
    def say(**k):
        r = denetim.get("/api/tablolar/denetim/degerler", params={"sutun": "username", **k})
        assert r.status_code == 200, r.text
        return {v["deger"]: v["sayi"] for v in r.json()["degerler"]}
    assert say() == {"uyd_a": 2, "uyd_b": 1, "uyd_c": 1}
    assert say(eylem="uyd_sil") == {"uyd_a": 1, "uyd_c": 1}
    assert say(basarili="false") == {"uyd_b": 1, "uyd_c": 1}
    assert say(baslangic="2020-01-01", bitis="2020-12-31") == {"uyd_c": 1}
    # liste ucuyla aynı küme
    d = denetim.get("/api/settings/denetim", params={"eylem": "uyd_sil"}).json()
    assert sum(say(eylem="uyd_sil").values()) == d["toplam"]
    # katalog: yalnız uyd_b'nin kaydı (detail boş) görünürken detail veri_yok
    def vy(**k):
        r = denetim.get("/api/tablolar/denetim/sutunlar", params=k)
        assert r.status_code == 200, r.text
        return {x["anahtar"] for x in r.json()["sutunlar"] if x.get("veri_yok")}
    assert "detail" in vy(kullanici="uyd_b")
    assert "detail" not in vy()
