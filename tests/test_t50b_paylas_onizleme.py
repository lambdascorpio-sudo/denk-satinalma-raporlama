"""Tur 50-B (Mesaj 39 karar 7–10): Paylaş/Zamanla penceresinin sunucu sözleşmesi. Veriler uydurma.
Kapsar: alıcı önizlemesi satır sayısı (alıcı ∩ bakan; yalnız SAYI) · paylaşım teslimi KİŞİ BAŞINA (gelen_id + saat) ·
kutuya yazılamayan alıcıda kod + istek no · "Yeniden dene" yalnız gitmeyene (paylaşım dışı kimlik yok sayılır) ·
zamanlamada sonraki 3 gönderim + gönderim geçmişi (veri yok / boş yetki dahil) · Gelen kutusunda "Gönderdikleriniz"."""
from datetime import datetime

from app.services import rapor_paylasim as P
from tests.test_r3_paylasim_zamanlama import HAZIR, _rapor, kur  # noqa: F401  (kur = pytest fikstürü)


def _gorunum(c, hedef_tur, hedef_id, **kaynak):
    r = c.get("/api/raporlar/alici-gorunumu", params={"hedef_tur": hedef_tur, "hedef_id": hedef_id, **kaynak})
    assert r.status_code == 200, r.text
    return r.json()


# ═══ 1. Yetki önizlemesi: satır sayısı ═════════════════════════════════════════════════════════════════════════════

def test_onizleme_alicinin_satir_sayisi_bakaninkinden_buyuk_olmaz(kur):
    a, ids = kur["admin"], kur["ids"]
    rid = _rapor(a, "Önizleme 50B")
    ayse = _gorunum(a, "kullanici", ids["ayse"], rapor_id=rid)
    assert ayse["ayni"] is False and isinstance(ayse["satir"], int) and isinstance(ayse["benim_satir"], int)
    assert 0 < ayse["satir"] < ayse["benim_satir"]                      # yalnız A firması: yöneticiden az satır
    kendi = _gorunum(a, "kullanici", ids["admin"], rapor_id=rid)
    assert kendi["ayni"] is True and kendi["satir"] == kendi["benim_satir"] == ayse["benim_satir"]
    # gönderilemez: boş yetki → sayı yok, "bos" dolu
    bos = _gorunum(a, "kullanici", ids["bos"], rapor_id=rid)
    assert bos["bos"] and "satir" not in bos
    # hazır raporda da aynı alanlar
    h = _gorunum(a, "kullanici", ids["ayse"], hazir_id=HAZIR)
    assert isinstance(h["satir"], int) and h["benim_satir"] is not None and h["satir"] <= h["benim_satir"]


def test_onizleme_bakanin_gormedigi_satiri_saymaz(kur):
    """Ayşe (yalnız A) yöneticiye (A+B) bakınca: kesişim = Ayşe'nin kendisi → yönetici geniş olsa da sayı Ayşe'ninki."""
    ayse, ids = kur["ayse"], kur["ids"]
    j = _gorunum(ayse, "kullanici", ids["admin"], hazir_id=HAZIR)
    assert j["ayni"] is True and j["satir"] == j["benim_satir"]


# ═══ 2. Paylaş: kişi başı sonuç, hata, yeniden dene ═════════════════════════════════════════════════════════════════

def test_paylasim_teslimi_kisi_basina_gelen_kaydi_doner(kur):
    a, ids = kur["admin"], kur["ids"]
    rid = _rapor(a, "Kişi başı 50B")
    t = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": ids["ayse"]},
                                                                  {"tur": "kullanici", "id": ids["bos"]}]}).json()["teslim"]
    kisi = {k["id"]: k for k in t["kisiler"]}
    assert kisi[ids["ayse"]]["durum"] == "gitti" and isinstance(kisi[ids["ayse"]]["gelen_id"], int)
    assert kisi[ids["ayse"]]["zaman"] and kisi[ids["ayse"]]["kod"] is None
    assert kisi[ids["bos"]]["durum"] == "bos_yetki" and kisi[ids["bos"]]["gelen_id"] is None
    assert t["istek_no"] and len(t["istek_no"]) == 8
    # gelen_id gerçekten alıcının kaydı
    g = kur["ayse"].get(f"/api/raporlar/gelen/{kisi[ids['ayse']]['gelen_id']}")
    assert g.status_code == 200 and g.json()["rapor_id"] == rid


