"""Tur 78: zamanlanmış raporda kayan dönem. Tarih hesabı tek yerde (`P.kayan_aralik`): önizleme ve gönderim aynı sonucu verir.
Kapsar: takvim sınırları (hafta/ay/çeyrek/yıl, artık yıl, Türkiye saati) · önizleme ucu (saat sabit, Pazartesi 08:00 + Geçen
hafta, geçersiz girdi, yetki, başkasının kaydı) · kayıt doğrulaması · eski sabit kayıt aynen okunur · dönem düzenleme yalnız
dönemi değiştirir ve yalnız sahibine açık · gönderimde o günün aralığı (rapor verisi + Excel kapsam metni) · kısıtlı alıcı
kendi yetkisiyle · veri yoksa gönderme. Veriler uydurma."""
import io
import json
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest
from openpyxl import load_workbook

from app.services import rapor_paylasim as P
from tests.test_r3_paylasim_zamanlama import _isaretsiz, _istemci, _kullanici, _profil, kur  # noqa: F401
from tests.test_t41a_donem_ozeti import c  # noqa: F401  (fikstür)
from tests.test_t42k1_rapor import _admin_id, _kos, _zamanla
from tests.test_firma_yetki_detektor import _seed
from tests.test_tesis_hazir_rapor import _faturali, _p8_veri
from tests.test_tesis_yetki_detektor import kur as tesis_kur  # noqa: F401  (fikstür)

HAZIR = "teslim-sozu"     # aralık alan hazır rapor
TUTARLI = "donem-ozeti"   # aralık alan ve bu fikstürde gerçek tutar/kalem üreten rapor (teslim-sozu fikstürde kilitli, sayısı yok)
ONIZLE = "/api/raporlar/zamanlamalar/onizle"
TABAN = {"firma": None, "yil": None, "f": ["evrak_tipi:PO001"]}
SIMDI = datetime(2026, 11, 4, 10, 0)     # Çarşamba


def _son_gelen(c):
    g = c.get("/api/raporlar/gelen").json()["kayitlar"][0]
    return g, c.get(f"/api/raporlar/gelen/{g['id']}").json()


def _son_rapor(c):
    """Son RAPOR kaydı: bos_yetki olunca kurana aynı vadede "bilgi" kaydı düşer ve listenin başına geçer (sayısı yok)."""
    for g in c.get("/api/raporlar/gelen").json()["kayitlar"]:
        if g["tur"] != "bilgi":
            return g, c.get(f"/api/raporlar/gelen/{g['id']}").json()
    raise AssertionError("kutuda rapor kaydı yok")


def _excel_metni(c, gelen_id):
    r = c.get(f"/api/raporlar/gelen/{gelen_id}/dosya")
    assert r.status_code == 200 and r.content[:2] == b"PK", r.text[:200]
    wb = load_workbook(io.BytesIO(r.content))
    return " ".join(str(h.value) for ws in wb.worksheets for s in ws.iter_rows() for h in s if h.value is not None)


def _satir(c, zid):
    return next(z for z in c.get("/api/raporlar/zamanlamalar").json() if z["id"] == zid)


# ═══ 1. Takvim sınırları: elle hesaplanmış değerler, kodla aynı formülle üretilmedi ═══════════════════════════════════

@pytest.mark.parametrize("kayan,an,bas,bit", [
    ("gecen_hafta", (2026, 11, 9), "2026-11-02", "2026-11-08"),      # Pazartesi: biten hafta
    ("gecen_hafta", (2026, 11, 8), "2026-10-26", "2026-11-01"),      # Pazar: içinde bulunulan hafta sayılmaz
    ("gecen_hafta", (2026, 1, 1), "2025-12-22", "2025-12-28"),       # yıl sınırı
    ("bu_hafta", (2025, 12, 31), "2025-12-29", "2026-01-04"),        # hafta iki yıla yayılır
    ("gecen_ay", (2026, 3, 31), "2026-02-01", "2026-02-28"),
    ("gecen_ay", (2024, 3, 15), "2024-02-01", "2024-02-29"),         # artık yıl
    ("gecen_ay", (2026, 1, 1), "2025-12-01", "2025-12-31"),          # yıl sınırı
    ("bu_ay", (2024, 2, 10), "2024-02-01", "2024-02-29"),
    ("bu_ay", (2026, 12, 31), "2026-12-01", "2026-12-31"),
    ("dun", (2026, 1, 1), "2025-12-31", "2025-12-31"),
    ("dun", (2024, 3, 1), "2024-02-29", "2024-02-29"),
    ("son_7_gun", (2026, 1, 3), "2025-12-28", "2026-01-03"),         # bugün dahil 7 gün
    ("son_30_gun", (2026, 3, 1), "2026-01-31", "2026-03-01"),        # bugün dahil 30 gün
    ("son_30_gun", (2026, 1, 15), "2025-12-17", "2026-01-15"),
    ("gecen_ceyrek", (2026, 1, 1), "2025-10-01", "2025-12-31"),
    ("gecen_ceyrek", (2026, 4, 1), "2026-01-01", "2026-03-31"),
    ("bu_ceyrek", (2026, 7, 1), "2026-07-01", "2026-09-30"),
    ("bu_ceyrek", (2026, 3, 31), "2026-01-01", "2026-03-31"),
])
def test_kayan_aralik_sinirlari(kayan, an, bas, bit):
    assert P.kayan_aralik(kayan, datetime(*an, 8, 0)) == (bas, bit)


