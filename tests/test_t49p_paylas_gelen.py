"""Tur 49-P (kullanıcı canlı kullanım: "rapor kurmada ve göndermede sorun var; gelen kutusuna rapor düşmüyor; paylaş dedim
gitmedi kimseye"). Kök neden: Paylaş yalnız kütüphane görünürlüğü yazıyordu (Gelen raporlar'a hiçbir şey düşmüyordu) ve
zamanlamanın ilk gönderimi bir sonraki vadeyi (haftalık → gelecek hafta) bekliyordu, "şimdi gönder" yoktu.
Kapsar: paylaşım → alıcının kutusunda kayıt + okunmamış sayacı + alıcı KENDİ yetkisiyle · yetkisiz alıcıya gitmez (sayılır)
· aynı paylaşım tekrar kaydedilince ikinci kayıt yok · "Şimdi gönder" (kurarken ve sonradan) hazır rapor + oluşturucu raporu,
Tur 48-R raporları dahil · zamanlanmış kaydın sahte saatle tetiklenmesi (kurulduğu dakika dahil). Veriler uydurma."""
import sqlite3
from datetime import datetime, timedelta

import pytest

from app.services import rapor_paylasim as P
from tests.test_r3_paylasim_zamanlama import _isaretsiz, _rapor, kur  # noqa: F401  (kur = pytest fikstürü)


def _kutu(c):
    r = c.get("/api/raporlar/gelen")
    assert r.status_code == 200, r.text
    return r.json()


def _sayi(c):
    return c.get("/api/raporlar/gelen/sayi").json()["okunmamis"]


# ═══ 1. Paylaş → Gelen raporlar ═══════════════════════════════════════════════════════════════════════════════════

def test_paylas_alicinin_gelen_kutusuna_duser_kendi_yetkisiyle(kur):
    a, ayse, mert, ids = kur["admin"], kur["ayse"], kur["mert"], kur["ids"]
    rid = _rapor(a, "Ortak harcama 49P")
    assert _sayi(ayse) == 0
    r = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": ids["ayse"]},
                                                                  {"tur": "kullanici", "id": ids["admin"]}]})
    assert r.status_code == 200, r.text
    t = r.json()["teslim"]
    assert (t["gonderilen"], t["bos_yetki"], t["hata"]) == (2, 0, 0)          # Tur 89-G: kendini seçen kendine de alır
    kutu = _kutu(ayse)
    assert kutu["okunmamis"] == 1 and _sayi(ayse) == 1
    g = kutu["kayitlar"][0]
    assert g["baslik"] == "Ortak harcama 49P" and g["rapor_id"] == rid and g["paylasan"] and not g["okundu"]
    tam = ayse.get(f"/api/raporlar/gelen/{g['id']}")
    assert tam.status_code == 200 and tam.json()["ozet"]["tur"] == "kayitli"
    _isaretsiz(tam)                                                            # ayse yalnız A: B işareti sızmaz
    assert ayse.post(f"/api/raporlar/gelen/{g['id']}/okundu").status_code == 200
    assert _sayi(ayse) == 0
    # paylaşılmayan kişi ve paylaşan: kutu boş; başkasının kaydı 404
    assert _kutu(mert)["kayitlar"] == [] and len(_kutu(a)["kayitlar"]) == 1
    assert mert.get(f"/api/raporlar/gelen/{g['id']}").status_code == 404
    # aynı paylaşım yeniden kaydedilince ikinci kayıt yok; yeni eklenen kişiye düşer
    r = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": ids["ayse"]},
                                                                  {"tur": "kullanici", "id": ids["mert"]}]})
    assert r.json()["teslim"]["gonderilen"] == 1
    assert len(_kutu(ayse)["kayitlar"]) == 1 and _kutu(mert)["okunmamis"] == 1


def test_paylas_yetkisiz_aliciya_gitmez_sayilir(kur):
    a, ids = kur["admin"], kur["ids"]
    rid = _rapor(a, "Yetki sınaması")
    r = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": ids["bos"]},
                                                                  {"tur": "kullanici", "id": ids["ekransiz"]},
                                                                  {"tur": "profil", "id": kur["p_a"]}]})
    assert r.status_code == 200, r.text
    t = r.json()["teslim"]
    assert (t["alici"], t["gonderilen"], t["bos_yetki"], t["hata"]) == (4, 2, 2, 0)   # profil A: ayse + mert
    c = sqlite3.connect(kur["db"])
    assert c.execute("SELECT COUNT(*) FROM gelen_raporlar WHERE kullanici_id IN (?,?)",
                     (ids["bos"], ids["ekransiz"])).fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM gelen_raporlar WHERE kullanici_id IN (?,?) AND zamanlama_id IS NULL",
                     (ids["ayse"], ids["mert"])).fetchone()[0] == 2


def test_paylasim_kaldirma_ve_alici_degistiremez(kur):
    a, ayse, ids = kur["admin"], kur["ayse"], kur["ids"]
    rid = _rapor(a, "Kaldırma")
    a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": ids["ayse"]}]})
    r = a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": []})
    assert r.status_code == 200 and r.json()["teslim"]["gonderilen"] == 0
    # paylaşım kalkınca rapor ayşe'ye görünmez: değiştiremez, varlığı da söylenmez (404)
    assert ayse.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": []}).status_code == 404
    a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": ids["ayse"]}]})
    assert ayse.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": []}).status_code == 403   # alıcı ≠ sahip


