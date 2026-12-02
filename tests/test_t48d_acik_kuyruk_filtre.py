"""Tur 48-D — Açık siparişler: kuyruğa özel hesap sütunlarının tablo filtresi (karar 2026-10-12 "sütun başlıkları
filtrelenemiyor"). Kalan · Kalan/Fark TL · Termine/Gecikme · Kural · Kanıt — `kuyruk_` önekli anahtarlar, whitelist
(acik_siparis.kuyruk_sutunlari), değer SQL'e parametre. Fikstür t47f'ninki (UYDURMA) + bir kalem: 109 tutarı yok.
Beklenenler fikstürden ELLE (veri tarihi 2026-06-30):
  gecikmiş  104 kalan 10 · 1000 TL · 10 gün | 105 kalan 3 · 300 TL · 30 gün | 106 kalan 2 · 600 TL (20 USD × 30) · 20 gün
            109 kalan 4 · tutar YOK (birim fiyat boş) · 15 gün
  gelecek   101 termine 5 gün · kalan 10 | 102 termine 0 gün (termin = veri tarihi) · kalan 3
  fatura/fiyat  201 fark +100 TL | 202 fark −50 TL (212 'supheli' → girmez)
"""
import io
import os
import re

import pytest
from openpyxl import load_workbook

from tests.test_t47f_acik_siparis import TOHUM, _get, _liste, _x

EK = """INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status,
  invoice_status, received_qty, stock_entry_date, promised_date, line_status, unit)
  VALUES (109, 1, 1, 5, NULL, NULL, 'Kısmen', NULL, 1, '2026-06-10', '2026-06-15', NULL, 'AD');"""


@pytest.fixture
def tohum(db_path, admin_client):
    _x(db_path, TOHUM)
    _x(db_path, EK)
    return db_path


def _ids(c, kuyruk, *tf, **q):
    d = _liste(c, kuyruk, tf=list(tf), limit=500, **q)
    return {r["item_id"] for r in d["satirlar"]}, d


def _kod(c, kuyruk, *tf, **q):
    return c.get("/api/acik-siparisler/liste", params={"kuyruk": kuyruk, "tf": list(tf), **q}).status_code


def test_gecikmis_kalan_tutar_gecikme_dogru_satirlar(tohum, admin_client):
    c = admin_client
    assert _ids(c, "gecikmis")[0] == {104, 105, 106, 109}
    assert _ids(c, "gecikmis", "kuyruk_kalan:gt:2")[0] == {104, 105, 109}
    assert _ids(c, "gecikmis", "kuyruk_gecikme:ge:20")[0] == {105, 106}
    assert _ids(c, "gecikmis", "kuyruk_tutar:lt:700")[0] == {105, 106}          # tutarı olmayan 109 0 sayılmaz
    assert _ids(c, "gecikmis", "kuyruk_tutar:bos:")[0] == {109}                  # "veri yok" ayrı seçenek
    assert _ids(c, "gecikmis", "kuyruk_kalan:gt:2", "kuyruk_gecikme:ge:20")[0] == {105}          # farklı sütun VE
    assert _ids(c, "gecikmis", "kuyruk_gecikme:esit:10", "kuyruk_gecikme:esit:30")[0] == {104, 105}  # aynı sütun VEYA
    assert _ids(c, "gecikmis", "kuyruk_kalan:gt:2", "buyer:in:EKAYA")[0] == {104, 105, 109}       # kalem tf ile VE


