"""Tur 80 (pano yanıtı madde 9 + 4): `pano_ozet.json`. Veriler uydurmadır; canlı `data/` dosyasına bağlanılmaz."""
import json
import logging
import os
import sqlite3
import threading
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import database
from app import filters as F
from app.routers import import_ as imp
from app.services import pano_ozet as P
from app.services.analytics import metrikler as M
from app.services.analytics.grup_ici import grup_ici_alim_tutari
from tests.test_tesis_cekirdek import SIPARIS_BASLIK, SIPARIS_ESLEME, _yukle

ADLAR = {"toplam_harcama", "firma_sayisi", "acik_kalem", "gecikmis_kalem", "tasarruf", "kur_durumu", "grup_ici_alim",
         "firma_tazeligi", "en_eski_firma", "cari_durumu"}
BASLIK = SIPARIS_BASLIK + ["Sipariş Tarihi"]
ESLEME = {**SIPARIS_ESLEME, "order_date": len(SIPARIS_BASLIK)}


def _gun(n):
    return (date.today() - timedelta(days=n)).isoformat()


def _siparisler(c, satirlar):
    """satirlar: (no, firma, tutar, kaç gün önce). Olağan içe aktarma yolundan."""
    return _yukle(c, [[no, firma, f"Uydurma Ted {no}", f"U{no}", f"Uydurma Urun {no}", "1", str(t), str(t), _gun(g)]
                      for no, firma, t, g in satirlar], BASLIK, ESLEME)


def _sql(db_path, sorgu, *p):
    k = sqlite3.connect(db_path)
    k.execute(sorgu, p)
    k.commit()
    k.close()


def _kalem(db_path, no, **alanlar):
    kume = ", ".join(f"{a} = ?" for a in alanlar)
    _sql(db_path, f"UPDATE order_items SET {kume} WHERE order_id IN (SELECT id FROM purchase_orders WHERE order_no = ?)",
         *alanlar.values(), no)


def _ozet():
    k = database.get_db()
    try:
        return P.ozet_uret(k)["metrikler"]
    finally:
        k.close()


def _firma_id(db_path, kod):
    k = sqlite3.connect(db_path)
    try:
        return k.execute("SELECT id FROM companies WHERE code = ?", (kod,)).fetchone()[0]
    finally:
        k.close()


def _sozlesme_tam(m):
    assert set(m) == ADLAR
    for ad, x in m.items():
        assert {"deger", "durum", "kapsam", "veri_tarihi", "neden"} <= set(x), ad
        assert x["durum"] in (P.GECERLI, P.UYARILI, P.OLCULEMIYOR, P.ENGELLI), ad
        if x["durum"] in (P.OLCULEMIYOR, P.ENGELLI):
            assert x["deger"] is None, ad


def _is_bitir():
    t = P._IS["parcacik"]
    if t is not None:
        t.join(120)
        assert not t.is_alive()


@pytest.fixture
def tetik_acik(monkeypatch):
    """conftest'in kapattığı bayrak açılır; analiz ısıtması ayrı iştir, burada koşmaz."""
    monkeypatch.setattr(imp, "ANALIZ_ISITMA", True)
    monkeypatch.setattr(imp, "analiz_isit_baslat", lambda *a, **k: None)
    monkeypatch.setitem(P._IS, "kirli", False)
    monkeypatch.setitem(P._IS, "parcacik", None)


def _sayac(monkeypatch):
    n = {"tetik": 0}

    def say():
        n["tetik"] += 1
    monkeypatch.setattr(P, "tetikle", say)
    return n


# ─── Sözleşme: boş veri, 0 değil ──────────────────────────────────────────────────────────────────────────────────────
def test_bos_veri_her_metrik_null_olculemiyor(admin_client, db_path):
    m = _ozet()
    _sozlesme_tam(m)
    for ad, x in m.items():
        assert x["deger"] is None and x["deger"] != 0, ad
        assert x["durum"] == P.OLCULEMIYOR, ad
        assert x["neden"], ad


def test_ozet_kokunde_uretim_zamani_ve_kapsam(admin_client, db_path):
    k = database.get_db()
    o = P.ozet_uret(k)
    k.close()
    assert o["kapsam"] == "tum_firmalar" and o["surum"] == P.SURUM and o["uretim_zamani"]


