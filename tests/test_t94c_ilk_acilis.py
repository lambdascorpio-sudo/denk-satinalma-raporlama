"""Tur 94-C: ilk açılış (kurulum) + örnek veri. Kurulum tamam kontrolü GERÇEK (conftest varsayımı kapalı).
Yerel istek: TestClient Host'u 127.0.0.1:9000; istemci adresi auth.istemci_ip üzerinden ayarlanır (starlette 0.41
TestClient'ı `client=` almaz). Tüm adlar/kodlar UYDURMADIR (kırmızı çizgi 2)."""
import json
import sqlite3
import types

import pytest

from app.services import backup as backup_svc
from tests.test_ice_aktarma import _xlsx_bytes

ILK_ACILIS_GERCEK = True

SIFRE = "Kurulum-Sifre-2026"
AG_IP = "192.168.1.50"
KENDI_IP = "10.0.0.5"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@pytest.fixture
def c(db_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import auth, config
    from app.main import app
    monkeypatch.setattr(config, "_ipv4_adresleri", lambda: [KENDI_IP])
    ip = {"v": "127.0.0.1"}
    monkeypatch.setattr(auth, "istemci_ip", lambda request: ip["v"] if request is not None else None)
    with TestClient(app, base_url="http://127.0.0.1:9000") as istemci:
        istemci.ip = ip
        yield istemci


def _kur(c, **ek):
    body = {"kullanici_adi": "yonetici", "sifre": SIFRE, "sifre_tekrar": SIFRE, "baslangic": "excel",
            "sirket_adi": "Uydurma Sanayi"}
    body.update(ek)
    return c.post("/api/auth/kurulum", json=body)


def _q(db_path, sql, args=()):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def _ekle(conn, tablo, **d):
    """NOT NULL ve varsayılansız sütunlar uydurma değerle doldurulur (yalnız var olma sınanır)."""
    for _cid, ad, tip, notnull, varsayilan, pk in conn.execute(f"PRAGMA table_info({tablo})").fetchall():
        if notnull and varsayilan is None and not pk and ad not in d:
            d[ad] = 1 if any(t in (tip or "").upper() for t in ("INT", "REAL", "NUM")) else "x"
    conn.execute(f"INSERT INTO {tablo}({','.join(d)}) VALUES({','.join('?' * len(d))})", list(d.values()))
    return conn.execute("SELECT last_insert_rowid()").fetchone()[0]


def _durum(c):
    r = c.get("/api/auth/kurulum")
    assert r.status_code == 200, r.text
    return r.json()


def _yedek_sayisi():
    return len(backup_svc.list_backups())


def _giris(c, kullanici="admin", sifre="admin123"):
    return c.post("/api/auth/login", json={"username": kullanici, "password": sifre})


# ── Durum ve mevcut kurulum ──────────────────────────────────────────────────

def test_bos_db_kurulum_bekler_yerelde_adres_doner(c):
    d = _durum(c)
    assert d["tamam"] is False and d["yerel"] is True and isinstance(d["ag_adresleri"], list)
    c.ip["v"] = AG_IP
    d = _durum(c)
    assert d == {"tamam": False, "yerel": False, "ag_adresleri": []}


def _sifre_degismis(conn):
    conn.execute("UPDATE users SET must_change_password=0")


def _siparis(conn):
    fid = _ekle(conn, "companies", code="U01", name="Uydurma Firma")
    _ekle(conn, "purchase_orders", order_no="UY-1", company_id=fid)


def _gercek_yukleme(conn):
    _ekle(conn, "import_runs", kaynak_tur="excel", data_type="orders", dry_run=0)


def _bayrak(conn):
    conn.execute("INSERT INTO settings(key, value) VALUES('kurulum', '{}')")


@pytest.mark.parametrize("kur", [_sifre_degismis, _siparis, _gercek_yukleme, _bayrak],
                         ids=["sifre_degismis", "siparis", "gercek_yukleme", "bayrak"])
def test_mevcut_kurulum_ilk_acilis_gormez(c, db_path, kur):
    conn = sqlite3.connect(db_path)
    kur(conn)
    conn.commit()
    conn.close()
    assert _durum(c) == {"tamam": True, "yerel": False, "ag_adresleri": []}
    assert _kur(c).status_code == 409


def test_kuru_calistirma_kaydi_kurulum_saymaz(c, db_path):
    conn = sqlite3.connect(db_path)
    _ekle(conn, "import_runs", kaynak_tur="excel", data_type="orders", dry_run=1)
    conn.commit()
    conn.close()
    assert _durum(c)["tamam"] is False


# ── Yerel kapı ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("durum", ["ag_ip", "yabanci_host", "origin_uyusmaz"])
def test_yerel_olmayan_kurulum_403(c, durum):
    basliklar = {}
    if durum == "ag_ip":
        c.ip["v"] = AG_IP
    elif durum == "yabanci_host":
        basliklar["host"] = "kotu.example:9000"
    else:
        basliklar["origin"] = "http://kotu.example"
    body = {"kullanici_adi": "yonetici", "sifre": SIFRE, "sifre_tekrar": SIFRE, "baslangic": "excel"}
    r = c.post("/api/auth/kurulum", json=body, headers=basliklar)
    assert r.status_code == 403, r.text
    assert c.get("/api/auth/kurulum", headers=basliklar).json()["yerel"] is False
    c.ip["v"] = "127.0.0.1"
    assert _durum(c)["tamam"] is False


def test_kendi_ipv4_adresi_yerel_sayilir(c):
    c.ip["v"] = KENDI_IP
    assert _durum(c)["yerel"] is True


def test_internet_profili_hic_yerel_degil(monkeypatch):
    from starlette.requests import Request

    from app import auth
    istek = Request({"type": "http", "method": "POST", "path": "/", "client": ("127.0.0.1", 50000),
                     "headers": [(b"host", b"127.0.0.1:9000")]})
    monkeypatch.setattr(auth.config, "_ipv4_adresleri", lambda: [])
    assert auth.yerel_istek_mi(istek) is True
    monkeypatch.setattr(auth.config, "current", lambda: types.SimpleNamespace(profil="internet"))
    assert auth.yerel_istek_mi(istek) is False


def test_origin_ayni_host_kabul(c):
    r = c.post("/api/auth/kurulum", headers={"origin": "http://127.0.0.1:9000"}, json={
        "kullanici_adi": "yonetici", "sifre": SIFRE, "sifre_tekrar": SIFRE, "baslangic": "excel"})
    assert r.status_code == 200, r.text


# ── Kurulum ──────────────────────────────────────────────────────────────────

def test_ikinci_kurulum_409(c):
    assert _kur(c).status_code == 200
    assert _kur(c, kullanici_adi="baska").status_code == 409


@pytest.mark.parametrize("ek", [{"sifre_tekrar": SIFRE + "x"}, {"sifre": "kisa", "sifre_tekrar": "kisa"},
                                {"sifre": "admin123", "sifre_tekrar": "admin123"}],
                         ids=["tekrar_uyusmaz", "kisa", "varsayilan"])
def test_sifre_hatasi_4xx_kurulum_yapilmaz(c, ek):
    r = _kur(c, **ek)
    assert 400 <= r.status_code < 500 and r.status_code != 409, r.text
    assert _durum(c)["tamam"] is False


def test_kurulum_oncesi_agdan_varsayilan_giris_403_yerelden_200(c):
    c.ip["v"] = AG_IP
    assert _giris(c).status_code == 403
    c.ip["v"] = "127.0.0.1"
    r = _giris(c)
    assert r.status_code == 200, r.text
    assert r.json()["must_change_password"] is True


def test_kurulum_tamamken_agdan_giris_eskisi_gibi(c, db_path):
    conn = sqlite3.connect(db_path)
    _bayrak(conn)
    conn.commit()
    conn.close()
    c.ip["v"] = AG_IP
    r = _giris(c)
    assert r.status_code == 200, r.text
    assert r.json()["must_change_password"] is True


def test_must_change_password_kapisi_bozulmadi(c):
    """Kırmızı çizgi 4: kurulum öncesi yerel varsayılan giriş veri göstermez; giriş kurulumu tamamlamaz."""
    assert _giris(c).status_code == 200
    assert c.get("/api/analytics/kpis").status_code == 403
    assert _durum(c)["tamam"] is False


def test_kurulum_varsayilan_admini_devralir(c, db_path):
    r = _kur(c)
    assert r.status_code == 200, r.text
    assert c.get("/api/analytics/kpis").status_code == 200       # kurulum oturumu açar, şifre kapısı yok
    me = c.get("/api/auth/me").json()
    assert me["sirket_adi"] == "Uydurma Sanayi"
    adminler = _q(db_path, "SELECT username, must_change_password FROM users WHERE role='admin'")
    assert adminler == [("yonetici", 0)]
    assert _giris(c).status_code == 401                         # eski kullanıcı/şifre artık çalışmaz
    assert _giris(c, "yonetici", "admin123").status_code == 401
    r = _giris(c, "yonetici", SIFRE)
    assert r.status_code == 200 and r.json()["must_change_password"] is False
    ayar = json.loads(_q(db_path, "SELECT value FROM settings WHERE key='kurulum'")[0][0])
    assert ayar["baslangic"] == "excel"


# ── Örnek veri ───────────────────────────────────────────────────────────────

def _ornek_siparis(db_path):
    return _q(db_path, "SELECT COUNT(*) FROM purchase_orders po JOIN companies f ON f.id=po.company_id "
                       "WHERE f.code='ORNEK'")[0][0]


def test_kurulumda_ornek_veri_yedeksiz_yuklenir(c, db_path):
    once = _yedek_sayisi()
    r = _kur(c, baslangic="ornek")
    assert r.status_code == 200, r.text
    j = r.json()
    assert "ornek_veri_hatasi" not in j and j["ornek_veri"]["ok"] is True
    assert _ornek_siparis(db_path) > 0
    adlar = [x[0] for x in _q(db_path, "SELECT DISTINCT s.name FROM purchase_orders po "
                                       "JOIN suppliers s ON s.id=po.supplier_id")]
    assert adlar and all(a.startswith("Örnek") for a in adlar), adlar[:5]
    assert _yedek_sayisi() == once                               # boş veritabanında yedek alınmaz
    me = c.get("/api/auth/me").json()
    assert me["ornek_veri"] == {"var": True, "kendi_verisi": False}
    # A3: örnek kural ayarları yazıldı → nakliye ve süreç kilitleri açık
    assert _q(db_path, "SELECT value FROM settings WHERE key='onay_siniri'") == [("50000",)]
    assert c.get("/api/analytics/nakliye").json()["kural_tanimli"] is True
    # A7: teklif VKN'si standart alandan ölçülür → kesin teklif kimliği ve kazanım oranı açık
    k = c.get("/api/capabilities/katalog").json()
    s = {x["key"]: x for x in k["sutunlar"]}["teklif_vkn_no"]
    assert s["durum"] == "var" and s["filled"] == s["total"] > 0, s
    a = {x["key"]: x for x in k["analizler"]}
    assert a["teklif_kimligi"]["durum"] == "acik" and a["kazanim_orani"]["durum"] == "acik"
    # Grup içi alım: grup VKN listesi + tedarikçi VKN'si (serbest alan aranmaz) → açık
    assert a["grup_ici_alim"]["durum"] == "acik", a["grup_ici_alim"]
    # Talepçi acil/ret/ilk onay: içe aktarmada alanı yok → "hesaplanmiyor" (veri_yok = "alanı yükle" yalanı değil)
    t = {x["anahtar"]: x["durum"] for x in c.get("/api/ekip/ozet", params={"rol": "talepci"}).json()["kpi_tanimlari"]}
    assert {k: t[k] for k in ("acil_pct", "ret_pct", "ilk_onay_gun")} == dict.fromkeys(
        ("acil_pct", "ret_pct", "ilk_onay_gun"), "hesaplanmiyor"), t


def test_kimlik_kurali_kosulsuz_dogru():
    from app.routers.suppliers import KIMLIK_KURALI
    assert "vergi no'su varsa" in KIMLIK_KURALI and "vergi no'su yok" not in KIMLIK_KURALI


def test_grup_ici_alim_liste_bossa_kilitli(c, db_path):
    assert _kur(c).status_code == 200
    _gercek_yukle(c)
    k = c.get("/api/capabilities/katalog").json()
    s = {x["key"]: x for x in k["sutunlar"]}["grup_vkn_eslesme"]
    assert s["filled"] == 0 and "girilmemiş" in s["olcu"], s
    assert {x["key"]: x for x in k["analizler"]}["grup_ici_alim"]["durum"] != "acik"


def _gercek_yukle(c, firma="U01"):
    basliklar = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Malzeme Kodu", "Onay Tarihi", "Tutar"]
    satirlar = [["UY-S1", firma, "Uydurma Ted A", "Uydurma Kalem 1", "QZ.K.1.0001", "05.01.2026", 100],
                ["UY-S2", firma, "Uydurma Ted B", "Uydurma Kalem 2", "QZ.K.1.0002", "06.01.2026", 50]]
    esleme = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "product_code": 4,
              "approval_date": 5, "amount_excl_tax": 6}
    data = {"data_type": "orders", "mapping_json": json.dumps(esleme), "mode": "merge", "replace_onay": "false",
            "match_key": "order_no", "dry_run": "false"}
    r = c.post("/api/import/apply", files={"file": ("veri.xlsx", _xlsx_bytes(basliklar, satirlar), XLSX)}, data=data)
    assert r.status_code == 200, r.text