@pytest.mark.parametrize("kayan", ["bu_yil", "gecen_yil", "tum", "sabit", "yok_boyle"])
def test_aralik_olmayan_donem_none(kayan):
    assert P.kayan_aralik(kayan, datetime(2026, 11, 4)) is None


def test_saat_dilimli_an_turkiye_gunune_cevrilir():
    an = datetime(2026, 11, 8, 21, 30, tzinfo=timezone.utc)          # Türkiye'de 09.11 00:30
    assert P.kayan_aralik("dun", an) == ("2026-11-08", "2026-11-08")
    assert P.kayan_aralik("gecen_hafta", an) == ("2026-11-02", "2026-11-08")
    assert P.kayan_aralik("dun", datetime(2026, 11, 8, 21, 30)) == ("2026-11-07", "2026-11-07")     # dilimsiz: duvar saati


def test_simdi_tr_sunucu_diliminden_bagimsiz_utc3():
    fark = P.simdi_tr() - datetime.now(timezone.utc).replace(tzinfo=None)
    assert abs(fark - timedelta(hours=3)) < timedelta(seconds=5)


def test_ceyrek_araligi_yalniz_ceyrek_ve_donem_yili_aralikta_yok():
    assert P.ceyrek_araligi("gecen_hafta", SIMDI) is None
    assert P.ceyrek_araligi("gecen_ceyrek", SIMDI) == ("2026-07-01", "2026-09-30")
    assert P.donem_yili("gecen_ay", SIMDI, 2020) is None


# ═══ 2. Önizleme ucu: saat sabit ═══════════════════════════════════════════════════════════════════════════════════════

@pytest.fixture
def saat(monkeypatch):
    def ayarla(an):
        monkeypatch.setattr(P, "simdi_tr", lambda: an)
    ayarla(SIMDI)
    return ayarla


def _onizle(c, **p):
    return c.get(ONIZLE, params={"siklik": "haftalik", "saat": "08:00", "gun": 0, "kayan_donem": "gecen_hafta", **p})


def test_onizle_pazartesi_0800_gecen_hafta(c, saat):  # noqa: F811
    r = _onizle(c)
    assert r.status_code == 200, r.text
    assert r.json() == {"sonraki": "2026-11-09 08:00", "bas": "2026-11-02", "bit": "2026-11-08"}


def test_onizle_vade_gunu_saatin_iki_yani(c, saat):  # noqa: F811
    saat(datetime(2026, 11, 9, 7, 59))
    assert _onizle(c).json() == {"sonraki": "2026-11-09 08:00", "bas": "2026-11-02", "bit": "2026-11-08"}
    saat(datetime(2026, 11, 9, 8, 1))
    assert _onizle(c).json() == {"sonraki": "2026-11-16 08:00", "bas": "2026-11-09", "bit": "2026-11-15"}


def test_onizle_gunluk_aylik_sabit_yil(c, saat):  # noqa: F811
    r = c.get(ONIZLE, params={"siklik": "gunluk", "saat": "08:00", "kayan_donem": "dun"}).json()
    assert r == {"sonraki": "2026-11-05 08:00", "bas": "2026-11-04", "bit": "2026-11-04"}
    r = c.get(ONIZLE, params={"siklik": "aylik", "gun": 1, "saat": "08:00", "kayan_donem": "gecen_ay"}).json()
    assert r == {"sonraki": "2026-12-01 08:00", "bas": "2026-11-01", "bit": "2026-11-30"}
    r = _onizle(c, kayan_donem="sabit", bas="2025-01-01", bit="2025-02-01").json()
    assert (r["bas"], r["bit"]) == ("2025-01-01", "2025-02-01")
    r = _onizle(c, kayan_donem="bu_yil").json()
    assert (r["bas"], r["bit"]) == (None, None) and r["sonraki"] == "2026-11-09 08:00"