# ─── Mevcut uçla aynı sayı ─────────────────────────────────────────────────────────────────────────────────────────────
def test_sayilar_mevcut_uclarla_ayni(admin_client, db_path):
    _siparisler(admin_client, [("S-1", "K01", 100, 2), ("S-2", "K01", 250, 3), ("S-3", "K02", 400, 60), ("S-4", "K02", 50, 61),
                               ("S-5", "K01", 75, 4)])
    for no in ("S-1", "S-2", "S-3", "S-4"):
        _kalem(db_path, no, delivery_status="OK", stock_entry_date=_gun(1), promised_date=_gun(5))
    _kalem(db_path, "S-5", delivery_status="Hiç", promised_date=_gun(30))
    m = _ozet()
    _sozlesme_tam(m)
    kpi = admin_client.get("/api/analytics/kpis").json()
    acik = admin_client.get("/api/acik-siparisler/").json()
    firmalar = admin_client.get("/api/analytics/companies").json()
    taze = admin_client.get("/api/analytics/veri-tazeligi").json()
    assert m["toplam_harcama"]["deger"] == kpi["total_spend"] == 875
    assert m["acik_kalem"]["deger"] == acik["acik"]["acik_kalem"] == 1
    assert m["acik_kalem"]["durum"] == P.GECERLI          # onay tarihi yüklü değil: sayı ona dayanmaz, engellenmez
    assert m["gecikmis_kalem"]["deger"] == acik["kuyruklar"]["gecikmis"]["sayi"] == 1
    assert m["firma_sayisi"]["deger"] == sum(1 for f in firmalar if f["order_count"]) == 2
    assert m["en_eski_firma"]["deger"] == taze["en_eski_firma"]["firma"]
    assert m["en_eski_firma"]["kapsam"]["gun"] == taze["en_eski_firma"]["gun"]
    assert m["toplam_harcama"]["veri_tarihi"] == taze["veri_tarihi"]
    k = database.get_db()
    g = grup_ici_alim_tutari(k)
    k.close()
    assert (m["grup_ici_alim"]["deger"], m["grup_ici_alim"]["durum"]) == (g["deger"], g["durum"])
    assert m["grup_ici_alim"]["deger"] is None


def test_iptal_kalem_harcamaya_ve_kur_ozetine_girmez(admin_client, db_path):
    _siparisler(admin_client, [("S-1", "K01", 100, 2), ("S-2", "K01", 200, 2)])
    assert _ozet()["toplam_harcama"]["deger"] == 300
    _kalem(db_path, "S-2", line_status=M.IPTAL_DEGERI, currency="USD", exchange_rate=0.5)
    m = _ozet()
    assert m["toplam_harcama"]["deger"] == 100 == admin_client.get("/api/analytics/kpis").json()["total_spend"]
    assert m["toplam_harcama"]["kapsam"]["kalem"] == 1 and m["toplam_harcama"]["kapsam"]["iptal_haric_kalem"] == 1
    assert m["kur_durumu"]["deger"] == 0 and m["kur_durumu"]["kapsam"]["doviz_kalem"] == 0


def test_yalniz_iptal_kalemde_harcama_null(admin_client, db_path):
    _siparisler(admin_client, [("S-1", "K01", 100, 2)])
    _kalem(db_path, "S-1", line_status=M.IPTAL_DEGERI)
    x = _ozet()["toplam_harcama"]
    assert x["deger"] is None and x["durum"] == P.OLCULEMIYOR


def test_teslim_sutunu_yoksa_acik_kalem_engelli_sayi_yazmaz(admin_client, db_path):
    """Stok ve teslim yüklenmemişse her kalem 'açık' görünür; o sayı panoya geçmez."""
    _siparisler(admin_client, [("S-1", "K01", 100, 2)])
    m = _ozet()
    assert m["acik_kalem"]["deger"] is None and m["acik_kalem"]["durum"] == P.ENGELLI and m["acik_kalem"]["neden"]
    assert m["gecikmis_kalem"]["deger"] is None and m["gecikmis_kalem"]["durum"] == P.ENGELLI