def test_ornek_gercek_birlikte_sil_yalniz_ornegi_kaldirir(c, db_path):
    assert _kur(c).status_code == 200
    _gercek_yukle(c)
    b1 = _yedek_sayisi()
    r = c.post("/api/auth/ornek-veri")
    assert r.status_code == 200, r.text
    assert _yedek_sayisi() == b1 + 1                             # kendi verisi varken tek yedek
    assert c.post("/api/auth/ornek-veri").status_code == 409
    assert _ornek_siparis(db_path) > 0
    assert c.get("/api/auth/me").json()["ornek_veri"] == {"var": True, "kendi_verisi": True}
    r = c.delete("/api/auth/ornek-veri")
    assert r.status_code == 200, r.text
    assert _yedek_sayisi() == b1 + 2                             # silmede tek yedek
    assert _ornek_siparis(db_path) == 0
    gercek = sorted(x[0] for x in _q(db_path, "SELECT po.order_no FROM purchase_orders po "
                                              "JOIN companies f ON f.id=po.company_id WHERE f.code='U01'"))
    assert gercek == ["UY-S1", "UY-S2"]
    assert _q(db_path, "SELECT 1 FROM settings WHERE key='ornek_veri'") == []
    assert _q(db_path, "SELECT key FROM settings WHERE key IN ('onay_siniri', 'nakliye_kalem_kurali')") == []
    assert _q(db_path, "SELECT vkn FROM grup_vkn") == []
    assert c.get("/api/auth/me").json()["ornek_veri"] == {"var": False, "kendi_verisi": True}
    assert c.delete("/api/auth/ornek-veri").status_code == 409


