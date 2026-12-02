"""Tur 53 P0b (Mesaj 38) — Ayarlar sözleşmesi: kural kayıt defteri (app/ayar_kayit.py), GET /api/ayarlar/kurallar,
GET /api/ayarlar/bekleyen, GET /api/categories/kategorisiz, /api/settings/denetim çoklu eylem.
Tüm firma/ürün/kullanıcı adları UYDURMADIR (kırmızı çizgi 2)."""
import re
import sqlite3

import pytest

from app import ayar_kayit as K
from app.services.analytics import metrikler as M
from app.services.analytics import nakliye as NK
from app.services.ekip import ayar as EKIP

UCLAR = ("/api/ayarlar/kurallar", "/api/ayarlar/bekleyen", "/api/categories/kategorisiz")


def _db(db_path):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    return c


# ═══ 1. Kapsama detektörü — kaynaktaki her ayar anahtarı kayıtta ═══════════════════════════════════════════════════

def _kaynak_anahtarlari():
    """Kayıt modülünden BAĞIMSIZ okunan kaynak: metrikler.AYARLAR · ekip VARSAYILAN · onay_siniri · evrak tipleri ·
    nakliye modülünün `nakliye_*` ayar sabitleri."""
    nakliye = {v for v in vars(NK).values() if isinstance(v, str) and re.fullmatch(r"nakliye_[a-z_]+", v)}
    assert nakliye >= {"nakliye_kalem_kurali", "nakliye_pencere_gun"}
    return ({("settings", k) for k in set(M.AYARLAR) | {"onay_siniri", "teklif_analizi_evrak_tipleri"} | nakliye}
            | {("ekip_ayar", k) for k in EKIP.VARSAYILAN})


def test_kapsama_her_kaynak_anahtari_kayitta():
    kayitta = {(d, k) for kural in K.KURALLAR for d, k in kural.yazim}
    eksik = sorted(f"{d}:{k}" for d, k in _kaynak_anahtarlari() - kayitta)
    assert eksik == [], "kayıtta olmayan ayar anahtarı (app/ayar_kayit.py KURALLAR'a ekleyin): " + ", ".join(eksik)
    assert K.eksik_anahtarlar() == []


def test_kayit_tutarli():
    anahtarlar = [k.anahtar for k in K.KURALLAR]
    assert len(anahtarlar) == len(set(anahtarlar)) == 36
    yazim = [(d, k) for kural in K.KURALLAR for d, k in kural.yazim]
    assert len(yazim) == len(set(yazim)), "bir ayar anahtarı iki kuralda"
    for kural in K.KURALLAR:
        assert kural.konu in K.KONU_ADI and kural.tur in K.TURLER and kural.ad and kural.kullanan, kural.anahtar
    assert [k.anahtar for k in K.KURALLAR if k.firma_istisnasi] == ["onay_siniri"]
    seri = K.KURAL["seri_onay_adet"]
    assert set(seri.yazim) == {("ekip_ayar", "toplu_onay_adet"), ("settings", "yonetici_seri_onay_min_onay")}


def test_varsayilan_kaynaktan_turetilir():
    for kural in K.KURALLAR:
        for d, k in kural.yazim:
            if d == "ekip_ayar":
                assert K.anahtar_varsayilani(d, k) == EKIP.VARSAYILAN[k], k
            elif k in M.AYARLAR:
                assert K.anahtar_varsayilani(d, k) == M.AYARLAR[k][0], k
    assert K.varsayilan(K.KURAL["onay_siniri"]) is None


# ═══ 2. Uçlar ═══════════════════════════════════════════════════════════════════════════════════════════════════════

def _izleyici(c):
    assert c.post("/api/auth/users", json={"username": "uyd_izle", "password": "Gecici-1234",
                                           "role": "viewer"}).status_code == 200
    c.post("/api/auth/logout")
    c.post("/api/auth/login", json={"username": "uyd_izle", "password": "Gecici-1234"})
    assert c.post("/api/auth/change-password", json={"old_password": "Gecici-1234",
                                                     "new_password": "Izleyici-Sifre-26"}).status_code == 200
    return c


