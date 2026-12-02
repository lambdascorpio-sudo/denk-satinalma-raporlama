"""Tur 77 yetki kapanış paketi: hariç tutma kuralı sızıntısı · Excel tesis notu · geri alma komutu · firma birleşmesinde
tesis izni. Uydurma fixture; gerçek veri yok."""
import io
import json
import os
import sqlite3
import subprocess
import sys

import openpyxl
import pytest

from app import yetki_profili as YP
from app.database import TesisKapsami, gecici_kapsam, get_db, tesis_kalem_yuklemi, tesis_kapsami_ayarla
from app.services import backup, birlestir as BR, haric_tutma as HT
from scripts import tesis_geri_alma as GA
from tests.test_tesis_duzeltme import (_birlestir, _birlestirmeyi_geri_al, _firma_id, _kurulum_d2, _profil, _profil_durumu,
                                       _sor, _tek, _tesis_goruntusu, _tesisli_yukle, _uc_turde_yukle, _ayni_koda_indir,
                                       _tesis_id, _yaz, _goc_oncesine_cevir, _yedek)
from tests.test_tesis_yetki_cekirdek import A, A1, A2, B, B1, SADECE_A1, _kisitli, api  # noqa: F401 (api: fikstür)

KOK = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
ACIKLAMA = "GIZLIACIKLAMA uydurma not"


def _kural(db, firma, duzey, hedef, ad, kod=None):
    return _yaz(db, "INSERT INTO hesap_haric_kurallari(firma_id, duzey, hedef_id, hedef_ad, hedef_kod, neden, aciklama) "
                    "VALUES(?, ?, ?, ?, ?, 'diger', ?)", firma, duzey, hedef, ad, kod, ACIKLAMA)


def _kalem(db, siparis, urun):
    return _tek(db, "SELECT id FROM order_items WHERE order_id=? AND product_id=?", siparis, urun)


def _gorunen(kapsam):
    conn = get_db()
    try:
        tesis_kapsami_ayarla(kapsam)
        return sorted(k["hedef_ad"] for k in HT.etkin_kurallar(conn))
    finally:
        tesis_kapsami_ayarla(None)
        conn.close()


# ── 1. Hariç tutma kuralı ─────────────────────────────────────────────────

def test_kural_baska_tesis_adi_kisitli_kullanici_yanitina_girmez(api, db_path):
    _kural(db_path, A, "kalem", _kalem(db_path, 1, 2), "GIZLIKALEM", "ESKI-KOD-K")     # bayat kod: uyarı bloğuna düşerdi
    _kural(db_path, None, "urun", 2, "GIZLIURUNTUM", "ESKI-KOD-U")
    _kural(db_path, A, "urun", 2, "GIZLIURUNFIRMA", "ESKI-KOD-F")
    _kural(db_path, A, "kalem", 999999, "GIZLIYOKKALEM")
    iz, _u, _p = _kisitli(api, "izle_a1", [A], tesisler=[A1], tesis_firmalari=[])
    r = iz.get("/api/analiz/fiyat")
    assert r.status_code == 200
    for sizinti in ("GIZLIKALEM", "GIZLIURUNTUM", "GIZLIURUNFIRMA", "GIZLIYOKKALEM", "ESKI-KOD", "GIZLIACIKLAMA"):
        assert sizinti not in r.text, sizinti
    assert (r.json()["basis"].get("kalici_kural") or {}).get("uyari") is None


def test_kural_gorunur_kalem_ve_urun_kurali_kalir(api, db_path):
    _kural(db_path, A, "kalem", _kalem(db_path, 1, 1), "KALEM-A1")
    _kural(db_path, A, "urun", 1, "URUN-A-FIRMASI")
    _kural(db_path, None, "urun", 1, "URUN-TUM")
    _kural(db_path, B, "urun", 1, "URUN-B-FIRMASI")     # ürün B firmasında da var ama okuyucu oradaki kalemi görmüyor
    _kural(db_path, A, "kalem", _kalem(db_path, 1, 2), "KALEM-A2")
    assert _gorunen(SADECE_A1) == ["KALEM-A1", "URUN-A-FIRMASI", "URUN-TUM"]


