"""Tur 49-Q — rapor oluşturucu sınırları (karar: "en çok 4 sayı saçma, seçebildiğim kadar seçmek isterim"; "eklenemese
de görmek isterim"): tabanın tüm ölçüleri tek raporda (her ölçünün değeri tek başına çalıştırılanla BİREBİR), düz tablo
ayırımı 4 düzey, eski 4'lük kayıtlı rapor bozulmaz, katalog seçilemeyen alanları nedeniyle listeler (yetki = yokluk:
dosyadan gelen serbest alan adı yetkisi olmayana sızmaz). Veriler uydurma."""
import json
import sqlite3

import pytest

from test_rapor_motoru import _run, para, teklif   # noqa: F401 (fixture)
from test_rapor_duzeltme import _kul, iptalli      # noqa: F401 (fixture)
from test_rapor_talep_tabani import _talep_tohum
from test_firma_yetki_detektor import _seed


def _katalog(c):
    r = c.get("/api/raporlar/katalog")
    assert r.status_code == 200, r.text
    return r.json()


def _esit_tek_tek(c, t, ks):
    """Tüm ölçülü rapor = her ölçünün tek başına raporu (toplam, n, her satır ve grup satırı, aynı sıra)."""
    t = {**t, "olculer": ks, "siralama": {"alan": "etiket", "yon": "artan"}}
    r = _run(c, t)
    assert r.status_code == 200, r.text
    b = r.json()
    assert [o["key"] for o in b["olculer"]] == ks

    def iz(s):
        return [(x["tur"], x.get("seviye"), x.get("etiket") if x["tur"] == "grup" else x.get("anahtar")) for x in s["satirlar"]]
    for k in ks:
        r1 = _run(c, {**t, "olculer": [k]})
        assert r1.status_code == 200, (k, r1.text)
        tek = r1.json()
        assert iz(b) == iz(tek), k
        assert b["toplam"]["degerler"][k] == tek["toplam"]["degerler"][k], k
        assert b["toplam"]["n"][k] == tek["toplam"]["n"][k], k
        assert [x["degerler"][k] for x in b["satirlar"]] == [x["degerler"][k] for x in tek["satirlar"]], k
        assert [x["n"][k] for x in b["satirlar"]] == [x["n"][k] for x in tek["satirlar"]], k
    return b


def test_siparis_tabani_tum_olculer_tek_raporda_tek_tek_ile_ayni(teklif):
    k = _katalog(teklif)
    ks = [o["key"] for o in k["olculer"] if not o["kilitli"]]
    assert len(ks) >= 8                                   # eski sınır 4
    assert k["sinirlar"]["olculer"] >= len(ks) and k["sinirlar"]["gruplar"] == 4
    b = _esit_tek_tek(teklif, {"taban": "kalem", "gruplar": ["firma", "ay"]}, ks)
    assert b["toplam"]["degerler"]["kalem_sayisi"] > 0 and b["toplam"]["degerler"]["harcama"] is not None
    for taban in ("siparis", "tedarikci", "firma", "urun"):
        _esit_tek_tek(teklif, {"taban": taban}, ks)


def test_teklif_tabani_tum_olculer(teklif):
    ks = [o["key"] for o in _katalog(teklif)["teklif"]["olculer"]]
    assert len(ks) >= 6
    b = _esit_tek_tek(teklif, {"taban": "teklif", "gruplar": ["firma", "para_birimi"]}, ks)
    assert b["toplam"]["degerler"]["teklif_sayisi"] == 7


def test_talep_tabani_tum_olculer(admin_client, db_path):
    _seed(db_path)
    _talep_tohum(db_path)
    ks = [o["key"] for o in _katalog(admin_client)["talep"]["olculer"]]
    assert len(ks) == 5
    b = _esit_tek_tek(admin_client, {"taban": "talep", "gruplar": ["durum"]}, ks)
    assert b["toplam"]["degerler"]["talep_kalem_sayisi"] >= 3


def test_dort_duzey_ayirim_ara_toplamlar_tutarli_bes_400(para):
    t = {"taban": "kalem", "gruplar": ["firma", "ay", "tedarikci", "para_birimi"], "olculer": ["kalem_sayisi", "harcama"]}
    r = _run(para, t)
    assert r.status_code == 200, r.text
    b = r.json()
    assert [g["dim"] for g in b["gruplar"]] == t["gruplar"]
    gruplar = [x for x in b["satirlar"] if x["tur"] == "grup"]
    assert {g["seviye"] for g in gruplar} == {0, 1, 2, 3}
    # her düzeyin kalem toplamı = genel toplam (toplanabilir ölçü; kalem hiçbir düzeyde kaybolmaz/çift sayılmaz)
    for lv in range(4):
        assert sum(g["degerler"]["kalem_sayisi"] for g in gruplar if g["seviye"] == lv) == b["toplam"]["degerler"]["kalem_sayisi"]
    assert sum(1 for x in b["satirlar"] if x["tur"] == "satir") == b["toplam"]["satir"]
    r = _run(para, {**t, "gruplar": t["gruplar"] + ["siparis_tipi"]})
    assert r.status_code == 400 and "gruplar" in r.json()["detail"]