# ─── Kur (madde 4) ────────────────────────────────────────────────────────────────────────────────────────────────────
def test_kur_durumu_mevcut_kurali_ozetler_sabit_aralik_yok(admin_client, db_path):
    _siparisler(admin_client, [(f"S-{i}", "K01", 100, 2) for i in range(1, 8)])
    for no, kur in (("S-1", 30.0), ("S-2", 31.0), ("S-3", 32.0), ("S-4", 2.0), ("S-5", 0.87), ("S-6", None)):
        _kalem(db_path, no, currency="USD", exchange_rate=kur)
    x = _ozet()["kur_durumu"]
    assert x["deger"] == 2 and x["durum"] == P.UYARILI
    assert x["kapsam"]["supheli_toplama_giren"] == 1      # 2,0: medyandan 5 kat uzak, toplama girer
    assert x["kapsam"]["supheli_toplama_girmeyen"] == 1   # 0,87: kur_gecerli değil, toplama girmez
    assert x["kapsam"]["kur_yok_kalem"] == 1 and x["kapsam"]["doviz_kalem"] == 6
    toplam = admin_client.get("/api/analytics/kpis").json()["total_spend"]
    assert toplam == 100 * (30 + 31 + 32 + 2) + 100
    assert x["kapsam"]["supheli_tl"] == 200
    assert x["kapsam"]["harcama_payi_pct"] == pytest.approx(200 / toplam * 100, abs=1e-5)


def test_tum_kalem_tl_ise_kur_olcumu_gercek_sifir(admin_client, db_path):
    _siparisler(admin_client, [("S-1", "K01", 100, 2)])
    x = _ozet()["kur_durumu"]
    assert x["deger"] == 0 and x["durum"] == P.GECERLI and x["kapsam"]["harcama_payi_pct"] == 0


# ─── Tazelik ve cari ──────────────────────────────────────────────────────────────────────────────────────────────────
def test_firma_tazeligi_eski_firmayi_sayar(admin_client, db_path):
    _siparisler(admin_client, [("S-1", "K01", 100, 1), ("S-2", "K02", 100, 100)])
    m = _ozet()
    assert m["firma_tazeligi"]["deger"] == 1 and m["firma_tazeligi"]["durum"] == P.UYARILI
    assert len(m["firma_tazeligi"]["kapsam"]["firmalar"]) == 2
    assert m["en_eski_firma"]["durum"] == P.UYARILI and m["en_eski_firma"]["kapsam"]["gun"] == 100
    assert m["en_eski_firma"]["veri_tarihi"] == _gun(100)


def test_esik_kapaliyken_tazelik_olculemez(admin_client, db_path, monkeypatch):
    _siparisler(admin_client, [("S-1", "K01", 100, 1)])
    asil = M.ayar
    monkeypatch.setattr(M, "ayar", lambda c, a: 0 if a == "veri_eski_gun" else asil(c, a))
    x = _ozet()["firma_tazeligi"]
    assert x["deger"] is None and x["durum"] == P.OLCULEMIYOR


def test_cari_durumlari(admin_client, db_path):
    _siparisler(admin_client, [("S-1", "K01", 100, 1)])
    a = _firma_id(db_path, "K01")
    assert _ozet()["cari_durumu"]["durum"] == P.OLCULEMIYOR
    _sql(db_path, "INSERT INTO ledger_balances (company_id, cari_code, balance_tl, period) VALUES (?, 'C1', NULL, '2026-10-03')", a)
    x = _ozet()["cari_durumu"]
    assert x["deger"] is None and x["durum"] == P.OLCULEMIYOR
    _sql(db_path, "UPDATE ledger_balances SET balance_tl = 0")
    x = _ozet()["cari_durumu"]
    assert x["deger"] == 0 and x["durum"] == P.GECERLI and x["veri_tarihi"] == "2026-10-03"
    _sql(db_path, "INSERT INTO ledger_balances (company_id, cari_code, balance_tl, period) VALUES (NULL, 'C2', 5, 'latest')")
    x = _ozet()["cari_durumu"]
    assert x["deger"] == 5 and x["durum"] == P.UYARILI and x["kapsam"]["siparis_firmasi_disi_kayit"] == 1


@pytest.mark.parametrize("toplam, beklenen, durum", [
    ({"ad": "x", "tutar": None, "kalem": 0, "kur_yok": 0, "urun": 0, "kural": "k"}, 0.0, P.GECERLI),
    ({"ad": "x", "tutar": None, "kalem": 2, "kur_yok": 2, "urun": 1, "kural": "k"}, None, P.OLCULEMIYOR),
    ({"ad": "x", "tutar": 50.0, "kalem": 2, "kur_yok": 1, "urun": 1, "kural": "k"}, 50.0, P.UYARILI),
    ({"ad": "x", "tutar": 50.0, "kalem": 2, "kur_yok": 0, "urun": 1, "kural": "k"}, 50.0, P.GECERLI),
])
def test_tasarruf_dallari(admin_client, db_path, monkeypatch, toplam, beklenen, durum):
    monkeypatch.setattr(P.T, "tasarruf", lambda c: {"items": [{"product_id": 1}], "toplam_try": toplam})
    monkeypatch.setattr(P, "_kilit_durumu", lambda o, a: None)
    x = _ozet()["tasarruf"]
    assert x["deger"] == beklenen and x["durum"] == durum