def test_kural_atanmamis_kalem_atanmamis_firma_kuralina_bagli(api, db_path):
    _kural(db_path, A, "kalem", _kalem(db_path, 3, 3), "KALEM-BOS")
    _kural(db_path, None, "urun", 3, "URUN-BOS")
    assert _gorunen(SADECE_A1) == []
    assert _gorunen(TesisKapsami(frozenset({A1}), frozenset({A}))) == ["KALEM-BOS", "URUN-BOS"]
    assert _gorunen(TesisKapsami(frozenset({A1}), frozenset({B}))) == []


def test_kural_urun_yalniz_gorunur_teklifte_geciyorsa_kalir_hesap_kaymaz(api, db_path):
    _kural(db_path, None, "urun", 3, "URUN-TEKLIF")
    assert _gorunen(SADECE_A1) == []
    _yaz(db_path, "INSERT INTO quotes(rfq_no, supplier_id, company_id, product_id, price, quantity, currency, quote_date, "
                  "tesis_id) VALUES('RFQ-U3', 1, ?, 3, 10, 1, 'TRY', '2025-02-01', ?)", A, A1)
    assert _gorunen(SADECE_A1) == ["URUN-TEKLIF"]
    assert _gorunen(TesisKapsami(frozenset({A2}), frozenset())) == []


def test_kural_tesis_kisiti_yokken_liste_degismez(api, db_path):
    _kural(db_path, A, "kalem", _kalem(db_path, 1, 2), "KALEM-A2")
    _kural(db_path, None, "urun", 2, "URUN-TUM")
    _kural(db_path, A, "kalem", 999999, "KALEM-YOK")
    assert _gorunen(None) == ["KALEM-A2", "KALEM-YOK", "URUN-TUM"]


def test_kural_gizlenen_kural_gorunur_kalemle_eslesmez_hesap_degismez(api, db_path):
    _kural(db_path, A, "kalem", _kalem(db_path, 1, 2), "KALEM-A2")
    _kural(db_path, None, "urun", 2, "URUN-A2")
    conn = get_db()
    try:
        tum = HT.etkin_kurallar(conn, tum=True)
        tesis_kapsami_ayarla(SADECE_A1)
        assert HT.etkin_kurallar(conn) == []
        tesis_kapsami_ayarla(None)
        sql, prm = HT.disla_sql(HT.kural_kosullari(tum))
        k_prm = []
        k = tesis_kalem_yuklemi(SADECE_A1, "oi", k_prm)
        kosul = sql.replace(" AND NOT ", "", 1)
        n = conn.execute(f"SELECT COUNT(*) FROM main.order_items oi JOIN main.purchase_orders po ON po.id = oi.order_id "
                         f"WHERE ({k}) AND {kosul}", k_prm + prm).fetchone()[0]
        assert n == 0
    finally:
        tesis_kapsami_ayarla(None)
        conn.close()


# ── 2. Excel notu ─────────────────────────────────────────────────────────

def _excel_notlari(iz):
    r = iz.get("/api/bulgular/excel")
    assert r.status_code == 200, r.text[:200]
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    return [str(h.value) for ws in wb.worksheets for s in ws.iter_rows() for h in s if h.value is not None]


def test_excel_tesis_kisitli_dosya_tesis_sayisini_ad_vermeden_soyler(api):
    iz, _u, _p = _kisitli(api, "izle_a1", [A], tesisler=[A1, A2], tesis_firmalari=[])
    notlar = _excel_notlari(iz)
    satir = [n for n in notlar if "Tesis yetkisi" in n]
    assert satir and "2 tesis" in satir[0] and "atanmamış" not in satir[0]
    assert "TESISA1ADI" not in satir[0] and "TESISA2ADI" not in satir[0]


def test_excel_atanmamis_acik_notta_yazar_firma_kisitlida_tesis_notu_yok(api):
    iz, _u, _p = _kisitli(api, "izle_a1", [A], tesisler=[A1],
                          tesis_firmalari=[{"company_id": A, "tum": False, "atanmamis": True}])
    satir = [n for n in _excel_notlari(iz) if "Tesis yetkisi" in n]
    assert satir and "1 tesis" in satir[0] and "atanmamış" in satir[0]
    assert not [n for n in _excel_notlari(api) if "Tesis yetkisi" in n]