@pytest.mark.parametrize("ek", [
    {"kayan_donem": "yarin"},
    {"kayan_donem": "gecen_ay", "bas": "2025-01-01", "bit": "2025-02-01"},      # kayan + sabit birlikte
    {"kayan_donem": "sabit", "bas": "2025-03-01", "bit": "2025-02-01"},         # başlangıç bitişten sonra
    {"kayan_donem": "sabit", "bas": "2025-03-01"},                              # tek uç
    {"gun": 9},                                                                 # geçersiz gün
    {"siklik": "yillik"},
    {"saat": "25:00"},
])
def test_onizle_gecersiz_400(c, saat, ek):  # noqa: F811
    assert _onizle(c, **ek).status_code == 400


def test_onizle_gunsuz_haftalik_400(c, saat):  # noqa: F811
    assert c.get(ONIZLE, params={"siklik": "haftalik", "saat": "08:00", "kayan_donem": "gecen_hafta"}).status_code == 400


def test_onizle_izin_ister_ve_kayit_acmaz(admin_client, db_path):
    """Uç rapor.zamanla ister; kayıt okumaz, yanıtta yalnız üç alan var (başkasının zamanlaması hiçbir yoldan görünmez)."""
    from app import yetki_profili as YP
    _seed(db_path)
    a = admin_client
    hicbiri = sorted(set(YP.IZLEYICI_EKRANLARI) - {"rapor.zamanla"})
    _kullanici(a, "k_izinsiz", _profil(a, "Zamanlasiz", None, hicbiri))
    _kullanici(a, "k_izinli", _profil(a, "Zamanlar", None, sorted(YP.IZLEYICI_EKRANLARI)))
    izinsiz, izinli = _istemci("k_izinsiz", "Yeni-Sifre-2026"), _istemci("k_izinli", "Yeni-Sifre-2026")
    z = a.post("/api/raporlar/zamanlamalar", json={
        "hazir_id": HAZIR, "siklik": "gunluk", "saat": "08:00", "kayan_donem": "gecen_ay", "bicim": "xlsx",
        "alicilar": [{"tur": "kullanici", "id": _admin_id(a)}], "kapsam": {"firma": None, "yil": None, "f": []}})
    assert z.status_code == 200, z.text
    q = {"siklik": "gunluk", "saat": "08:00", "kayan_donem": "gecen_ay"}
    r = izinsiz.get(ONIZLE, params=q)
    assert r.status_code == 403 and r.json().get("ekran_kapali") is True
    r = izinli.get(ONIZLE, params=q)
    assert r.status_code == 200 and set(r.json()) == {"sonraki", "bas", "bit"}
    assert all(x["id"] != z.json()["id"] for x in izinli.get("/api/raporlar/zamanlamalar").json())
    assert izinli.put(f"/api/raporlar/zamanlamalar/{z.json()['id']}",
                      json={"kayan_donem": "dun", "aralik": None}).status_code == 404
    assert _satir(a, z.json()["id"])["kayan_donem"] == "gecen_ay"       # yabancının PUT'u kaydı değiştirmedi


# ═══ 3. Kayıt doğrulaması ══════════════════════════════════════════════════════════════════════════════════════════════

def test_post_dogrulama(c):  # noqa: F811
    donem = {"hazir_id": "donem-ozeti"}
    assert _zamanla(c, donem, TABAN, "yarin").status_code == 400
    assert _zamanla(c, donem, {**TABAN, "bas": "2025-07-01", "bit": "2025-09-30"}, "gecen_hafta").status_code == 400
    assert _zamanla(c, {"hazir_id": "fiyat-artis"}, TABAN, "gecen_hafta").status_code == 400
    r = c.post("/api/raporlar/zamanlamalar", json={
        **donem, "siklik": "gunluk", "saat": "08:00", "kayan_donem": "dun", "bicim": "xlsx", "kapsam": TABAN,
        "alicilar": [{"tur": "kullanici", "id": _admin_id(c)}], "aralik": {"bas": "2025-07-01", "bit": "2025-09-30"}})
    assert r.status_code == 400
    for kod in ("dun", "gecen_hafta", "bu_hafta", "gecen_ay", "bu_ay", "son_7_gun", "son_30_gun"):
        r = _zamanla(c, donem, TABAN, kod)
        assert r.status_code == 200 and r.json()["kayan_donem"] == kod, r.text