def test_tek_metrik_hatasi_digerlerini_dusurmez(admin_client, db_path, monkeypatch, caplog):
    _siparisler(admin_client, [("S-1", "K01", 100, 2)])

    def patla(c):
        raise RuntimeError("uydurma hata")
    monkeypatch.setattr(P.T, "tasarruf", patla)
    with caplog.at_level(logging.ERROR, logger="denk.pano_ozet"):
        m = _ozet()
    assert m["tasarruf"]["deger"] is None and m["tasarruf"]["durum"] == P.ENGELLI
    assert m["tasarruf"]["neden"] == "Hesap hatası: RuntimeError"
    assert m["toplam_harcama"]["deger"] == 100
    assert any("tasarruf" in r.getMessage() for r in caplog.records)


# ─── Yetki bağlamı sızmaz ──────────────────────────────────────────────────────────────────────────────────────────────
def test_kisitli_baglam_sizmaz(admin_client, db_path):
    _siparisler(admin_client, [("S-1", "K01", 100, 2), ("S-2", "K02", 400, 2)])
    b = _firma_id(db_path, "K02")
    k = database.get_db()
    tam = P.ozet_uret(k)["metrikler"]
    assert tam["toplam_harcama"]["deger"] == 500 and tam["firma_sayisi"]["deger"] == 2
    jeton = database._IZINLI.set(frozenset({b}))
    jeton2 = F._ALANLAR.set(())
    try:
        assert P._harcama_satiri(k)["toplam"] == 400       # bağlam gerçekten kısıtlı: korumasız çağrı daralır
        kisitli = P.ozet_uret(k)["metrikler"]
    finally:
        F._ALANLAR.reset(jeton2)
        database._IZINLI.reset(jeton)
        k.close()
    assert kisitli["toplam_harcama"]["deger"] == 500
    assert kisitli["firma_sayisi"]["deger"] == 2
    assert len(kisitli["firma_tazeligi"]["kapsam"]["firmalar"]) == 2


def test_kisitli_baglanti_reddedilir_dosya_yazilmaz(admin_client, db_path, tmp_path):
    _siparisler(admin_client, [("S-1", "K01", 100, 2), ("S-2", "K02", 400, 2)])
    b = _firma_id(db_path, "K02")
    yol = tmp_path / "kisitli.json"
    jeton = database._IZINLI.set(frozenset({b}))
    try:
        k = database.get_db()
    finally:
        database._IZINLI.reset(jeton)
    try:
        with pytest.raises(P.KisitliBaglanti):
            P.yaz(k, str(yol))
    finally:
        k.close()
    assert not yol.exists()


def test_tetik_kisitli_istek_baglamindan_cagrilsa_da_tam_kapsam(admin_client, db_path, tetik_acik):
    _siparisler(admin_client, [("S-1", "K01", 100, 2), ("S-2", "K02", 400, 2)])
    b = _firma_id(db_path, "K02")
    jeton = database._IZINLI.set(frozenset({b}))
    try:
        P.tetikle()
    finally:
        database._IZINLI.reset(jeton)
    _is_bitir()
    o = json.loads(Path(P.varsayilan_yol()).read_text(encoding="utf-8"))
    assert o["metrikler"]["toplam_harcama"]["deger"] == 500


# ─── Atomik yazım ──────────────────────────────────────────────────────────────────────────────────────────────────────
def test_yaz_utf8_ve_gecici_dosya_kalmaz(admin_client, db_path, tmp_path):
    _siparisler(admin_client, [("S-1", "K01", 100, 2)])
    yol = tmp_path / "alt" / "pano_ozet.json"
    k = database.get_db()
    P.yaz(k, str(yol))
    k.close()
    ham = yol.read_bytes()
    o = json.loads(ham.decode("utf-8"))
    _sozlesme_tam(o["metrikler"])
    assert "ı".encode("utf-8") in ham                     # ensure_ascii kapalı: Türkçe harf kaçışsız
    assert [p.name for p in yol.parent.iterdir()] == ["pano_ozet.json"]