def test_tavan_ustu_ve_tekrar_400(para):
    k = _katalog(para)
    ks = [o["key"] for o in k["olculer"] if not o["kilitli"]]
    assert _run(para, {"olculer": ks + [ks[0]]}).status_code == 400            # aynı ölçü iki kez
    assert _run(para, {"olculer": ks * 3}).status_code == 400                  # tavan (en uzun beyaz liste) üstü
    assert _run(para, {"olculer": []}).status_code == 400


def test_eski_dortlu_kayitli_rapor_bozulmaz_yeni_cok_olculu_kaydedilir(para):
    eski = {"taban": "tedarikci", "gruplar": ["firma"], "olculer": ["harcama", "siparis_sayisi", "kalem_sayisi", "otif"]}
    r = para.post("/api/raporlar", json={"name": "Eski dortlu", "tanim": eski})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    b = _run(para, rapor_id=rid)
    assert b.status_code == 200, b.text
    assert [o["key"] for o in b.json()["olculer"]] == eski["olculer"]
    assert b.json()["toplam"]["degerler"] == _run(para, eski).json()["toplam"]["degerler"]
    ks = [o["key"] for o in _katalog(para)["olculer"] if not o["kilitli"]]
    r = para.post("/api/raporlar", json={"name": "Cok olculu", "tanim": {"taban": "kalem", "olculer": ks}})
    assert r.status_code == 200, r.text
    kayit = next(x for x in para.get("/api/raporlar").json() if x["id"] == r.json()["id"])
    assert kayit["tanim"]["olculer"] == ks
    assert _run(para, rapor_id=r.json()["id"]).status_code == 200


def _gorunmeyen(k, tur, key):
    return next((x for x in k["gorunmeyen"] if x["tur"] == tur and x["key"] == key), None)


def test_katalog_secilemeyenler_nedeniyle_secilebilir_listeler_degismez(iptalli, db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO field_registry(key, label, entity, source) VALUES ('gizli_urun_alani', 'GizliUrunEtiketi', "
              "'products', 'excel')")
    c.commit()
    c.close()
    u = _kul(iptalli, "u_49q", ["raporlar", "siparisler", "kisi.satinalmaci_adi"])   # 53-P5: ad açık (kapalıda satır hiç yok)
    k = _katalog(u)
    assert k["teklif"] is None and "teklif" not in [t["key"] for t in k["tabanlar"]]      # seçilebilir liste aynı
    # sipariş seçicisine özgü seçilemeyen, sipariş seçilebilir listesinde OLAMAZ (aynı anahtar hem seçilir hem değil)
    secilir = {("olcu", o["key"]) for o in k["olculer"]} | {("boyut", b["dim"]) for b in k["boyutlar"]}
    for x in k["gorunmeyen"]:
        assert x["grup"] != "siparis" or (x["tur"], x["key"]) not in secilir, x
        assert x["neden"] and x["grup"] in ("siparis", "teklif", "talep", "hepsi")
    g = _gorunmeyen(k, "olcu", "teklif_sayisi")
    assert g and g["grup"] == "hepsi" and "Teklifler" in g["neden"] and "yetkin yok" in g["neden"]
    g = _gorunmeyen(k, "olcu", "kalem_teklif_en_dusuk")
    assert g and g["grup"] == "siparis" and "yetkin yok" in g["neden"]
    g = _gorunmeyen(k, "boyut", "tedarikci")
    assert g and "Tedarikçiler" in g["neden"]
    assert _gorunmeyen(k, "boyut", "alan:satinalmaci")["neden"] == "Kişi bazlı veriyi görme izniniz yok"
    assert _gorunmeyen(k, "boyut", "talep_eden")["grup"] == "talep"
    # yetki = yokluk: içeri aktarılan dosyanın serbest alan adı (Ürünler ekranı kapalı) hiçbir listede yok
    assert "GizliUrunEtiketi" not in json.dumps(k, ensure_ascii=False)
    # aynı kişi gizli boyutla istek atarsa yine kapı (liste salt bilgi; yetki açmaz)
    assert _run(u, {"taban": "siparis", "gruplar": ["tedarikci"]}).status_code == 403
    assert _run(u, {"taban": "kalem", "olculer": ["kalem_teklif_en_dusuk"]}).status_code == 403


def test_katalog_yuklenmemis_veri_ve_yetkili_kullanici(para):
    # para tohumunda satınalmacı sütunu yok → yönetici için "yüklenmemiş"; ekranları açık → yetki nedeni yok
    k = _katalog(para)
    g = _gorunmeyen(k, "boyut", "alan:satinalmaci")
    assert g and g["neden"].startswith("Bu veri yüklenmemiş")
    assert not [x for x in k["gorunmeyen"] if "yetkin yok" in x["neden"] or "izniniz yok" in x["neden"]]


def test_katalog_satinalmaci_verisi_varsa_secilebilir(iptalli):
    k = _katalog(iptalli)                                    # iptalli tohumunda buyer dolu, yönetici ekip.kisi'li
    assert "alan:satinalmaci" in {b["dim"] for b in k["boyutlar"]}
    assert _gorunmeyen(k, "boyut", "alan:satinalmaci") is None