def test_karsilastirmali_kayit_kayan_alamaz_rapor_olusturucu_alir(c):  # noqa: F811
    tanim = {"taban": "firma", "olculer": ["harcama"], "donem": {"bas": "2025-04-01", "bit": "2025-06-30"}}
    rid = c.post("/api/raporlar", json={"name": "Firma harcama", "tanim": tanim}).json()["id"]
    r = _zamanla(c, {"rapor_id": rid}, {"firma": None, "yil": None, "f": []}, "gecen_ay")
    assert r.status_code == 200, r.text
    assert _kos(r.json()["id"], datetime(2025, 10, 6, 8, 0))["gonderilen"] == 1
    _, d = _son_gelen(c)
    ekran = c.get("/api/raporlar/calistir", params={"tanim": json.dumps(
        {**tanim, "donem": {"bas": "2025-09-01", "bit": "2025-09-30"}})}).json()
    assert d["kapsam"]["donem"] == "Geçen ay (01.09.2025–30.09.2025)"
    assert d["ozet"]["sayilar"][0]["deger"] == ekran["toplam"]["degerler"]["harcama"]
    kars = {**tanim, "karsilastirma": {"c1": {"bas": "2024-04-01", "bit": "2024-06-30"},
                                       "c2": {"bas": "2025-04-01", "bit": "2025-06-30"}}}
    rid2 = c.post("/api/raporlar", json={"name": "Kars", "tanim": kars}).json()["id"]
    assert _zamanla(c, {"rapor_id": rid2}, {"firma": None, "yil": None, "f": []}, "gecen_hafta").status_code == 400


# ═══ 4. Eski kayıt: sabit aralık aynen okunur; dönem düzenleme yalnız dönemi değiştirir ═══════════════════════════════

@pytest.fixture
def eski(c):  # noqa: F811
    r = c.post("/api/raporlar/zamanlamalar", json={
        "hazir_id": "donem-ozeti", "siklik": "haftalik", "gun": 0, "saat": "08:00", "kayan_donem": "sabit", "bicim": "xlsx",
        "alicilar": [{"tur": "kullanici", "id": _admin_id(c)}],
        "kapsam": {**TABAN, "bas": "2025-07-01", "bit": "2025-09-30", "n": 2}})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_eski_sabit_kayit_saklı_araligi_her_vadede_aynen(c, eski):  # noqa: F811
    z = _satir(c, eski)
    assert z["kayan_donem"] == "sabit" and z["aralikli"] is True
    assert z["sonraki_aralik"] == {"bas": "2025-07-01", "bit": "2025-09-30"}
    assert z["kapsam"]["bas"] == "2025-07-01"
    for vade in (datetime(2025, 10, 6, 8, 0), datetime(2026, 2, 2, 8, 0)):
        _kos(eski, vade)
        _, d = _son_gelen(c)
        assert d["kapsam"]["donem"] == "01.07.2025–30.09.2025", d["kapsam"]


def test_eski_kayit_duraklatma_serbest_kayan_tek_basina_400(c, eski):  # noqa: F811
    yol = f"/api/raporlar/zamanlamalar/{eski}"
    assert c.put(yol, json={"aktif": False}).status_code == 200
    assert _satir(c, eski)["sonraki_aralik"] is None                 # duraklatılmışta sonraki gönderim yok
    assert c.put(yol, json={"aktif": True}).status_code == 200
    assert c.put(yol, json={"kayan_donem": "gecen_ay"}).status_code == 400
    assert _satir(c, eski)["kayan_donem"] == "sabit"


def test_donem_duzenleme_yalniz_donemi_degistirir(c, eski):  # noqa: F811
    yol = f"/api/raporlar/zamanlamalar/{eski}"
    once = _satir(c, eski)
    r = c.put(yol, json={"kayan_donem": "gecen_ay", "aralik": None})
    assert r.status_code == 200, r.text
    z = _satir(c, eski)
    assert z["kayan_donem"] == "gecen_ay" and "bas" not in z["kapsam"] and "bit" not in z["kapsam"]
    assert z["kapsam"]["n"] == 2 and z["kapsam"]["f"] == TABAN["f"] and z["kapsam"]["firma"] == once["kapsam"]["firma"]
    assert (z["siklik"], z["gun"], z["saat"], z["alicilar"]) == (once["siklik"], once["gun"], once["saat"], once["alicilar"])
    assert z["sonraki_aralik"] is not None                           # artık o vadenin aralığı
    # kayandan sabite: tarihsiz olmaz, tarihle olur
    assert c.put(yol, json={"kayan_donem": "sabit", "aralik": None}).status_code == 400
    assert _satir(c, eski)["kayan_donem"] == "gecen_ay"
    assert c.put(yol, json={"kayan_donem": "sabit", "aralik": {"bas": "2025-09-30", "bit": "2025-07-01"}}).status_code == 400
    assert c.put(yol, json={"kayan_donem": "sabit", "aralik": {"bas": "2025-07-01"}}).status_code == 400
    r = c.put(yol, json={"kayan_donem": "sabit", "aralik": {"bas": "2025-08-01", "bit": "2025-08-31"}})
    assert r.status_code == 200, r.text
    z = _satir(c, eski)
    assert z["kapsam"]["bas"] == "2025-08-01" and z["kapsam"]["n"] == 2
    assert z["sonraki_aralik"] == {"bas": "2025-08-01", "bit": "2025-08-31"}