def test_yeniden_adlandirma_basarisizsa_eski_dosya_aynen_kalir(admin_client, db_path, tmp_path, monkeypatch):
    yol = tmp_path / "pano_ozet.json"
    k = database.get_db()
    P.yaz(k, str(yol))
    once = yol.read_bytes()
    _siparisler(admin_client, [("S-1", "K01", 100, 2)])

    def red(a, b):
        raise OSError("uydurma disk hatası")
    monkeypatch.setattr(P.os, "replace", red)
    with pytest.raises(OSError):
        P.yaz(k, str(yol))
    k.close()
    assert yol.read_bytes() == once
    assert [p.name for p in tmp_path.glob(".pano_ozet-*")] == []


def test_okuyan_dosyayi_tutarken_kisa_bekleyip_yazar(admin_client, db_path, tmp_path, monkeypatch):
    yol = tmp_path / "pano_ozet.json"
    asil = os.replace
    deneme = {"n": 0}

    def mesgul(a, b):
        deneme["n"] += 1
        if deneme["n"] < 3:
            raise PermissionError("uydurma kilit")
        asil(a, b)
    monkeypatch.setattr(P.os, "replace", mesgul)
    monkeypatch.setattr(P, "_DEGISTIRME_BEKLEME_SN", 0)
    k = database.get_db()
    P.yaz(k, str(yol))
    k.close()
    assert deneme["n"] == 3 and yol.exists()


def test_uretim_tablolara_yazmaz(admin_client, db_path):
    _siparisler(admin_client, [("S-1", "K01", 100, 2)])
    k = database.get_db()
    k.execute("PRAGMA query_only = ON")
    once = k.total_changes
    m = P.ozet_uret(k)["metrikler"]
    assert k.total_changes == once
    k.close()
    assert not [ad for ad, x in m.items() if str(x["neden"]).startswith("Hesap hatası")]


# ─── Tetik ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_basarili_ice_aktarma_bir_kez_tetikler_kuru_calistirma_tetiklemez(admin_client, db_path, tetik_acik, monkeypatch):
    n = _sayac(monkeypatch)
    satir = [["S-1", "K01", "Uydurma Ted", "U1", "Uydurma Urun", "1", "100", "100", _gun(2)]]
    _yukle(admin_client, satir, BASLIK, ESLEME, dry_run=True)
    assert n["tetik"] == 0
    _yukle(admin_client, satir, BASLIK, ESLEME)
    assert n["tetik"] == 1


def test_veri_islemi_tetikler_okuma_tetiklemez(admin_client, db_path, tetik_acik, monkeypatch):
    n = _sayac(monkeypatch)
    admin_client.get("/api/analytics/kpis")
    assert n["tetik"] == 0
    r = admin_client.post("/api/settings/grup-vkn", json={"vkn": "1234567808"})
    assert r.status_code == 200, r.text
    assert n["tetik"] == 1


def test_acilista_bir_kez_tetiklenir(db_path, tetik_acik, monkeypatch):
    from app.main import app
    n = _sayac(monkeypatch)
    with TestClient(app):
        assert n["tetik"] == 1


def test_uretim_hatasi_ice_aktarmayi_dusurmez_loglanir_eski_dosya_kalir(admin_client, db_path, tetik_acik, monkeypatch, caplog):
    yol = Path(P.varsayilan_yol())
    yol.write_text('{"eski": true}', encoding="utf-8")

    def patla(c):
        raise RuntimeError("uydurma hata")
    monkeypatch.setattr(P, "ozet_uret", patla)
    with caplog.at_level(logging.ERROR, logger="denk.pano_ozet"):
        sonuc = _siparisler(admin_client, [("S-1", "K01", 100, 2)])
        _is_bitir()
    assert sonuc.get("ok")
    assert yol.read_text(encoding="utf-8") == '{"eski": true}'
    assert any("üretilemedi" in r.getMessage() for r in caplog.records)


def test_tetik_baslatilamazsa_ice_aktarma_dusmez(admin_client, db_path, tetik_acik, monkeypatch, caplog):
    def patla():
        raise RuntimeError("uydurma hata")
    monkeypatch.setattr(P, "tetikle", patla)
    with caplog.at_level(logging.ERROR, logger="denk.pano_ozet"):
        assert _siparisler(admin_client, [("S-1", "K01", 100, 2)]).get("ok")
    assert any("tetiklenemedi" in r.getMessage() for r in caplog.records)