def test_toplamlar_gruplar_ozet_filtreli_tum_kumeden(tohum, admin_client):
    ids, d = _ids(admin_client, "gecikmis", "kuyruk_gecikme:ge:20", grupla=True)
    assert d["toplam"] == 2 and d["tutar_try"] == 900                  # 300 + 600
    assert d["tablo_ozet"]["satir"] == 2 and d["tablo_ozet"]["toplam_satir"] == 4
    assert sum(g["kalem"] for g in d["gruplar"]) == 2
    sayfa = _liste(admin_client, "gecikmis", tf=["kuyruk_gecikme:ge:20"], limit=1)
    assert sayfa["toplam"] == 2 and len(sayfa["satirlar"]) == 1
    # kuyruk sayacı tablo filtresini almaz (Süzgeç kapsamı) — 47-M ile aynı kural
    assert _get(admin_client, "/api/acik-siparisler/", tf="kuyruk_gecikme:ge:20")["kuyruklar"]["gecikmis"]["sayi"] == 4


def test_gelecek_termine_ve_fatura_fark(tohum, admin_client):
    c = admin_client
    assert _ids(c, "gelecek")[0] == {101, 102}
    assert _ids(c, "gelecek", "kuyruk_termine:gt:0")[0] == {101}
    assert _ids(c, "gelecek", "kuyruk_termine:esit:0")[0] == {102}
    assert _ids(c, "gelecek", "kuyruk_kalan:lt:5")[0] == {102}
    tum = _ids(c, "fatura", alt="fiyat")[0]
    assert {201, 202} <= tum
    assert _ids(c, "fatura", "kuyruk_tutar:gt:0", alt="fiyat")[0] == tum - {202}
    assert _ids(c, "fatura", "kuyruk_tutar:lt:0", alt="fiyat")[0] == {202}


def test_baglanti_kural_kanit_tutar(tohum, admin_client):
    c = admin_client
    tum = _liste(c, "baglanti", limit=500)["satirlar"]
    a = [r for r in tum if r["kural"] == "a"]
    assert a and len(a) < len(tum)
    d = _liste(c, "baglanti", tf=["kuyruk_kural:in:a"], limit=500)
    assert d["toplam"] == len(a) and {r["kural"] for r in d["satirlar"]} == {"a"}
    k = _liste(c, "baglanti", tf=["kuyruk_kanit:icerir:F-11"], limit=500)["satirlar"]
    assert [r["item_id"] for r in k] == [211]                   # kural e: F-11 yalnız 211'in kanıtında
    y = _liste(c, "baglanti", tf=["kuyruk_kanit:icerir:yapısal"], limit=500)["satirlar"]
    assert y and all(r.get("yapisal") or "yapısal" in (r.get("neden") or "") for r in y)
    # değer SQL/koşul metnine girmez: tırnak ve SQL parçası düz metin olarak aranır → eşleşme yok, hata yok
    assert _liste(c, "baglanti", tf=["kuyruk_kanit:icerir:' OR 1=1 --"])["toplam"] == 0


def test_bilinmeyen_ve_baska_kuyrugun_alani_reddedilir(tohum, admin_client):
    c = admin_client
    assert _kod(c, "gecikmis", "kuyruk_yok:in:x") == 400
    assert _kod(c, "fatura", "kuyruk_kalan:gt:1") == 400                 # fatura kuyruğunda Kalan yok
    assert _kod(c, "gecikmis", "kuyruk_termine:gt:1") == 400             # termine yalnız gelecek kuyruğunda
    assert _kod(c, "gelecek", "kuyruk_kural:in:a") == 400
    assert _kod(c, "gecikmis", 'kuyruk_kalan":in:1') == 400              # sütun adı regex dışı
    assert _kod(c, "gecikmis", "kuyruk_kalan:gt:1) OR (1=1") == 400      # sayı sütununa sayı olmayan değer
    assert _kod(c, "gecikmis", "kuyruk_kalan:icerir:1") == 400           # tür dışı koşul
    r = c.get("/api/acik-siparisler/excel", params={"kuyruk": "gecikmis", "tf": "kuyruk_yok:in:x"})
    assert r.status_code == 400
    assert c.get("/api/acik-siparisler/liste", params={"kuyruk": "gecikmis", "deger_sutun": "kuyruk_kural"}).status_code == 400