# ── 3. Geri alma komutu ───────────────────────────────────────────────────

def _yedekler():
    return [b["reason"] for b in backup.list_backups()]


def _baslik_durumu(db):
    return (_sor(db, "SELECT id, tesis_id, tesis_durumu FROM purchase_orders ORDER BY id"),
            _sor(db, "SELECT id, tesis_id, tesis_durumu FROM requisitions ORDER BY id"))


def _ayar(db):
    return _sor(db, "SELECT value FROM settings WHERE key='tesis_geri_alma'")


def _hepsi(db):
    return _profil_durumu(db), _sor(db, "SELECT * FROM access_profile_companies ORDER BY 1, 2"), _ayar(db), _baslik_durumu(db)


def _kur_geri_alma(api, db_path):
    iz, _u, pid = _kisitli(api, "izle_a1", [A], tesisler=[A1], tesis_firmalari=[])
    tum_f = _profil(db_path, ad="Uyd Tum Firma")
    _yaz(db_path, "UPDATE access_profiles SET tum_firmalar=1 WHERE id=?", tum_f)
    bos = _profil(db_path, ad="Uyd Zaten Bos")
    kisitsiz = _yaz(db_path, "INSERT INTO access_profiles(name, builtin, tum_firmalar, tum_tesisler) "
                             "VALUES('Uyd Kisitsiz', 'ozel', 0, 1)")
    _yaz(db_path, "INSERT INTO access_profile_companies(profile_id, company_id) VALUES(?, ?)", kisitsiz, A)
    return iz, pid, tum_f, bos, kisitsiz


def test_geri_alma_hazirla_kuru_hic_yazmaz(api, db_path):
    _kur_geri_alma(api, db_path)
    once, yedek = _hepsi(db_path), _yedekler()
    s = GA.calistir("hazirla", db_path)
    assert s["kuru"] is True and s["kapatilan_profil"] == 2 and s["yedek"] is None
    assert _hepsi(db_path) == once and _yedekler() == yedek


def test_geri_alma_hazirla_fail_closed_kayit_yedek_ve_iki_kez_guvenli(api, db_path):
    iz, pid, tum_f, bos, kisitsiz = _kur_geri_alma(api, db_path)
    assert "UYD-" in iz.get("/api/orders/").text
    izin_once = _sor(db_path, "SELECT * FROM access_profile_tesisler ORDER BY 1, 2")
    s = GA.calistir("hazirla", db_path, uygula=True)
    assert s["kapatilan_profil"] == 2 and s["yedek"] and "tesis-geri-alma-hazirla" in _yedekler()
    assert _sor(db_path, "SELECT tum_firmalar FROM access_profiles WHERE id IN (?, ?) ORDER BY id", pid, tum_f) == [(0,), (0,)]
    assert _sor(db_path, "SELECT profile_id FROM access_profile_companies WHERE profile_id IN (?, ?)", pid, tum_f) == []
    assert _sor(db_path, "SELECT company_id FROM access_profile_companies WHERE profile_id=?", kisitsiz) == [(A,)]
    assert _sor(db_path, "SELECT * FROM access_profile_tesisler ORDER BY 1, 2") == izin_once
    kayit = json.loads(_ayar(db_path)[0][0])["profiller"]
    assert kayit[str(pid)] == {"tum_firmalar": 0, "firmalar": [A]} and kayit[str(tum_f)] == {"tum_firmalar": 1, "firmalar": []}
    assert str(bos) not in kayit and str(kisitsiz) not in kayit
    assert "UYD-" not in iz.get("/api/orders/").text
    conn = sqlite3.connect(db_path)      # eski kod: tum_tesisler'i bilmez, yalnız firma kapsamına bakar; o da boş
    try:
        assert conn.execute("SELECT tum_firmalar, (SELECT COUNT(*) FROM access_profile_companies c WHERE c.profile_id=p.id) "
                            "FROM access_profiles p WHERE id=?", (pid,)).fetchone() == (0, 0)
    finally:
        conn.close()
    sonra, yedek = _hepsi(db_path), _yedekler()
    s2 = GA.calistir("hazirla", db_path, uygula=True)
    assert s2["kapatilan_profil"] == 0 and s2["yazilan"] == 0 and s2["yedek"] is None
    assert _hepsi(db_path) == sonra and _yedekler() == yedek