def test_ornek_veri_uclari_admin_olmayana_403(c):
    assert _kur(c).status_code == 200
    r = c.post("/api/auth/users", json={"username": "izleyici", "password": "Izleyici-2026", "role": "viewer"})
    assert r.status_code == 200, r.text
    assert _giris(c, "izleyici", "Izleyici-2026").status_code == 200
    assert c.post("/api/auth/ornek-veri").status_code == 403
    assert c.delete("/api/auth/ornek-veri").status_code == 403


def test_genel_ayar_ucundan_kurulum_bayragi_yazilamaz(c):
    assert _kur(c).status_code == 200
    for anahtar in ("kurulum", "ornek_veri"):
        assert c.put(f"/api/settings/{anahtar}", json={"value": "x"}).status_code == 400


# ── Tur 94-C son paket (ajan A) ──────────────────────────────────────────────

def test_agdan_kurulum_denemesi_denetim_kaydina_duser(c, db_path):
    c.ip["v"] = AG_IP
    assert _kur(c).status_code == 403
    kayit = _q(db_path, "SELECT ok, detail FROM audit_log WHERE action='kurulum'")
    assert len(kayit) == 1 and kayit[0][0] == 0 and "yerel_degil" in kayit[0][1], kayit
    assert SIFRE not in str(kayit)                               # gövde/şifre kayda yazılmaz


