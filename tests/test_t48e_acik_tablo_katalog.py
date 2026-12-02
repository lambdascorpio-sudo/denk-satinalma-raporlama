"""Tur 48-E (YETKİ YÜZEYİ) — Açık siparişler sayfasının KENDİ kalem kataloğu / değer listesi.

Sorun (48-D kapsam dışı notu): sayfa kalem kataloğunu /api/tablolar/kalemler/* uçlarından alıyordu; o uçlar Siparişler
ekranına bağlı → yalnız `acik_siparisler` açık profilde filtre katmanı hiç çizilmiyordu. Çözüm: Açık siparişler
router'ında GET /tablo/sutunlar + /tablo/degerler — aynı ortak katalog, satır kümesi YALNIZ kuyruğun kalemleri.
/api/tablolar/kalemler/* yetkisi DEĞİŞMEDİ. Fikstür t47f (UYDURMA; elle):
  gecikmiş  104 S-1 EKAYA (firma 1) · 105 S-3 EKAYA (firma 2) · 106 S-4 MDEMIR (firma 2) — hiçbirinin fatura no'su yok
  gelecek   101 S-1 EKAYA · 102 S-2 HCAKIR
  kapalı (teslim tamam, faturalı) 201 F-1 · 202 F-2 … → gecikmiş/gelecek değer listesine GELMEZ
"""
import pytest

from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil
from tests.test_t46a_benim import _adlari_yaz, ortam  # noqa: F401  (pytest fixture)
from tests.test_t47f_acik_siparis import TOHUM, _x

KAT = "/api/acik-siparisler/tablo/sutunlar"
DEG = "/api/acik-siparisler/tablo/degerler"


@pytest.fixture
def tohum(db_path, admin_client):
    _x(db_path, TOHUM)
    return db_path


def _oturum(admin, ad, firmalar=None, ekranlar=("acik_siparisler", "kisi.satinalmaci_adi")):   # 53-P5: ad açık
    pid = _profil(admin, f"P48E {ad}", firmalar, ekranlar=list(ekranlar))
    _kullanici(admin, ad, pid)
    return _istemci(ad)


def _ekran_kapali(r):
    return r.status_code == 403 and r.json().get("ekran_kapali") is True


def _degerler(c, sutun, **q):
    r = c.get(DEG, params={"sutun": sutun, **q})
    assert r.status_code == 200, r.text
    d = r.json()
    return {x["deger"] for x in d["degerler"]}, d


def test_yalniz_acik_profilde_katalog_ve_deger_200_siparis_uclari_kapali(tohum, admin_client):
    c = _oturum(admin_client, "e48yalniz")
    r = c.get(KAT, params={"kuyruk": "gecikmis"})
    assert r.status_code == 200, r.text
    anahtarlar = {s["anahtar"] for s in r.json()["sutunlar"]}
    assert {"order_no", "supplier_name", "buyer", "invoice_no"} <= anahtarlar
    assert _degerler(c, "buyer", kuyruk="gecikmis")[0] == {"EKAYA", "MDEMIR"}
    # Siparişler'e bağlı ortak uçlar bu profilde HÂLÂ kapalı (eşleme değişmedi)
    for yol, q in (("/api/tablolar/kalemler/sutunlar", {}), ("/api/tablolar/kalemler/degerler", {"sutun": "buyer"}),
                   ("/api/orders/items", {})):
        assert _ekran_kapali(c.get(yol, params=q)), yol


def test_acik_ekrani_kapali_profilde_yeni_uclar_403(tohum, admin_client):
    c = _oturum(admin_client, "e48sip", ekranlar=("siparisler",))
    assert _ekran_kapali(c.get(KAT))
    assert _ekran_kapali(c.get(DEG, params={"sutun": "buyer"}))


