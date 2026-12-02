"""Tur 74 (karar 2026-10-22) — veri tazeliği: gecikme hesabı veri tarihine göre kalır; veri bugünden
`veri_eski_gun` günden eskiyse GET /api/analytics/veri-tazeligi `eski: true` der (Özet + Açık siparişler şeridi).
Veri yoksa ya da eşik 0 ise uyarı yok. Tarihler uydurmadır."""
import sqlite3
from datetime import date, timedelta

from app import ayar_kayit as K
from app.services.analytics import metrikler as M

UC = "/api/analytics/veri-tazeligi"


def _ref(monkeypatch, gun_once):
    deger = None if gun_once is None else (date.today() - timedelta(days=gun_once)).isoformat()
    monkeypatch.setattr(M, "ref_date_firma", lambda conn, firma=None: deger)


def _esik(db_path, v):
    c = sqlite3.connect(db_path)
    c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('veri_eski_gun', ?)", (str(v),))
    c.commit()
    c.close()


def test_esik_asilinca_eski(admin_client, monkeypatch):
    _ref(monkeypatch, 19)
    b = admin_client.get(UC).json()
    assert b["gun"] == 19 and b["esik_gun"] == 7 and b["eski"] is True
    assert b["bugun"] == date.today().isoformat()


def test_esikte_ve_altinda_eski_degil(admin_client, monkeypatch):
    for g in (0, 7):
        _ref(monkeypatch, g)
        assert admin_client.get(UC).json()["eski"] is False


def test_esik_sifir_kapali_ve_ayar_degisir(admin_client, db_path, monkeypatch):
    _ref(monkeypatch, 40)
    _esik(db_path, 0)
    assert admin_client.get(UC).json()["eski"] is False
    _esik(db_path, 30)
    b = admin_client.get(UC).json()
    assert b["esik_gun"] == 30 and b["eski"] is True


def test_veri_yoksa_uyari_yok(admin_client, monkeypatch):
    _ref(monkeypatch, None)
    b = admin_client.get(UC).json()
    assert b["veri_tarihi"] is None and b["gun"] is None and b["eski"] is False


def test_ayar_kayitta_ve_ekranlari_adli():
    kural = next(k for k in K.KURALLAR if ("settings", "veri_eski_gun") in k.yazim)
    assert "Açık siparişler" in str(kural) and "Özet" in str(kural)
    assert M.AYARLAR["veri_eski_gun"][0] == 7