def test_izleyici_uc_uctan_403(admin_client):
    for u in UCLAR:
        assert admin_client.get(u).status_code == 200, u
    c = _izleyici(admin_client)
    for u in UCLAR:
        assert c.get(u).status_code == 403, u


def test_kurallar_varsayilan_sunucudan_ve_kayit_yok(admin_client):
    d = admin_client.get("/api/ayarlar/kurallar").json()
    assert d["toplam"] == 36 and len(d["kurallar"]) == 36
    assert sum(k["kural_sayisi"] for k in d["konular"]) == 36
    kr = {k["anahtar"]: k for k in d["kurallar"]}
    g = kr["analiz_gecikme_esik_gun"]
    assert g["varsayilan"] == M.AYARLAR["analiz_gecikme_esik_gun"][0] == g["deger"]
    assert g["varsayilandan_farkli"] is False and g["aciklama"] == M.AYARLAR["analiz_gecikme_esik_gun"][1]
    assert g["son_degisiklik"]["durum"] == "kayit_yok"          # "değişmedi" DEĞİL
    o = kr["onay_siniri"]
    assert o["varsayilan"] is None and o["deger"] is None and o["varsayilandan_farkli"] is None
    assert o["firma_istisnasi"] == []
    assert kr["az_veri_esik"]["varsayilan"] == EKIP.VARSAYILAN["az_veri_esik"]
    # conftest varsayılanı () yapar (eski davranış) — kayıt kaynağı ÇALIŞMA ANINDA okur, kopyalamaz
    from app.services.analytics import tasarruf as TS
    assert kr["teklif_analizi_evrak_tipleri"]["varsayilan"] == list(TS.TEKLIF_EVRAK_VARSAYILAN)
    assert kr["nakliye_kalem_kurali"]["deger"] == [] and kr["nakliye_kalem_kurali"]["firma_istisnasi"] is None
    for k in d["kurallar"]:
        assert set(k) >= {"anahtar", "konu", "ad", "birim", "deger", "varsayilan", "min", "maks", "tur", "kullanan",
                          "firma_istisnasi", "son_degisiklik", "anahtarlar"}, k["anahtar"]