def test_donem_duzenleme_celiskiler_400(c, eski):  # noqa: F811
    yol = f"/api/raporlar/zamanlamalar/{eski}"
    assert c.put(yol, json={"kayan_donem": "sabit", "aralik": None}).status_code == 400              # saklı aralık yok olmaz
    assert c.put(yol, json={"kayan_donem": "dun", "aralik": {"bas": "2025-07-01", "bit": "2025-07-02"}}).status_code == 400
    assert c.put(yol, json={"aralik": None, "kapsam": TABAN}).status_code == 400
    assert c.put(yol, json={"kayan_donem": "yarin", "aralik": None}).status_code == 400
    z = _satir(c, eski)
    assert z["kayan_donem"] == "sabit" and z["kapsam"]["bas"] == "2025-07-01"


def test_aralik_almayan_raporda_duzenleme(c):  # noqa: F811
    r = _zamanla(c, {"hazir_id": "fiyat-artis"}, {"firma": None, "yil": None, "f": []}, "bu_yil")
    assert r.status_code == 200, r.text
    yol = f"/api/raporlar/zamanlamalar/{r.json()['id']}"
    assert _satir(c, r.json()["id"])["aralikli"] is False
    assert c.put(yol, json={"kayan_donem": "gecen_ay", "aralik": None}).status_code == 400
    assert c.put(yol, json={"kayan_donem": "gecen_yil", "aralik": None}).status_code == 200
    assert c.put(yol, json={"kayan_donem": "sabit", "aralik": None}).status_code == 200


# ═══ 5. Gönderim: o günün aralığı, rapor verisi ve Excel ═══════════════════════════════════════════════════════════════

def test_gonderimde_o_gunun_araligi_veri_ve_excel(c):  # noqa: F811
    r = _zamanla(c, {"hazir_id": "donem-ozeti"}, {**TABAN, "n": 2}, "gecen_ay")
    assert r.status_code == 200, r.text
    s = _kos(r.json()["id"], datetime(2025, 10, 6, 8, 0))
    assert s["gonderilen"] == 1, s
    g, d = _son_gelen(c)
    assert d["kapsam"]["donem"] == "Geçen ay (01.09.2025–30.09.2025)"
    ekran = c.get("/api/raporlar/hazir/donem-ozeti", params={
        "bas": "2025-09-01", "bit": "2025-09-30", "f": "evrak_tipi:PO001", "n": 2}).json()
    assert [x["deger"] for x in d["ozet"]["sayilar"]] == [x["deger"] for x in ekran["sayilar"][:len(d["ozet"]["sayilar"])]]
    excel = _excel_metni(c, g["id"])
    assert "01.09.2025" in excel and "30.09.2025" in excel, excel[:400]
    s2 = _kos(r.json()["id"], datetime(2025, 11, 3, 8, 0))
    assert s2["gonderilen"] + s2["gonderilmeyen_veri_yok"] == 1, s2
    g2, d2 = _son_gelen(c)
    assert d2["kapsam"]["donem"] == "Geçen ay (01.10.2025–31.10.2025)"
    excel2 = _excel_metni(c, g2["id"])
    assert "01.10.2025" in excel2 and "01.09.2025" not in excel2, excel2[:400]


def test_pazartesi_gecen_hafta_gonderimi(c):  # noqa: F811
    r = c.post("/api/raporlar/zamanlamalar", json={
        "hazir_id": "donem-ozeti", "siklik": "haftalik", "gun": 0, "saat": "08:00", "kayan_donem": "gecen_hafta", "bicim": "xlsx",
        "alicilar": [{"tur": "kullanici", "id": _admin_id(c)}], "kapsam": {**TABAN, "n": 2}})
    assert r.status_code == 200, r.text
    assert _kos(r.json()["id"], datetime(2025, 9, 22, 8, 0))["alici"] == 1
    g, d = _son_gelen(c)
    assert d["kapsam"]["donem"] == "Geçen hafta (15.09.2025–21.09.2025)"
    assert "15.09.2025" in _excel_metni(c, g["id"])


