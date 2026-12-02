"""Tur 83-E — gönderilen rapor görüntüsü (karar: "10 kalemlik rapor gönderdim ekiplere, 5 kalem gitti") ve Yönetici'nin
kullanıcı bazlı "Gönderilenler" görünümü. Veriler uydurma (test_firma_yetki_detektor seed'i + sahte dönem özeti ucu)."""
import json
import sqlite3
from datetime import datetime, timedelta

from app.services import rapor_paylasim as P
from tests import test_firma_yetki_detektor as D
from tests.test_r3_paylasim_zamanlama import HAZIR, _geri_al, _zamanla, kur  # noqa: F401 (kur: fikstür)


def _sahte_donem_ozeti(monkeypatch, cagrilar):
    """Dönem özeti ucunun yerine: İlk N kadar ürün satırı (34 ürün içinden) — alınan parametreler kaydedilir."""
    from app.routers import quotes

    def sahte(**kw):
        cagrilar.append(kw)
        n = kw["n"]
        return {"n": n, "urun_sayisi": 34, "siralama": {"sira": kw.get("sira") or "harcama"},
                "urunler": [{"product_id": i + 1, "urun": f"Ürün {i + 1}", "urun_kodu": f"U{i + 1}",
                             "harcama_try": 1000 - i, "adet": 10, "siparis": 1, "kalem": 1} for i in range(n)],
                "tasarruf_ilk_n": {"tl": 100.0, "kalem": n, "para_birimleri": []},
                "dayanak": {"kalem": 40, "diger_teklifli_kalem": 38, "olasi_bag_kalem": 0}}
    monkeypatch.setattr(quotes, "donem_ozeti", sahte)


def _kos(kur):
    return P.vadesi_gelenler(datetime.now() + timedelta(days=1))


def _gelen_ozet(c):
    kutu = [k for k in c.get("/api/raporlar/gelen").json()["kayitlar"] if k["tur"] != "bilgi"]
    assert len(kutu) == 1, kutu
    r = c.get(f"/api/raporlar/gelen/{kutu[0]['id']}")
    assert r.status_code == 200, r.text
    return r.json()


def test_ilk_n_10_goruntude_10_satir_ve_parametreler_birebir(kur, monkeypatch):
    cagrilar = []
    _sahte_donem_ozeti(monkeypatch, cagrilar)
    a = kur["admin"]
    z = _zamanla(a, hazir_id="donem-ozeti", kayan_donem="sabit", siklik="haftalik", gun=0, bicim="pdf",
                 alicilar=[{"tur": "kullanici", "id": kur["ids"]["admin"]}],
                 kapsam={"firma": D.A, "yil": 2026, "f": [], "n": 10, "sira": "miktar", "birim": "AD", "hizmet": [1]})
    _geri_al(kur["db"], z["id"])
    _kos(kur)
    g = _gelen_ozet(a)
    # kök neden: görüntü sabit 5 satıra kesiliyordu (İlk 5 / 34) — İlk N = 10 → 10 satır, toplam 34 yazılır
    assert len(g["ozet"]["satirlar"]) == 10
    assert g["ozet"]["satir_sayisi"] == 34
    # parametreler kaynağa birebir: n, sıralama, birim, hizmet, firma, yıl
    son = cagrilar[-1]
    assert (son["n"], son["sira"], son["birim"], son["hizmet"]) == (10, "miktar", "AD", [1])
    assert (son["company_id"], son["year"]) == (D.A, 2026)
    # görüntünün kapsamı parametreleri yazar ("Denk'te aç" aynı parametrelerle açar)
    assert g["kapsam"]["parametre"] == {"n": 10, "sira": "miktar", "birim": "AD", "hizmet": [1]}
    assert g["kapsam"]["firma"] == "A01" and g["kapsam"]["yil"] == 2026


def test_ozet_satir_tavani_hazir_ve_kayitli():
    hazir = {"tur": "hazir", "baslik": "H", "out": {"tablo": {"sutunlar": [{"anahtar": "a"}], "satir_sayisi": 60,
                                                             "satirlar": [{"a": i} for i in range(60)]}}}
    assert len(P.ozet(hazir)["satirlar"]) == P.GORUNTU_SATIR == 50
    assert P.ozet(hazir)["satir_sayisi"] == 60
    hazir["out"]["tablo"]["satirlar"] = [{"a": i} for i in range(12)]
    assert len(P.ozet(hazir)["satirlar"]) == 12
    kayitli = {"tur": "kayitli", "baslik": "K", "out": {"olculer": [], "satirlar": [
        {"tur": "grup", "etiket": f"S{i}", "degerler": {}} for i in range(12)], "dayanak": {"satir": 12}}}
    assert len(P.ozet(kayitli)["satirlar"]) == 12