def test_geri_alma_geri_yukle_profil_birebir_baslik_kalemden_turer_iki_kez_guvenli(api, db_path):
    iz, pid, tum_f, _bos, _k = _kur_geri_alma(api, db_path)
    profil_once = _profil_durumu(db_path), _sor(db_path, "SELECT * FROM access_profile_companies ORDER BY 1, 2")
    GA.calistir("hazirla", db_path, uygula=True)
    # Eski kod dönemi: merge yüklemesi kalemi yeniden yazar, tesis_id boşa düşer; başlık bayat kalır
    _yaz(db_path, "UPDATE order_items SET tesis_id=NULL WHERE order_id=2")
    _yaz(db_path, "UPDATE requisition_items SET tesis_id=NULL WHERE requisition_id=1")
    assert _tek(db_path, "SELECT tesis_durumu FROM purchase_orders WHERE id=2") == "tek"
    assert _tek(db_path, "SELECT tesis_durumu FROM requisitions WHERE id=1") == "tek"
    once = _hepsi(db_path)
    kuru = GA.calistir("geri_yukle", db_path)
    assert kuru["kuru"] is True and kuru["donen_profil"] == 2 and kuru["turetilen_siparis"] == 1
    assert kuru["turetilen_talep"] == 1 and _hepsi(db_path) == once
    s = GA.calistir("geri_yukle", db_path, uygula=True)
    assert s["donen_profil"] == 2 and s["kayit_silindi"] is True and s["yedek"]
    assert "tesis-geri-alma-geri-yukle" in _yedekler()
    assert (_profil_durumu(db_path), _sor(db_path, "SELECT * FROM access_profile_companies ORDER BY 1, 2")) == profil_once
    assert _ayar(db_path) == []
    assert _sor(db_path, "SELECT tesis_id, tesis_durumu FROM purchase_orders WHERE id=2") == [(None, None)]
    assert _sor(db_path, "SELECT tesis_id, tesis_durumu, tesis_kaynak FROM requisitions WHERE id=1") == [(None, None, "dosya")]
    assert _sor(db_path, "SELECT tesis_id, tesis_durumu FROM purchase_orders WHERE id=1") == [(None, "karisik")]
    assert "UYD-" in iz.get("/api/orders/").text
    sonra, yedek = _hepsi(db_path), _yedekler()
    s2 = GA.calistir("geri_yukle", db_path, uygula=True)
    assert s2["yazilan"] == 0 and s2["yedek"] is None and s2["kayit_silindi"] is False
    assert _hepsi(db_path) == sonra and _yedekler() == yedek


def test_geri_alma_silinmis_profil_ve_firma_komutu_dusurmez(api, db_path):
    _iz, pid, tum_f, _bos, _k = _kur_geri_alma(api, db_path)
    GA.calistir("hazirla", db_path, uygula=True)
    kayit = json.loads(_ayar(db_path)[0][0])
    kayit["profiller"][str(pid)]["firmalar"].append(987654)
    kayit["profiller"]["987653"] = {"tum_firmalar": 1, "firmalar": []}
    _yaz(db_path, "UPDATE settings SET value=? WHERE key='tesis_geri_alma'", json.dumps(kayit))
    s = GA.calistir("geri_yukle", db_path, uygula=True)
    assert s["kayip_profil"] == 1 and s["kayip_firma"] == 1 and s["donen_profil"] == 2
    assert _sor(db_path, "SELECT company_id FROM access_profile_companies WHERE profile_id=?", pid) == [(A,)]