def test_veri_yoksa_gonderme(c):  # noqa: F811
    r = c.post("/api/raporlar/zamanlamalar", json={
        "hazir_id": "donem-ozeti", "siklik": "gunluk", "saat": "08:00", "kayan_donem": "dun", "bicim": "xlsx",
        "veri_yoksa": "gonderme", "alicilar": [{"tur": "kullanici", "id": _admin_id(c)}], "kapsam": {**TABAN, "n": 2}})
    assert r.status_code == 200, r.text
    s = _kos(r.json()["id"], datetime(2030, 6, 15, 8, 0))
    assert s["gonderilmeyen_veri_yok"] == 1 and s["gonderilen"] == 0, s


# ═══ 6. Kısıtlı alıcı: kendi yetkisiyle ═══════════════════════════════════════════════════════════════════════════════

def test_kisitli_alici_kayan_donemde_kendi_yetkisiyle(kur):  # noqa: F811
    from app.services import hazir_raporlar as H
    assert H.RAPOR[TUTARLI].aralikli()
    a, ayse, ids = kur["admin"], kur["ayse"], kur["ids"]
    r = a.post("/api/raporlar/zamanlamalar", json={
        "hazir_id": TUTARLI, "siklik": "aylik", "gun": 1, "saat": "08:00", "kayan_donem": "gecen_ay", "bicim": "xlsx",
        "alicilar": [{"tur": "kullanici", "id": ids[k]} for k in ("admin", "ayse", "bos")],
        "kapsam": {"firma": None, "yil": None, "f": []}})
    assert r.status_code == 200, r.text
    s = _kos(r.json()["id"], datetime(2025, 4, 1, 8, 0))             # geçen ay = Mart 2025: A ve B'de sipariş var
    assert s["gonderilen"] == 2 and s["bos_yetki"] == 1, s
    q = {"bas": "2025-03-01", "bit": "2025-03-31"}

    g_a, d_a = _son_rapor(ayse)
    assert d_a["kapsam"]["donem"] == "Geçen ay (01.03.2025–31.03.2025)"
    _isaretsiz(ayse.get(f"/api/raporlar/gelen/{g_a['id']}"))
    dosya = ayse.get(f"/api/raporlar/gelen/{g_a['id']}/dosya")
    assert dosya.status_code == 200 and b"GIZLI-B" not in dosya.content
    assert "GIZLI-B" not in _excel_metni(ayse, g_a["id"])
    ekran_a = ayse.get(f"/api/raporlar/hazir/{TUTARLI}", params=q).json()
    n = len(d_a["ozet"]["sayilar"])
    assert any(x["deger"] not in (None, 0) for x in d_a["ozet"]["sayilar"]), d_a["ozet"]["sayilar"]    # boş kıyas geçmesin
    assert [x["deger"] for x in d_a["ozet"]["sayilar"]] == [x["deger"] for x in ekran_a["sayilar"][:n]]

    assert _son_gelen(a)[0]["tur"] == "bilgi"                        # kurana "1 alıcıya gitmedi" bilgisi
    _, d_y = _son_rapor(a)
    assert d_y["kapsam"]["donem"] == d_a["kapsam"]["donem"]
    ekran_y = a.get(f"/api/raporlar/hazir/{TUTARLI}", params=q).json()
    assert [x["deger"] for x in d_y["ozet"]["sayilar"]] == [x["deger"] for x in ekran_y["sayilar"][:n]]
    assert [x["deger"] for x in d_y["ozet"]["sayilar"]] != [x["deger"] for x in d_a["ozet"]["sayilar"]]    # B karışmadı
    # başka alıcı bu kutuyu açamaz; PUT dönemi sahibine açık (kayıt admin'in)
    assert kur["mert"].get(f"/api/raporlar/gelen/{g_a['id']}").status_code == 404
    assert ayse.put(f"/api/raporlar/zamanlamalar/{r.json()['id']}",
                    json={"kayan_donem": "dun", "aralik": None}).status_code == 404
    assert kur["mert"].put(f"/api/raporlar/zamanlamalar/{r.json()['id']}",
                           json={"kayan_donem": "dun", "aralik": None}).status_code == 404
    assert _satir(a, r.json()["id"])["kayan_donem"] == "gecen_ay"