@pytest.mark.parametrize("kod", ["ornek", "ORNEK2"])
def test_gercek_ornek_kodlu_firma_varken_ornek_veri_409(c, db_path, kod):
    assert _kur(c).status_code == 200
    _gercek_yukle(c, firma=kod)
    once = _q(db_path, "SELECT COUNT(*) FROM purchase_orders")[0][0]
    r = c.post("/api/auth/ornek-veri")
    assert r.status_code == 409 and "ORNEK" in r.json()["detail"], r.text
    assert _q(db_path, "SELECT COUNT(*) FROM purchase_orders")[0][0] == once == 2
    assert _q(db_path, "SELECT 1 FROM settings WHERE key IN ('ornek_veri', 'onay_siniri', 'nakliye_kalem_kurali')") == []
    gercek = sorted(x[0] for x in _q(db_path, "SELECT po.order_no FROM purchase_orders po JOIN companies f "
                                              "ON f.id=po.company_id WHERE UPPER(f.code)=?", (kod.upper(),)))
    assert gercek == ["UY-S1", "UY-S2"]
    assert c.delete("/api/auth/ornek-veri").status_code == 409             # silme gerçek firmaya dokunmaz
    assert _q(db_path, "SELECT COUNT(*) FROM purchase_orders")[0][0] == 2