def test_geri_alma_elle_acilan_profil_sayilir_kayit_esas(api, db_path):
    _iz, pid, _t, _b, _k = _kur_geri_alma(api, db_path)
    GA.calistir("hazirla", db_path, uygula=True)
    _yaz(db_path, "INSERT INTO access_profile_companies(profile_id, company_id) VALUES(?, ?)", pid, B)
    s = GA.calistir("geri_yukle", db_path, uygula=True)
    assert s["degismis_profil"] == 1
    assert _sor(db_path, "SELECT company_id FROM access_profile_companies WHERE profile_id=?", pid) == [(A,)]


def test_geri_alma_yonetici_yerlesik_profili_kapanmaz(api, db_path):
    yon = _tek(db_path, "SELECT id FROM access_profiles WHERE builtin='yonetici'")
    _yaz(db_path, "UPDATE access_profiles SET tum_tesisler=0 WHERE id=?", yon)
    s = GA.calistir("hazirla", db_path, uygula=True)
    assert s["kapatilan_profil"] == 0
    assert _tek(db_path, "SELECT tum_firmalar FROM access_profiles WHERE id=?", yon) == 1


def test_geri_alma_yedek_alinamazsa_yazmaz(api, db_path, monkeypatch, capsys):
    _kur_geri_alma(api, db_path)
    once = _hepsi(db_path)

    def patla(*_a, **_k):
        raise backup.BackupError("uydurma yedek hatası")

    monkeypatch.setattr(GA.backup, "create_backup", patla)
    assert GA.main(["hazirla", "--db", db_path, "--uygula"]) == 2
    assert "hiçbir şey yazılmadı" in capsys.readouterr().err
    assert _hepsi(db_path) == once


def test_geri_alma_db_yolu_parametre_gercek_surec(api, db_path, tmp_path):
    from app import database
    _kur_geri_alma(api, db_path)
    komut = [sys.executable, "-X", "utf8", os.path.join(KOK, "scripts", "tesis_geri_alma.py")]
    ortam = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}

    def kos(*arg):
        return subprocess.run(komut + list(arg), cwd=str(tmp_path), env=ortam, capture_output=True, text=True,
                              encoding="utf-8", timeout=120)

    yok = str(tmp_path / "yok.db")
    r = kos("hazirla", "--db", yok, "--uygula")
    assert r.returncode == 2 and not os.path.exists(yok)
    once = _hepsi(db_path)
    r = kos("hazirla", "--db", db_path)
    assert r.returncode == 0 and json.loads(r.stdout)["kuru"] is True and _hepsi(db_path) == once
    r = kos("hazirla", "--db", db_path, "--uygula")
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["kapatilan_profil"] == 2 and len(_ayar(db_path)) == 1
    assert database.DB_PATH == db_path
    r = kos("geri_yukle", "--db", db_path, "--uygula")
    assert r.returncode == 0 and json.loads(r.stdout)["donen_profil"] == 2 and _ayar(db_path) == []
    assert _hepsi(db_path)[0] == once[0]


def test_geri_alma_sema_yoksa_yazmaz(tmp_path):
    p = tmp_path / "eski.db"
    c = sqlite3.connect(p)
    c.execute("CREATE TABLE access_profiles(id INTEGER PRIMARY KEY)")
    c.commit()
    c.close()
    with pytest.raises(GA.SemaHatasi):
        GA.calistir("hazirla", str(p), uygula=True)


# ── 5. Firma birleşmesinde tesis izni ─────────────────────────────────────

def _goruntu(db):
    return _tesis_goruntusu(db), _profil_durumu(db), _sor(db, "SELECT * FROM access_profile_companies ORDER BY 1, 2")


def _aktif_profil(db, firmalar, tesisler=(), bayrak=None, tum_firmalar=0):
    p = _profil(db, ad="Uyd Aktif", tesisler=tesisler)
    _yaz(db, "UPDATE access_profiles SET tum_firmalar=? WHERE id=?", tum_firmalar, p)
    for f in firmalar:
        _yaz(db, "INSERT INTO access_profile_companies(profile_id, company_id) VALUES(?, ?)", p, f)
    for f, (tum, ata) in (bayrak or {}).items():
        _yaz(db, "INSERT INTO access_profile_tesis_firmalari(profile_id, company_id, tum, atanmamis) VALUES(?, ?, ?, ?)",
             p, f, tum, ata)
    return p