def test_kisitli_sahip_kendi_kaydinin_donemini_degistirir(kur):  # noqa: F811
    ayse, mert, ids = kur["ayse"], kur["mert"], kur["ids"]
    r = ayse.post("/api/raporlar/zamanlamalar", json={
        "hazir_id": HAZIR, "siklik": "gunluk", "saat": "08:00", "kayan_donem": "sabit", "bicim": "xlsx",
        "alicilar": [{"tur": "kullanici", "id": ids["ayse"]}],
        "kapsam": {"firma": None, "yil": None, "f": [], "bas": "2025-03-01", "bit": "2025-03-31"}})
    assert r.status_code == 200, r.text
    yol = f"/api/raporlar/zamanlamalar/{r.json()['id']}"
    assert mert.put(yol, json={"kayan_donem": "dun", "aralik": None}).status_code == 404
    assert ayse.put(yol, json={"kayan_donem": "dun", "aralik": None}).json()["kayan_donem"] == "dun"


# ═══ 7. `_bos_mu`: tüm hazır raporlar, dolu ve boş aralık ══════════════════════════════════════════════════════════════

# `kayit` tek ölçünün tabanı olan aralıksız raporlar: kayit 0 iken başka ölçü ya da tablo dolu (yanlış "boş" = alıcıya gitmez).
KAYIT_TEK_OLCU = {"talep-siparis-gun"}
DOLU, BOS = ("2025-01-01", "2025-12-31"), ("2030-06-01", "2030-06-30")


def _tum_raporlar(uid, aralik):
    from app import yetki_profili as YP
    from app.database import get_db
    from app.services import hazir_raporlar as H
    conn = get_db()
    try:
        e = YP.kullanici_etkin(conn, uid)
        user = P.kullanici_sozlugu(conn, uid, e)
    finally:
        conn.close()
    return {rid: P.hesapla({"hazir_id": rid}, e, user, None, None, [], aralik=aralik if r.aralikli() else None)
            for rid, r in H.RAPOR.items()}


def _veri_var(s):
    o = s["out"]
    return bool((o["dayanak"]["kayit"] or 0) > 0 or (o.get("tablo") or {}).get("satirlar")
                or any(x["deger"] not in (None, 0, "") and not x.get("bos_saymaz") for x in o["sayilar"]))


def _termin_doldur(db):
    """Fikstürde söz tarihi yok; teslim-sozu kilitli kalıp ölçülmeden geçmesin."""
    from app.services.analytics import icgoru as I
    k = sqlite3.connect(db)
    k.execute("UPDATE order_items SET promised_date = '2025-03-08'")
    k.commit()
    k.close()
    I.onbellek_temizle()


@pytest.mark.parametrize("tohum", ["kur", "c"])
def test_bos_mu_veri_iceren_rapor_bos_sayilmaz(request, tohum):
    """Sessiz kayıp yönü: veri içeren rapor "boş" sayılırsa "veri yoksa gönderme"de alıcıya hiç gitmez."""
    f = request.getfixturevalue(tohum)
    uid = f["ids"]["admin"] if tohum == "kur" else _admin_id(f)
    if tohum == "kur":
        _termin_doldur(f["db"])
    sonuc = _tum_raporlar(uid, DOLU)
    assert len(sonuc) >= 35
    assert [rid for rid, s in sonuc.items() if _veri_var(s) and P._bos_mu(s)] == []
    if tohum == "kur":      # ölçüm boş geçmesin: aralıklı raporların tamamı bu fikstürde veri üretir
        from app.services import hazir_raporlar as H
        assert [rid for rid, s in sonuc.items() if H.RAPOR[rid].aralikli() and not _veri_var(s)] == []
        tek = {rid: s for rid, s in sonuc.items() if rid in KAYIT_TEK_OLCU}
        assert all(s["out"]["dayanak"]["kayit"] == 0 and _veri_var(s) and not P._bos_mu(s) for s in tek.values()), tek.keys()


def test_bos_mu_aralikli_rapor_bos_aralikta_bos(kur):  # noqa: F811
    from app.services import hazir_raporlar as H
    _termin_doldur(kur["db"])
    sonuc = _tum_raporlar(kur["ids"]["admin"], BOS)
    aralikli = {rid: s for rid, s in sonuc.items() if H.RAPOR[rid].aralikli()}
    assert len(aralikli) >= 13
    assert [rid for rid, s in aralikli.items() if s["out"].get("kilit")] == []      # kilit de "boş" der, kıyası boşaltmasın
    assert [rid for rid, s in aralikli.items() if s["out"]["dayanak"]["kayit"] != 0] == []
    assert [rid for rid, s in aralikli.items() if not P._bos_mu(s)] == []