def test_ornek_ayarlar_kullanicininkini_ezmez_silmede_degisen_kalir(c, db_path):
    assert _kur(c).status_code == 200
    conn = sqlite3.connect(db_path)
    conn.execute("INSERT INTO settings(key, value) VALUES('onay_siniri', '75000')")      # kullanıcının kendi sınırı
    conn.commit()
    assert c.post("/api/auth/ornek-veri").status_code == 200
    ayar = json.loads(_q(db_path, "SELECT value FROM settings WHERE key='ornek_veri'")[0][0])
    assert set(ayar["ayarlar"]) == {"nakliye_kalem_kurali"} and len(ayar["grup_vkn"]) == 1, ayar
    assert _q(db_path, "SELECT value FROM settings WHERE key='onay_siniri'") == [("75000",)]
    assert _q(db_path, "SELECT vkn FROM grup_vkn") == [(ayar["grup_vkn"][0],)]
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers WHERE is_group_co=1")[0][0] == 1
    yeni = json.dumps([{"tur": "ad", "deger": "navlun"}])
    conn.execute("UPDATE settings SET value=? WHERE key='nakliye_kalem_kurali'", (yeni,))   # kullanıcı değiştirdi
    conn.commit()
    conn.close()
    assert c.delete("/api/auth/ornek-veri").status_code == 200
    assert _q(db_path, "SELECT value FROM settings WHERE key='nakliye_kalem_kurali'") == [(yeni,)]
    assert _q(db_path, "SELECT value FROM settings WHERE key='onay_siniri'") == [("75000",)]
    assert _q(db_path, "SELECT vkn FROM grup_vkn") == []


def test_katalog_teklif_vkn_standart_alandan_gecerli_vkn_ile_olculur(c, db_path):
    import random

    from app.database import get_db
    from app.services import capabilities
    from app.services.ornek_veri import _vkn
    conn = sqlite3.connect(db_path)                              # yazma ham bağlantıyla (get_db gölge görünüm açar)

    def sutun():
        k = get_db()
        try:
            s = capabilities.katalog(k)["sutunlar"]
        finally:
            k.close()
        return (s if isinstance(s, dict) else {x["key"]: x for x in s})["teklif_vkn_no"]
    try:
        fid = _ekle(conn, "companies", code="U01", name="Uydurma Firma")
        sid = _ekle(conn, "suppliers", name="Uydurma Ted", vkn="1234567890")        # bilinen yer tutucu
        _ekle(conn, "quotes", company_id=fid, supplier_id=sid, rfq_no="UY-R1", price=10, quote_date="2026-01-05")
        conn.commit()
        assert sutun()["durum"] == "yok"
        conn.execute("UPDATE suppliers SET vkn=? WHERE id=?", (_vkn(random.Random(1), set()), sid))
        conn.commit()
        assert sutun()["durum"] == "var" and sutun()["filled"] == 1
        conn.execute("UPDATE quotes SET rfq_no=NULL")
        conn.commit()
        assert sutun()["durum"] == "yok"                         # teklif no da gerekir
    finally:
        conn.close()