def _derle(db, pid, firmalar=None):
    conn = sqlite3.connect(db)
    try:
        return YP.tesis_kapsami_derle(conn, pid, False, firmalar)
    finally:
        conn.close()


@pytest.mark.parametrize("senaryo", ["tum_yalniz_kalan", "tum_yalniz_birlesen", "tesis_yalniz_kalan", "tesis_yalniz_birlesen",
                                     "tum_firma_tesis_yalniz_kalan"])
def test_birlesme_tek_taraf_izin_kapsami_genisletirdi_atlanir(admin_client, db_path, senaryo):
    ta, tb = _kurulum_d2(admin_client, db_path)
    fa, fb = _firma_id(db_path, "07"), _firma_id(db_path, "7")
    p = _aktif_profil(db_path, [] if senaryo.startswith("tum_firma") else [fa, fb], **{
        "tum_yalniz_kalan": {"bayrak": {fa: (1, 0)}}, "tum_yalniz_birlesen": {"bayrak": {fb: (1, 0)}},
        "tesis_yalniz_kalan": {"tesisler": [ta]}, "tesis_yalniz_birlesen": {"tesisler": [tb]},
        "tum_firma_tesis_yalniz_kalan": {"tesisler": [ta], "tum_firmalar": 1}}[senaryo])
    once = _goruntu(db_path)
    plan = _birlestir(db_path)
    assert plan["birlesen"] == [] and len(plan["atlanan"]) == 1
    assert f"kısmi tesis yetkisi (profil [{p}])" in plan["atlanan"][0]["neden"]
    assert _goruntu(db_path) == once


def test_birlesme_atanmamis_tek_taraf_yalniz_baska_tarafta_bos_kayit_varsa_atlanir(admin_client, db_path):
    _kurulum_d2(admin_client, db_path)
    fa, fb = _firma_id(db_path, "07"), _firma_id(db_path, "7")
    p = _aktif_profil(db_path, [fa, fb], bayrak={fa: (0, 1)})
    _yaz(db_path, "UPDATE quotes SET tesis_id=NULL WHERE company_id=?", fb)     # birleşenin tesisi boş kaydı
    once = _goruntu(db_path)
    plan = _birlestir(db_path)
    assert plan["birlesen"] == [] and f"profil [{p}]" in plan["atlanan"][0]["neden"]
    assert _goruntu(db_path) == once


def test_birlesme_atanmamis_tek_taraf_oteki_tarafta_bos_kayit_yoksa_tasir_geri_alinir(admin_client, db_path):
    _kurulum_d2(admin_client, db_path)
    fa, fb = _firma_id(db_path, "07"), _firma_id(db_path, "7")
    p = _aktif_profil(db_path, [fa, fb], bayrak={fb: (0, 1)})    # kalanda bayrak yok, kalanda tesisi boş kayıt da yok
    once = _goruntu(db_path)
    plan = _birlestir(db_path)
    assert len(plan["birlesen"]) == 1
    kalan = plan["birlesen"][0]["kalan"]["id"]
    assert _derle(db_path, p).atanmamis_firmalar == frozenset({kalan})
    _birlestirmeyi_geri_al(db_path, plan)
    assert _goruntu(db_path) == once


def test_birlesme_farkli_bayrak_neden_icerik_farkli_atlanir_izin_kaybolmaz(admin_client, db_path):
    """Denetçi gözlemi: iki firmada da `access_profile_tesis_firmalari` doluyken atlanan birleşme. Neden: birincil anahtar
    (profile_id, company_id) çakışır, bayraklar farklıysa teke indirmek ya izni düşürür ya genişletir; `_tasi` reddeder."""
    ta, tb = _kurulum_d2(admin_client, db_path)
    fa, fb = _firma_id(db_path, "07"), _firma_id(db_path, "7")
    _aktif_profil(db_path, [fa, fb], tesisler=[ta, tb], bayrak={fa: (0, 0), fb: (0, 1)})
    once = _goruntu(db_path)
    plan = _birlestir(db_path)
    assert plan["birlesen"] == [] and "çakışma içerik farklı: access_profile_tesis_firmalari" in plan["atlanan"][0]["neden"]
    assert _goruntu(db_path) == once