def test_bos_mu_birlestirme_ayar_penceresi_veri_degil(kur):  # noqa: F811
    """Birleştirilecek sipariş yokken yalnız ayardan gelen pencere kalır: "veri yoksa gönderme" bu raporu yollamaz."""
    s = _tum_raporlar(kur["ids"]["admin"], DOLU)["birlestirme"]
    sayi = {x["anahtar"]: x for x in s["out"]["sayilar"]}
    assert s["out"]["dayanak"]["kayit"] == 0 and not s["out"]["tablo"]["satirlar"]
    assert sayi["pencere"]["deger"] not in (None, 0) and sayi["pencere"]["bos_saymaz"] is True
    assert P._bos_mu(s) is True
    assert not [x for x in sayi.values() if x["anahtar"] != "pencere" and x.get("bos_saymaz")]      # ayraç yalnız ayar sayısında


def _tek_rapor(uid, rid, donem):
    """Aralık alan rapor aralıkla, almayan raporun dönemi yılla: aralıksız raporda `aralik` uygulanmaz, kıyas boşa düşer."""
    from app import yetki_profili as YP
    from app.database import get_db
    from app.services import hazir_raporlar as H
    conn = get_db()
    try:
        e = YP.kullanici_etkin(conn, uid)
        user = P.kullanici_sozlugu(conn, uid, e)
    finally:
        conn.close()
    aralikli = H.RAPOR[rid].aralikli()
    return P.hesapla({"hazir_id": rid}, e, user, None if aralikli else int(donem[0][:4]), None, [],
                     aralik=donem if aralikli else None)


@pytest.mark.parametrize("rid", ["tesis-harcama", "fatura-farki", "acik-tesis", "fatura-fiyat-sapmasi", "birlestirme"])
def test_bos_mu_tesis_fatura_verili_rapor(tesis_kur, db_path, rid):  # noqa: F811
    """Ana tohumda kilitli kalan raporlar: tesis kapısı açık, tesis + fatura verili tohumda ölçülür."""
    from app.services.analytics import icgoru as I

    def veri(db):
        _p8_veri(db)
        _faturali(db)

    admin, _ = tesis_kur("s1", on=veri)
    I.onbellek_temizle()
    k = sqlite3.connect(db_path)
    kapi = k.execute("SELECT value FROM settings WHERE key = 'tesis_boyutu'").fetchone()
    k.close()
    assert kapi is None or kapi[0] != "kapali"
    uid = _admin_id(admin)
    dolu, bos = _tek_rapor(uid, rid, DOLU), _tek_rapor(uid, rid, BOS)
    assert not dolu["out"].get("kilit") and not bos["out"].get("kilit"), (dolu["out"].get("kilit"), bos["out"].get("kilit"))
    assert P._bos_mu(dolu) is False
    assert P._bos_mu(bos) is True


def _hazir(kayit="yok", sayilar=(), satirlar=(), kilit=None):
    dayanak = {} if kayit == "yok" else {"kayit": kayit}
    return {"tur": "hazir", "out": {"kilit": kilit, "dayanak": dayanak, "sayilar": [{"deger": d} for d in sayilar],
                                    "tablo": {"satirlar": list(satirlar)}}}


@pytest.mark.parametrize("sonuc,bos", [
    (_hazir(0, [0, 0.0, None]), True),              # kayıt yok, sayımlar 0: veri değil (aralıksız rapor da aynı kural)
    (_hazir(0, [None]), True),
    (_hazir(0, [""]), True),
    (_hazir(0, [0, 1]), False),                     # kayit tek ölçünün tabanı, başka ölçü dolu
    (_hazir(0, [0], [{"a": 1}]), False),            # tablo dolu
    (_hazir(5, [0, 0]), False),                     # kayıt var, 0 gerçek sonuçtur
    (_hazir(None, [0, 0]), False),                  # kayit ölçülemedi: eski kural
    (_hazir("yok", [0, 0]), False),                 # kayit alanı tanımsız: eski kural
    (_hazir("yok", [None]), True),
    (_hazir(5, [1], kilit="Şu sütunu yükle"), True),
    ({"tur": "hazir", "out": {"dayanak": {"kayit": 0}, "sayilar": [{"deger": 7, "bos_saymaz": True}]}}, True),
    ({"tur": "hazir", "out": {"dayanak": {"kayit": None}, "sayilar": [{"deger": None}, {"deger": 7, "bos_saymaz": True}]}}, True),
    ({"tur": "hazir", "out": {"dayanak": {"kayit": 3}, "sayilar": [{"deger": 3}, {"deger": 7, "bos_saymaz": True}]}}, False),
])
def test_bos_mu_kural_tablosu(sonuc, bos):
    assert P._bos_mu(sonuc) is bos