def test_deger_listesi_ayni_ifadeden_bos_ayri(tohum, admin_client):
    c = admin_client
    dv = _get(c, "/api/acik-siparisler/liste", kuyruk="gecikmis", deger_sutun="kuyruk_tutar")["degerler"]
    assert dv["bos"] == 1                                       # 109: veri yok — 0 kovasına düşmez
    assert {x["deger"] for x in dv["degerler"]} == {"1000", "300", "600"}
    g = _get(c, "/api/acik-siparisler/liste", kuyruk="gecikmis", deger_sutun="kuyruk_gecikme",
             tf=["kuyruk_gecikme:esit:10"])["degerler"]          # kendi sütununun filtresi değer listesini daraltmaz
    assert {x["deger"] for x in g["degerler"]} == {"10", "15", "20", "30"}
    e = _get(c, "/api/acik-siparisler/liste", kuyruk="gecikmis", deger_sutun="kuyruk_gecikme",
             tf=["buyer:in:EKAYA"])["degerler"]                  # diğer filtreler daraltır
    assert {x["deger"] for x in e["degerler"]} == {"10", "15", "30"}
    # listeden seçilen değer süzmede aynı satırı bulur (liste = süzgeç sonucu)
    for x in dv["degerler"]:
        assert _liste(c, "gecikmis", tf=[f"kuyruk_tutar:in:{x['deger']}"])["toplam"] == x["sayi"]
    kr = _get(c, "/api/acik-siparisler/liste", kuyruk="baglanti", deger_sutun="kuyruk_kural")["degerler"]
    assert all(re.fullmatch(r"[a-f]", x["deger"]) and x["ad"].startswith(x["deger"] + " · ") for x in kr["degerler"])


def test_excel_ayni_filtreyle(tohum, admin_client):
    r = admin_client.get("/api/acik-siparisler/excel", params={"kuyruk": "gecikmis", "tf": ["kuyruk_gecikme:ge:20"]})
    assert r.status_code == 200 and r.content[:2] == b"PK"
    wb = load_workbook(io.BytesIO(r.content))
    satirlar = list(wb["Gecikmiş açık"].iter_rows(values_only=True))[1:]
    assert sorted(x[0] for x in satirlar) == ["S-3", "S-4"]      # 105 (S-3) + 106 (S-4); S-1 kalemleri (104, 109) süzüldü
    dayanak = [str(v) for row in wb["Dayanak"].iter_rows(values_only=True) for v in row if v]
    assert any("Tablo filtresi: Gecikme (gün)" in v for v in dayanak)


def test_istemci_kuyruk_katalogu_sunucu_whitelistiyle_ayni():
    """web/src/pages/acik/sutunlar.tsx ACIK_KUYRUK_TF (istemci başlık eşlemesi + tür) = sunucu whitelist'i (sapma detektörü)."""
    from app.services.analytics import acik_siparis as A
    yol = os.path.join(os.path.dirname(__file__), "..", "web", "src", "pages", "acik", "sutunlar.tsx")
    metin = open(yol, encoding="utf-8").read()
    blok = re.search(r"export const ACIK_KUYRUK_TF[^=]*= \{(.*?)\n\}", metin, re.S)
    assert blok, "ACIK_KUYRUK_TF bulunamadı"
    istemci = {kuyruk: dict(re.findall(r"\w+: \['(kuyruk_\w+)', '(\w+)'\]", govde))
               for kuyruk, govde in re.findall(r"^\s*(\w+): \{(.*?)\},?$", blok.group(1), re.M)}
    assert set(istemci) == set(A.KUYRUKLAR)
    for kuyruk in A.KUYRUKLAR:
        sunucu = {a: v[0].tur for alt in A.FATURA_ALT for a, v in A.kuyruk_sutunlari(kuyruk, alt).items()}
        assert istemci.get(kuyruk) == sunucu, kuyruk