@pytest.mark.parametrize("bayrak", [(1, 0), (0, 1), (0, 0)])
def test_birlesme_ayni_bayrak_birlesir_kapsam_ayni_geri_alma_birebir(admin_client, db_path, bayrak):
    ta, tb = _kurulum_d2(admin_client, db_path)
    fa, fb = _firma_id(db_path, "07"), _firma_id(db_path, "7")
    p = _aktif_profil(db_path, [fa, fb], tesisler=[] if bayrak[0] else [ta, tb], bayrak={fa: bayrak, fb: bayrak})
    once = _goruntu(db_path)
    plan = _birlestir(db_path)
    assert plan["atlanan"] == [] and len(plan["birlesen"]) == 1
    kalan = plan["birlesen"][0]["kalan"]["id"]
    assert _tek(db_path, "SELECT COUNT(*) FROM tesisler") == 1
    k = _derle(db_path, p)
    assert k.ids == frozenset({ta})
    assert k.atanmamis_firmalar == (frozenset({kalan}) if any(bayrak) else frozenset())
    _birlestirmeyi_geri_al(db_path, plan)
    assert _goruntu(db_path) == once


def test_birlesme_farkli_anahtarli_tesis_izinleri_kaybolmaz_geri_alma_birebir(admin_client, db_path):
    _uc_turde_yukle(admin_client, [("1", "A01", "U1", "01", "Örnek A"), ("2", "B01", "U2", "5", "Örnek B")])
    ta, tb = _tesis_id(db_path, "A01", "1"), _tesis_id(db_path, "B01", "5")
    _ayni_koda_indir(db_path, {"A01": "07", "B01": "7"})
    fa, fb = _firma_id(db_path, "07"), _firma_id(db_path, "7")
    yalniz_a = _aktif_profil(db_path, [fa, fb], tesisler=[ta])
    once = _goruntu(db_path)
    plan = _birlestir(db_path)
    assert plan["atlanan"] == [] and len(plan["birlesen"]) == 1
    assert _derle(db_path, yalniz_a).ids == frozenset({ta})    # tb kalana taşındı ama izinsiz: kapsam genişlemedi
    _birlestirmeyi_geri_al(db_path, plan)
    assert _goruntu(db_path) == once


def test_birlesme_tum_tesis_acik_profil_ve_etkisiz_profil_engellemez(admin_client, db_path):
    ta, _tb = _kurulum_d2(admin_client, db_path)
    _profil(db_path, ad="Uyd Etkisiz", tesisler=[ta])     # hiçbir firmaya izni yok: önce de sonra da görmez
    kisitsiz = _yaz(db_path, "INSERT INTO access_profiles(name, builtin, tum_firmalar, tum_tesisler) "
                             "VALUES('Uyd Kisitsiz', 'ozel', 1, 1)")
    assert kisitsiz
    plan = _birlestir(db_path)
    assert plan["atlanan"] == [] and len(plan["birlesen"]) == 1
    assert BR.kismi_tesis_yetkisi(sqlite3.connect(db_path), [plan["birlesen"][0]["kalan"]["id"]]) == []


@pytest.mark.parametrize("taraf", ["kalan", "birlesen"])
def test_birlesme_tek_firmaya_izinli_profil_kapsami_genisletirdi_atlanir(admin_client, db_path, taraf):
    """Profil satırı `user_id` taşımaz; `kismi_yetki` görmüyordu. Yalnız A'ya izinli profil birleşmeyle B'yi görürdü."""
    _kurulum_d2(admin_client, db_path)
    firma = _firma_id(db_path, "07" if taraf == "kalan" else "7")
    p = _aktif_profil(db_path, [firma])
    once = _goruntu(db_path)
    plan = _birlestir(db_path)
    assert plan["birlesen"] == [] and f"kısmi firma yetkisi (profil [{p}])" in plan["atlanan"][0]["neden"]
    assert _goruntu(db_path) == once