def test_ice_aktarma_sonrasi_dosya_db_yaninda_guncel(admin_client, db_path, tetik_acik):
    assert os.path.dirname(P.varsayilan_yol()) == os.path.dirname(os.path.abspath(database.DB_PATH))
    _siparisler(admin_client, [("S-1", "K01", 100, 2)])
    _is_bitir()
    o = json.loads(Path(P.varsayilan_yol()).read_text(encoding="utf-8"))
    _sozlesme_tam(o["metrikler"])
    assert o["metrikler"]["toplam_harcama"]["deger"] == 100
    assert not [ad for ad, x in o["metrikler"].items() if str(x["neden"]).startswith("Hesap hatası")]


def test_suren_uretimde_gelen_tetikler_tek_tekrara_iner(db_path, tetik_acik, monkeypatch):
    girdi, birak = threading.Event(), threading.Event()
    n = {"uretim": 0}

    def yavas():
        n["uretim"] += 1
        girdi.set()
        birak.wait(30)
    monkeypatch.setattr(P, "_bir_kez", yavas)
    P.tetikle()
    assert girdi.wait(30)
    for _ in range(5):
        P.tetikle()
    birak.set()
    _is_bitir()
    assert n["uretim"] == 2


# ─── Sınır ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_api_ucu_yok_ve_dosya_depo_disinda():
    from app.main import app
    assert not [r for r in app.routes if "pano" in getattr(r, "path", "").lower().replace("/api/import/paste", "")]
    satirlar = (Path(__file__).resolve().parent.parent / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "data/" in [s.strip() for s in satirlar]


# ─── Tur 80 denetim ──────────────────────────────────────────────────────
def test_gunluk_tetik_gunde_bir_zamanlayici_cagirir_hata_dusurmez(monkeypatch):
    from app.services import rapor_paylasim as RP
    n = _sayac(monkeypatch)
    monkeypatch.setitem(P._IS, "son_gun", "2026-01-01")
    P.gunluk_tetikle(date(2026, 1, 1))
    assert n["tetik"] == 0
    P.gunluk_tetikle(date(2026, 1, 2))
    P.gunluk_tetikle(date(2026, 1, 2))
    assert n["tetik"] == 1

    def patla(*a, **k):
        raise RuntimeError("uydurma")
    cagri = []
    monkeypatch.setattr(RP, "vadesi_gelenler", patla)
    monkeypatch.setattr(P, "gunluk_tetikle", lambda: cagri.append(1))
    RP._tik()
    assert cagri == [1]
    monkeypatch.setattr(P, "gunluk_tetikle", patla)
    RP._tik()                                       # pano hatası zamanlayıcıyı düşürmez


def test_gun_tasiyan_satir_veri_tarihi_de_tasir(admin_client, db_path):
    _siparisler(admin_client, [("S-1", "K01", 100, 40)])
    o = _ozet()
    for f in o["firma_tazeligi"]["kapsam"]["firmalar"]:
        assert f["gun"] == 40 and f["veri_tarihi"] == f["son_tarih"] == _gun(40)
    k = o["en_eski_firma"]["kapsam"]
    assert k["gun"] == 40 and k["veri_tarihi"] == _gun(40) == o["en_eski_firma"]["veri_tarihi"]


def test_cari_toplami_tedarikci_ekraniyla_ayni_donem_satiri_cogalmaz(admin_client, db_path):
    _siparisler(admin_client, [("S-1", "K01", 100, 1)])
    a = _firma_id(db_path, "K01")
    k = sqlite3.connect(db_path)
    sid = k.execute("SELECT id FROM suppliers").fetchone()[0]
    k.close()
    _sql(db_path, "INSERT INTO ledger_balances (supplier_id, company_id, cari_code, balance_tl, period) VALUES (?, ?, 'C1', 70, '2026-09-30')", sid, a)
    _sql(db_path, "INSERT INTO ledger_balances (supplier_id, company_id, cari_code, balance_tl, period) VALUES (?, ?, 'C2', 30, '2026-10-31')", sid, a)
    k = sqlite3.connect(db_path)
    try:
        with pytest.raises(sqlite3.IntegrityError):     # aynı cari + firma ikinci dönemle ikinci satır açamaz: toplam dönem saymaz
            k.execute("INSERT INTO ledger_balances (supplier_id, company_id, cari_code, balance_tl, period) VALUES (?, ?, 'C1', 70, '2026-10-31')", (sid, a))
    finally:
        k.close()
    ekran = [s for s in admin_client.get("/api/suppliers/").json()["data"] if s["id"] == sid][0]["current_balance_tl"]
    assert _ozet()["cari_durumu"]["deger"] == ekran == 100