def test_kurallar_son_degisiklik_ve_firma_istisnasi(admin_client, db_path):
    c = _db(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES (901, 'UYD1', 'Uydurma Firma A')")
    c.commit()
    c.close()
    assert admin_client.put("/api/settings/analiz_gecikme_esik_gun", json={"value": "120"}).status_code == 200
    assert admin_client.put("/api/settings/onay_siniri:901", json={"value": "250000"}).status_code == 200
    assert admin_client.post("/api/ekip/ayar", json={"toplu_onay_adet": 7}).status_code == 200
    kr = {k["anahtar"]: k for k in admin_client.get("/api/ayarlar/kurallar").json()["kurallar"]}
    g = kr["analiz_gecikme_esik_gun"]
    assert g["deger"] == 120 and g["varsayilandan_farkli"] is True
    s = g["son_degisiklik"]
    assert s["durum"] == "var" and s["kullanici"] == "admin" and s["eski"] is None and s["yeni"] == "120" and s["ts"]
    fi = kr["onay_siniri"]["firma_istisnasi"]
    assert [(f["firma_id"], f["firma_adi"], f["deger"]) for f in fi] == [(901, "Uydurma Firma A", 250000.0)]
    assert fi[0]["son_degisiklik"]["durum"] == "var"
    assert kr["onay_siniri"]["son_degisiklik"]["durum"] == "kayit_yok"      # genel sınır değişmedi, istisna ayrı
    so = kr["seri_onay_adet"]
    assert so["degerler_farkli"] is True and so["deger"] is None and so["varsayilandan_farkli"] is None
    assert {a["anahtar"]: a["deger"] for a in so["anahtarlar"]} == {"toplu_onay_adet": 7,
                                                                     "yonetici_seri_onay_min_onay": 5}
    assert so["son_degisiklik"]["eylem"] == "ekip_ayar"


def test_bekleyen_alanlar_ve_hesaplanamadi(admin_client, monkeypatch):
    assert admin_client.post("/api/auth/users", json={"username": "uyd_yeni", "password": "Gecici-1234",
                                                      "role": "viewer"}).status_code == 200
    d = admin_client.get("/api/ayarlar/bekleyen").json()
    assert set(d) == {"veri_duzeltme", "kategorisiz_urun", "ilk_giris_yok", "son_yedek", "son_yukleme"}
    assert d["veri_duzeltme"]["sekmeler"].keys() == {"elle", "benzer", "kayit"}
    assert d["kategorisiz_urun"] == 0
    ig = d["ilk_giris_yok"]
    assert [u["username"] for u in ig["kullanicilar"]] == ["uyd_yeni"] and ig["n"] == 1 and ig["kayit_baslangic"]
    assert d["son_yukleme"]["ts"] is None

    from app.services import veri_duzeltme as V

    def _boz(conn):
        raise RuntimeError("uydurma hata")
    monkeypatch.setattr(V, "ozet", _boz)
    d = admin_client.get("/api/ayarlar/bekleyen").json()
    assert d["veri_duzeltme"] == "hesaplanamadi"                  # 0 uydurulmaz
    assert d["kategorisiz_urun"] == 0 and isinstance(d["ilk_giris_yok"], dict)   # diğer alanlar düşmez


def test_kategorisiz_sayfalama_toplam(admin_client, db_path):
    c = _db(db_path)
    c.execute("INSERT INTO product_categories(id, name) VALUES (51, 'Uydurma Kategori')")
    rows = [(i, f"UYD-{i:03d}", f"Uydurma ürün {i:03d}", None) for i in range(1, 8)]
    rows += [(20, "UYD-020", "Kategorili ürün", 51), (21, "UYD-021", "Silinmiş kategorili", 999)]
    c.executemany("INSERT INTO products(id, code, name, category_id) VALUES (?,?,?,?)", rows)
    c.commit()
    c.close()
    s1 = admin_client.get("/api/categories/kategorisiz", params={"sayfa": 1, "boyut": 3}).json()
    s3 = admin_client.get("/api/categories/kategorisiz", params={"sayfa": 3, "boyut": 3}).json()
    assert s1["toplam"] == s3["toplam"] == 8                     # 7 boş + 1 silinmiş kategori; kategorili hariç
    assert len(s1["kayitlar"]) == 3 and len(s3["kayitlar"]) == 2
    tum = admin_client.get("/api/categories/kategorisiz", params={"boyut": 200}).json()["kayitlar"]
    assert 20 not in {r["id"] for r in tum} and 21 in {r["id"] for r in tum}
    assert all(r["harcama"] is None for r in tum)                 # kalemsiz ürün: harcama bilinmiyor, 0 değil
    agac = admin_client.get("/api/categories/").json()
    assert agac["uncategorized"]["products"] == s1["toplam"]      # ağaçla aynı küme
    assert admin_client.get("/api/ayarlar/bekleyen").json()["kategorisiz_urun"] == 8
    assert admin_client.get("/api/categories/kategorisiz", params={"boyut": 500}).status_code == 422


def test_denetim_coklu_eylem(admin_client, db_path):
    c = _db(db_path)
    c.executemany("INSERT INTO audit_log(username, action, target, ok) VALUES ('uyd', ?, 'x', 1)",
                  [("uyd_a",), ("uyd_a",), ("uyd_b",), ("uyd_c",)])
    c.commit()
    c.close()
    tek = admin_client.get("/api/settings/denetim", params={"eylem": "uyd_a"}).json()
    assert tek["toplam"] == 2 and {k["action"] for k in tek["kayitlar"]} == {"uyd_a"}
    cok = admin_client.get("/api/settings/denetim", params={"eylem": "uyd_a,uyd_b"}).json()
    assert cok["toplam"] == 3 and {k["action"] for k in cok["kayitlar"]} == {"uyd_a", "uyd_b"}
    bosluk = admin_client.get("/api/settings/denetim", params={"eylem": " uyd_b , uyd_c ,"}).json()
    assert bosluk["toplam"] == 2


# ═══ Tur 53 P1 — ekip ayarı denetim detayında eski → yeni; birleşik kural metni ════════════════════════════════════

def test_ekip_ayar_denetim_eski_yeni_ve_son_degisiklik(admin_client, db_path):
    """POST /api/ekip/ayar denetim detayı eski → yeni taşır; kurallar ucu ekip anahtarının son değişikliğinde gösterir.
    Eski = o anki ETKİN değer (kayıt yoksa varsayılan) — "None" yazılmaz."""
    assert admin_client.post("/api/ekip/ayar", json={"yavas_gun": 12}).status_code == 200
    assert admin_client.post("/api/ekip/ayar", json={"yavas_gun": 9, "mukerrer_gun": 3}).status_code == 200
    c = _db(db_path)
    rows = c.execute("SELECT detail FROM audit_log WHERE action='ekip_ayar' AND ok=1 ORDER BY id").fetchall()
    c.close()
    import json
    d1, d2 = (json.loads(r["detail"]) for r in rows[-2:])
    assert d1["eski"] == {"yavas_gun": EKIP.VARSAYILAN["yavas_gun"]} and d1["yeni"] == {"yavas_gun": 12}
    assert d2["eski"] == {"mukerrer_gun": EKIP.VARSAYILAN["mukerrer_gun"], "yavas_gun": 12}
    assert d2["yeni"] == {"mukerrer_gun": 3, "yavas_gun": 9} and d2["degisen"] == ["mukerrer_gun", "yavas_gun"]
    kr = {k["anahtar"]: k for k in admin_client.get("/api/ayarlar/kurallar").json()["kurallar"]}
    s = kr["yavas_gun"]["son_degisiklik"]
    assert (s["durum"], s["eylem"], s["eski"], s["yeni"]) == ("var", "ekip_ayar", 12, 9)
    m = kr["mukerrer_gun"]["son_degisiklik"]
    assert (m["eski"], m["yeni"]) == (EKIP.VARSAYILAN["mukerrer_gun"], 3)
    assert kr["az_veri_esik"]["son_degisiklik"]["durum"] == "kayit_yok"       # değişmeyen anahtar "değişti" sayılmaz


def test_ekip_ayar_gecersiz_girdi_denetim_eski_yeni_yazmaz(admin_client, db_path):
    """Doğrulamadan geçmeyen girdi 422; yarım eski/yeni kaydı oluşmaz (denetim bloğu hiç açılmaz)."""
    c = _db(db_path)
    once = c.execute("SELECT COUNT(*) FROM audit_log WHERE action='ekip_ayar'").fetchone()[0]
    c.close()
    assert admin_client.post("/api/ekip/ayar", json={"yavas_gun": -1}).status_code == 422
    c = _db(db_path)
    assert c.execute("SELECT COUNT(*) FROM audit_log WHERE action='ekip_ayar'").fetchone()[0] == once
    c.close()


def test_birlesik_seri_onay_aciklamasi_iki_ekrani_soyler(admin_client):
    so = {k["anahtar"]: k for k in admin_client.get("/api/ayarlar/kurallar").json()["kurallar"]}["seri_onay_adet"]
    assert "Ekip" in so["aciklama"] and "Yönetici Göstergeleri" in so["aciklama"]
    assert so["degerler_farkli"] is False and so["deger"] == so["varsayilan"] == 5