def _ayse_gonderir(kur):
    ayse = kur["ayse"]
    z = _zamanla(ayse, alicilar=[{"tur": "kullanici", "id": kur["ids"]["mert"]}])
    _geri_al(kur["db"], z["id"])
    _kos(kur)
    return z


def test_yonetici_kullanici_secer_gonderimleri_ve_goruntuyu_gorur_denetim(kur):
    a, ids = kur["admin"], kur["ids"]
    _ayse_gonderir(kur)
    r = a.get("/api/raporlar/gonderilenler", params={"kullanici_id": ids["ayse"]})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["kullanici_id"] == ids["ayse"]
    assert {u["id"] for u in d["kullanicilar"]} >= {ids["ayse"], ids["mert"], ids["admin"]}
    assert len(d["kayitlar"]) == 1
    k = d["kayitlar"][0]
    assert k["tur"] == "zamanlama" and k["alicilar"] == ["mert"] and k["zamanlama"]
    assert k["gelen_id"] and k["goruntu_alici"] == "mert"
    v = a.get(f"/api/raporlar/gonderilenler/kayit/{k['gelen_id']}")
    assert v.status_code == 200, v.text
    vj = v.json()
    assert vj["gonderen"] == "ayse" and vj["goruntu_alici"] == "mert" and vj["ozet"] is not None
    assert vj["dosya"] is False                                   # Excel alıcınındır
    # görüntüyü açmak alıcının kutusunu okundu yapmaz
    mk = kur["mert"].get("/api/raporlar/gelen").json()["kayitlar"]
    assert [x["okundu"] for x in mk if x["id"] == k["gelen_id"]] == [False]
    c = sqlite3.connect(kur["db"])
    liste = c.execute("SELECT target FROM audit_log WHERE action='rapor_gonderilenler' AND ok=1").fetchall()
    goruntu = c.execute("SELECT target, detail FROM audit_log WHERE action='rapor_gonderim_goruntu'").fetchall()
    c.close()
    assert liste == [(str(ids["ayse"]),)]
    assert len(goruntu) == 1 and goruntu[0][0] == str(k["gelen_id"])
    assert json.loads(goruntu[0][1]) == {"gonderen": ids["ayse"], "alici": ids["mert"]}


def test_yonetici_olmayan_baskasini_goremez_403_kendi_listesi_goruntusuz(kur):
    ids = kur["ids"]
    _ayse_gonderir(kur)
    mert, ayse = kur["mert"], kur["ayse"]
    assert mert.get("/api/raporlar/gonderilenler", params={"kullanici_id": ids["ayse"]}).status_code == 403
    kendi = ayse.get("/api/raporlar/gonderilenler")
    assert kendi.status_code == 200
    kj = kendi.json()
    assert kj["kullanicilar"] == [] and len(kj["kayitlar"]) == 1
    assert kj["kayitlar"][0]["gelen_id"] is None                   # gönderen alıcının görüntüsünü açamaz
    gid = mert.get("/api/raporlar/gelen").json()["kayitlar"][0]["id"]
    assert ayse.get(f"/api/raporlar/gonderilenler/kayit/{gid}").status_code == 403
    assert mert.get(f"/api/raporlar/gonderilenler/kayit/{gid}").status_code == 403
    # kendi kimliğiyle istek (parametre verilse de) 200; olmayan kullanıcı Yönetici'ye 404
    assert ayse.get("/api/raporlar/gonderilenler", params={"kullanici_id": ids["ayse"]}).status_code == 200
    assert kur["admin"].get("/api/raporlar/gonderilenler", params={"kullanici_id": 999999}).status_code == 404
    c = sqlite3.connect(kur["db"])
    assert c.execute("SELECT COUNT(*) FROM audit_log WHERE action LIKE 'rapor_gonder%'").fetchone()[0] == 0
    c.close()


def test_bilgi_kaydi_gonderim_degildir_404(kur):
    a, ids = kur["admin"], kur["ids"]
    z = _zamanla(a, alicilar=[{"tur": "kullanici", "id": ids["bos"]}])     # boş yetki → kurana bilgi kaydı
    _geri_al(kur["db"], z["id"])
    _kos(kur)
    bilgi = [k for k in a.get("/api/raporlar/gelen").json()["kayitlar"] if k["tur"] == "bilgi"]
    assert bilgi
    assert a.get(f"/api/raporlar/gonderilenler/kayit/{bilgi[0]['id']}").status_code == 404