# ── Denetim paketi: zamanlanmış gönderim kural sayısı · tesis öncesi yedekten dönüş ──────────────────────────────────

def test_yeni_kural_ozeti_okuyucu_kapsamina_sinirli(api, db_path):
    a1, a2 = _kural(db_path, A, "kalem", _kalem(db_path, 1, 1), "KURALA1"), _kural(db_path, A, "kalem", _kalem(db_path, 1, 2), "KURALA2")
    _kural(db_path, B, "urun", 1, "KURALB")
    _yaz(db_path, "INSERT INTO gelen_raporlar(kullanici_id, zamanlama_id, olusma, baslik, ozet_json) "
                  "VALUES (1, 7, '2000-01-01 08:00:00', 'x', '{}')")

    def ozet(izinli, tesis):
        with gecici_kapsam(izinli, tesis=tesis):
            conn = get_db()
            try:
                return HT.yeni_kural_ozeti(conn, 1, 7)
            finally:
                conn.close()

    assert ozet(None, None)["eklenen"] == 3                     # kısıtsız: eski davranış
    assert ozet([A], None)["eklenen"] == 2 and ozet([B], None)["eklenen"] == 1
    y = ozet([A], SADECE_A1)
    assert y["eklenen"] == 1 and y["metin"] == "Son gönderimden beri 1 kural eklendi", y
    _yaz(db_path, "UPDATE hesap_haric_kurallari SET geri_alma = '2099-01-01 00:00:00' WHERE id = ?", a2)
    assert ozet(None, None)["geri_alinan"] == 1 and ozet([A], SADECE_A1)["geri_alinan"] == 0
    _yaz(db_path, "UPDATE hesap_haric_kurallari SET geri_alma = '2099-01-01 00:00:00' WHERE id = ?", a1)
    assert ozet([A], SADECE_A1)["geri_alinan"] == 1


def _tesis_firma_satiri(db, pid, firma, tum, atanmamis):
    _yaz(db, "INSERT OR REPLACE INTO access_profile_tesis_firmalari(profile_id, company_id, tum, atanmamis) VALUES(?, ?, ?, ?)",
         pid, firma, tum, atanmamis)


def test_tesis_oncesi_yedekten_donus_kisitli_profilin_atanmamis_izni_duser(api, db_path):
    kisitli = _profil(db_path, "UYD-KISITLI", tesisler=[A1])
    kisitsiz = _profil(db_path, "UYD-KISITSIZ")
    _yaz(db_path, "UPDATE access_profiles SET tum_tesisler = 1 WHERE id = ?", kisitsiz)
    _tesis_firma_satiri(db_path, kisitli, A, 0, 1)
    _tesis_firma_satiri(db_path, kisitli, B, 1, 1)          # "tüm tesisler": firmanın tamamı zaten açık, sızıntı değil
    _tesis_firma_satiri(db_path, kisitsiz, A, 0, 1)

    def satirlar():
        return _sor(db_path, "SELECT profile_id, company_id, tum, atanmamis FROM access_profile_tesis_firmalari "
                             "WHERE profile_id IN (?, ?) ORDER BY 1, 2", kisitli, kisitsiz)

    hepsi = satirlar()
    # Tesisli yedek: izin aynen kalır, rapor anahtarı yok
    r = api.post(f"/api/settings/backups/{_yedek(api)}/restore")
    assert r.status_code == 200, r.text[:300]
    assert "_tesis_atanmamis_dustu" not in r.json()["tables"] and satirlar() == hepsi
    # Tesis öncesi yedek: yalnız kısıtlı profilin firmaya özgü "atanmamış" satırı düşer, sayı döner
    ad = _yedek(api)
    _goc_oncesine_cevir(backup.resolve_backup(ad))
    r = api.post(f"/api/settings/backups/{ad}/restore")
    assert r.status_code == 200, r.text[:300]
    assert r.json()["tables"]["_tesis_atanmamis_dustu"] == 1
    assert satirlar() == [x for x in hepsi if not (x[0] == kisitli and x[1] == A)]