def test_degerler_yalniz_kuyrugun_kalemlerinden_kapali_kalem_gelmez(tohum, admin_client):
    c = admin_client
    # kalem kataloğunun TAMAMI (Siparişler) kapalı kalemlerin fatura no'larını görür …
    tum = {x["deger"] for x in c.get("/api/tablolar/kalemler/degerler", params={"sutun": "invoice_no"}).json()["degerler"]}
    assert {"F-1", "F-2"} <= tum
    # … Açık siparişler gecikmiş kuyruğu GÖRMEZ: 104/105/106'nın fatura no'su yok → yalnız (boş)
    v, d = _degerler(c, "invoice_no", kuyruk="gecikmis")
    assert v == set() and d["bos"] == 3
    assert _degerler(c, "order_no", kuyruk="gecikmis")[0] == {"S-1", "S-3", "S-4"}       # S-2 (yalnız 102/202/209) yok
    assert _degerler(c, "buyer", kuyruk="gelecek")[0] == {"EKAYA", "HCAKIR"}
    assert _degerler(c, "order_no", kuyruk="gelecek")[0] == {"S-1", "S-2"}
    # fatura kuyruğu ekranda kapalı kalemleri gösterir (fiyat farkı 201 S-1 · 202 S-2) → değerleri de oradan
    assert {"F-1", "F-2"} <= _degerler(c, "invoice_no", kuyruk="fatura", alt="fiyat")[0]


def test_katalog_veri_yok_kuyruk_kumesinden(tohum, admin_client):
    vy = {s["anahtar"] for s in admin_client.get(KAT, params={"kuyruk": "gecikmis"}).json()["sutunlar"] if s["veri_yok"]}
    assert "invoice_no" in vy and "buyer" not in vy
    tum = {s["anahtar"] for s in admin_client.get("/api/tablolar/kalemler/sutunlar").json()["sutunlar"] if s["veri_yok"]}
    assert "invoice_no" not in tum


def test_diger_tfler_uygulanir_kendi_sutunu_haric(tohum, admin_client):
    c = admin_client
    assert _degerler(c, "buyer", kuyruk="gecikmis", tf=["kuyruk_gecikme:esit:10"])[0] == {"EKAYA"}      # yalnız 104
    assert _degerler(c, "buyer", kuyruk="gecikmis", tf=["order_no:in:S-4"])[0] == {"MDEMIR"}           # kalem tf
    assert _degerler(c, "buyer", kuyruk="gecikmis", tf=["buyer:in:EKAYA"])[0] == {"EKAYA", "MDEMIR"}   # kendi hariç
    assert c.get(DEG, params={"sutun": "kuyruk_kalan", "kuyruk": "gecikmis"}).status_code == 400
    assert c.get(DEG, params={"sutun": "buyer", "kuyruk": "gecikmis", "tf": "kuyruk_kural:in:a"}).status_code == 400
    assert c.get(DEG, params={"sutun": "buyer", "kuyruk": "x"}).status_code == 400
    assert c.get(KAT, params={"kuyruk": "x"}).status_code == 400


def test_firma_yetkisi_kapsami(tohum, admin_client):
    c = _oturum(admin_client, "e48firma", firmalar=[1])
    assert _degerler(c, "order_no", kuyruk="gecikmis")[0] == {"S-1"}          # 105/106 firma 2 → görünmez
    assert c.get(DEG, params={"sutun": "buyer", "kuyruk": "gecikmis", "company_id": 2}).status_code == 403
    assert c.get(KAT, params={"kuyruk": "gecikmis", "company_id": 2}).status_code == 403


def test_benim_verilerim_suzgeci(tohum, admin_client):
    assert _degerler(admin_client, "order_no", kuyruk="gecikmis", f="satinalmaci:EKAYA")[0] == {"S-1", "S-3"}


def test_kisi_izni_baska_ad_403(ortam):  # noqa: F811
    ad, uid, o = ortam
    _adlari_yaz(ad, uid["seda"], ["Ali"])
    assert o["seda"].get(DEG, params={"sutun": "buyer", "f": "satinalmaci:Veli"}).status_code == 403
    assert o["seda"].get(KAT, params={"f": "satinalmaci:Veli"}).status_code == 403
    assert o["seda"].get(DEG, params={"sutun": "buyer", "f": "satinalmaci:Ali"}).status_code == 200   # kendi adı