def test_uretec_veri_bosluklari_dolu():
    import datetime
    from collections import defaultdict

    from app.services import ornek_veri as o
    v = o.uret(datetime.date(2026, 12, 1))
    sip = v["orders"]
    tl = defaultdict(float)
    for s in sip:
        tl[s["order_no"]] += s["amount_excl_tax"] * s["exchange_rate"]
    assert any(1e6 <= t < 5e6 for t in tl.values()) and any(t >= 5e6 for t in tl.values())      # süreç-uyum bantları
    ted = defaultdict(set)
    for s in sip:
        if s["fatura_no"] and s["siparis_durumu"] != "İptal":
            ted[s["fatura_no"]].add(s["supplier_code"])
    assert any(len(x) >= 2 for x in ted.values())                # aynı fatura no farklı tedarikçide
    son = max(s["request_date"] for s in sip)
    yakin = {s["internal_req_no"] for s in sip if s["request_date"] >= son - datetime.timedelta(days=30)
             and s["malzeme_grubu"] != o.NAKLIYE_GRUBU}
    assert None not in yakin and yakin <= {q["internal_req_no"] for q in v["quotes"]}     # son talepler teklifli
    assert any(s["malzeme_grubu"] == o.NAKLIYE_GRUBU for s in sip)
    assert any(s["supplier_vkn"] == v["grup_vkn"][0] for s in sip)
    assert any(s["tesis_kodu"] is None for s in sip)
    onaylayan = {p.split(" - ", 1)[1].split(" / ")[0].strip() for s in sip for p in s["approval_info"].split(" || ")}
    assert min(len({s["buyer"] for s in sip}), len({s["requestor"] for s in sip}), len(onaylayan - {""})) >= 5


def _ikinci_turde_dus(monkeypatch):
    """Örnek yükleme hattı ilk veri türünü yazar, ikincide düşer (yarıda kalan yükleme)."""
    from app.routers import import_ as imp
    asil, sayac = imp._hat, {"n": 0}

    def _hat(*a, **k):
        sayac["n"] += 1
        if sayac["n"] == 2:
            raise RuntimeError("uydurma disk hatası")
        return asil(*a, **k)
    monkeypatch.setattr(imp, "_hat", _hat)
    return lambda: monkeypatch.setattr(imp, "_hat", asil)


def _ornek_iz(db_path):
    return (_q(db_path, "SELECT COUNT(*) FROM companies WHERE UPPER(code) IN ('ORNEK', 'ORNEK2')")[0][0],
            _ornek_siparis(db_path),
            _q(db_path, "SELECT key FROM settings WHERE key IN ('ornek_veri', 'onay_siniri', 'nakliye_kalem_kurali')"),
            _q(db_path, "SELECT vkn FROM grup_vkn"))


def test_ornek_veri_yarida_duserse_temizlenir_ikinci_deneme_200(c, db_path, monkeypatch):
    assert _kur(c).status_code == 200
    _gercek_yukle(c)
    geri = _ikinci_turde_dus(monkeypatch)
    r = c.post("/api/auth/ornek-veri")
    assert r.status_code == 500 and "uydurma disk hatası" in r.json()["detail"], r.text
    assert _ornek_iz(db_path) == (0, 0, [], [])                  # firma, kayıt, ayar, grup VKN kalmadı
    assert _q(db_path, "SELECT COUNT(*) FROM purchase_orders")[0][0] == 2          # gerçek veri yerinde
    geri()
    r = c.post("/api/auth/ornek-veri")
    assert r.status_code == 200, r.text
    assert _ornek_siparis(db_path) > 0


def test_kurulumda_ornek_veri_duserse_kurulum_tamam_hata_doner(c, db_path, monkeypatch):
    geri = _ikinci_turde_dus(monkeypatch)
    r = _kur(c, baslangic="ornek")
    assert r.status_code == 200, r.text
    assert "uydurma disk hatası" in r.json()["ornek_veri_hatasi"]
    assert c.get("/api/auth/me").status_code == 200              # yönetici hesabı ve oturum kalır
    assert _ornek_iz(db_path) == (0, 0, [], [])
    geri()
    assert c.post("/api/auth/ornek-veri").status_code == 200