# ═══ 2. Zamanla → "Şimdi gönder" ve sahte saatle tetik ═══════════════════════════════════════════════════════════

YENI_RAPORLAR = ("donem-ozeti", "acik-tedarikci", "acik-gecikme", "siparis-aliskanligi", "siparis-aliskanligi-tedarikci",
                 "teslim-durumu")


@pytest.mark.parametrize("hazir_id", YENI_RAPORLAR)
def test_simdi_gonder_hazir_rapor_kurarken(kur, hazir_id):
    a, ayse, ids = kur["admin"], kur["ayse"], kur["ids"]
    r = a.post("/api/raporlar/zamanlamalar", json={
        "hazir_id": hazir_id, "siklik": "haftalik", "gun": (datetime.now().weekday() + 3) % 7, "saat": "08:00",
        "kayan_donem": "tum", "bicim": "xlsx", "alicilar": [{"tur": "kullanici", "id": ids["ayse"]}],
        "simdi_gonder": True})
    assert r.status_code == 200, r.text
    s = r.json()["simdi"]
    assert (s["gonderilen"], s["hata"]) == (1, 0), s
    assert r.json()["son_calisma"] is None                                     # takvim değişmez
    kutu = _kutu(ayse)
    assert kutu["okunmamis"] == 1 and kutu["kayitlar"][0]["hazir_id"] == hazir_id
    assert ayse.get(f"/api/raporlar/gelen/{kutu['kayitlar'][0]['id']}").status_code == 200


def test_simdi_gonder_sonradan_ve_yetki(kur, monkeypatch):
    # Tur 60-B2 (DOGRULAMA-60B 3): saat sabit — iki basış dakika sınırının iki yanına düşüp testi kırmasın (sınır vakası
    # ayrı testte: test_t60b2_yetki::test_simdi_gonder_dakika_sinirinda_ikinci_basis_tek_teslim)
    from app.routers import raporlar as RR
    monkeypatch.setattr(RR, "_simdi", lambda: datetime(2026, 10, 17, 9, 30, 30))
    a, ayse, mert, ids = kur["admin"], kur["ayse"], kur["mert"], kur["ids"]
    rid = _rapor(a, "Oluşturucu zamanlı")
    z = a.post("/api/raporlar/zamanlamalar", json={
        "rapor_id": rid, "siklik": "aylik", "gun": 28, "saat": "08:00", "kayan_donem": "sabit",
        "alicilar": [{"tur": "kullanici", "id": ids["ayse"]}, {"tur": "kullanici", "id": ids["bos"]}]}).json()
    assert "simdi" not in z and _sayi(ayse) == 0
    r = a.put(f"/api/raporlar/zamanlamalar/{z['id']}", json={"simdi_gonder": True})
    assert r.status_code == 200, r.text
    s = r.json()["simdi"]
    assert (s["gonderilen"], s["bos_yetki"], s["hata"]) == (1, 1, 0)
    assert _sayi(ayse) == 1
    _isaretsiz(ayse.get(f"/api/raporlar/gelen/{_kutu(ayse)['kayitlar'][0]['id']}"))
    # kurana bilgi: "1 alıcıya boş olduğu için gitmedi"
    assert any(x["tur"] == "bilgi" and "boş olduğu için gitmedi" in (x["cevap"] or "") for x in _kutu(a)["kayitlar"])
    # pencere içinde (aynı an) ikinci basış: ikinci kayıt yok
    assert a.put(f"/api/raporlar/zamanlamalar/{z['id']}", json={"simdi_gonder": True}).json()["simdi"]["gonderilen"] == 0
    assert len(_kutu(ayse)["kayitlar"]) == 1
    # başkasının zamanlaması: varlığı söylenmez
    assert mert.put(f"/api/raporlar/zamanlamalar/{z['id']}", json={"simdi_gonder": True}).status_code == 404


def test_zamanlanmis_kayit_sahte_saatle_tetiklenir_kuruldugu_dakika_dahil(kur):
    a, ayse, ids = kur["admin"], kur["ayse"], kur["ids"]
    simdi = datetime.now().replace(second=0, microsecond=0)
    z = a.post("/api/raporlar/zamanlamalar", json={
        "hazir_id": "donem-ozeti", "siklik": "gunluk", "saat": simdi.strftime("%H:%M"), "kayan_donem": "tum",
        "alicilar": [{"tur": "kullanici", "id": ids["ayse"]}]}).json()
    c = sqlite3.connect(kur["db"])
    c.execute("UPDATE rapor_zamanlama SET olusma = ? WHERE id = ?", (simdi.strftime(P.ZAMAN_BICIMI), z["id"]))
    c.commit()
    c.close()
    # saat "şimdi"ye kuruldu: aynı dakika vadesi çalışır (eskiden ertesi güne kalıyordu)
    sonuc = P.vadesi_gelenler(simdi + timedelta(seconds=30))
    assert len(sonuc) == 1 and sonuc[0]["gonderilen"] == 1
    assert P.vadesi_gelenler(simdi + timedelta(seconds=50)) == []              # aynı vade bir kez
    assert len(P.vadesi_gelenler(simdi + timedelta(days=1))) == 1              # ertesi gün yine
    assert _kutu(ayse)["okunmamis"] == 2