def test_kutuya_yazilamayan_alici_kod_ve_yeniden_dene_yalniz_ona(kur, monkeypatch):
    a, ids = kur["admin"], kur["ids"]
    rid = _rapor(a, "Hata 50B")
    asil = P._kutuya_yaz

    def bozuk(conn, uid, *x, **k):
        if uid == ids["mert"]:
            raise RuntimeError("disk dolu")
        return asil(conn, uid, *x, **k)

    monkeypatch.setattr(P, "_kutuya_yaz", bozuk)
    hedefler = [{"tur": "kullanici", "id": ids["ayse"]}, {"tur": "kullanici", "id": ids["mert"]}]
    t = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": hedefler}).json()["teslim"]
    kisi = {k["id"]: k for k in t["kisiler"]}
    assert (t["gonderilen"], t["hata"]) == (1, 1)
    assert kisi[ids["mert"]]["durum"] == "hata" and kisi[ids["mert"]]["kod"] == P.GELEN_YAZILAMADI
    assert kisi[ids["mert"]]["gelen_id"] is None and t["istek_no"]
    assert len(kur["mert"].get("/api/raporlar/gelen").json()["kayitlar"]) == 0
    monkeypatch.setattr(P, "_kutuya_yaz", asil)
    # yeniden dene: yalnız Mert; paylaşımda olmayan kimlik (bos) yok sayılır; Ayşe'ye ikinci kayıt düşmez
    t2 = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": hedefler,
                                                       "yeniden": [ids["mert"], ids["bos"]]}).json()["teslim"]
    assert [k["id"] for k in t2["kisiler"]] == [ids["mert"]] and t2["kisiler"][0]["durum"] == "gitti"
    assert len(kur["mert"].get("/api/raporlar/gelen").json()["kayitlar"]) == 1
    assert len(kur["ayse"].get("/api/raporlar/gelen").json()["kayitlar"]) == 1


def test_yeniden_dene_paylasim_sahibi_disinda_kapali(kur):
    a, ids = kur["admin"], kur["ids"]
    rid = _rapor(a, "Sahip 50B")
    hedefler = [{"tur": "kullanici", "id": ids["ayse"]}]
    a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": hedefler})
    r = kur["mert"].put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": hedefler, "yeniden": [ids["ayse"]]})
    assert r.status_code in (403, 404)


# ═══ 3. Zamanlama: sonraki 3, geçmiş; Gelen: Gönderdikleriniz ════════════════════════════════════════════════════

def test_sonraki_vadeler_uc_tane_artan():
    s = P.sonraki_vadeler("haftalik", 0, "08:00", datetime(2026, 10, 13, 9, 0))   # Salı
    assert s == ["2026-10-19 08:00", "2026-10-26 08:00", "2026-11-02 08:00"]
    assert P.sonraki_vadeler("aylik", 1, "09:00", datetime(2026, 12, 5)) == ["2027-01-01 09:00", "2027-02-01 09:00",
                                                                           "2027-03-01 09:00"]


def test_zamanlama_sonraki_uc_gecmis_ve_gonderdikleriniz(kur):
    a, ayse, ids = kur["admin"], kur["ayse"], kur["ids"]
    z = a.post("/api/raporlar/zamanlamalar", json={
        "hazir_id": HAZIR, "siklik": "haftalik", "gun": 0, "saat": "08:00", "kayan_donem": "tum", "bicim": "xlsx",
        "alicilar": [{"tur": "kullanici", "id": ids["ayse"]}, {"tur": "kullanici", "id": ids["bos"]}],
        "simdi_gonder": True}).json()
    assert len(z["sonraki_uc"]) == 3 and z["sonraki_uc"][0] == z["sonraki"] and z["sonraki_uc"] == sorted(z["sonraki_uc"])
    assert len(z["gecmis"]) == 1
    k = z["gecmis"][0]
    assert (k["gonderilen"], k["bos_yetki"], k["hata"], k["acilan"]) == (1, 1, 0, 0)
    # duraklatılınca sonraki yok
    d = a.put(f"/api/raporlar/zamanlamalar/{z['id']}", json={"aktif": False}).json()
    assert d["sonraki"] is None and d["sonraki_uc"] == [] and len(d["gecmis"]) == 1
    # Ayşe açınca gönderen "kaçı açtı"yı görür; Ayşe'nin kutusunda gönderdikleri yok
    gid = ayse.get("/api/raporlar/gelen").json()["kayitlar"][0]["id"]
    assert ayse.post(f"/api/raporlar/gelen/{gid}/okundu").status_code == 200
    g = a.get("/api/raporlar/gelen").json()["gonderdikleriniz"]
    zg = [x for x in g if x["tur"] == "zamanlama"]
    assert len(zg) == 1 and zg[0]["gitti"] == 1 and zg[0]["acilan"] == 1 and zg[0]["hata"] == 0
    assert ayse.get("/api/raporlar/gelen").json()["gonderdikleriniz"] == []
    assert a.get("/api/raporlar/zamanlamalar").json()[0]["gecmis"][0]["acilan"] == 1


def test_gonderdikleriniz_paylasim_teslimi(kur):
    a, ids = kur["admin"], kur["ids"]
    rid = _rapor(a, "Gönderdikleriniz 50B")
    a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": ids["ayse"]},
                                                             {"tur": "kullanici", "id": ids["mert"]}]})
    g = [x for x in a.get("/api/raporlar/gelen").json()["gonderdikleriniz"] if x["tur"] == "paylasim"]
    assert len(g) == 1 and g[0]["baslik"] == "Gönderdikleriniz 50B" and g[0]["gitti"] == 2 and g[0]["acilan"] == 0
    assert len(g[0]["alicilar"]) == 2
