"""Tur 41 P — Dönem satınalma özeti parametreleri: yanıtta `parametreler` (dönem, evrak tipi, ilk N, hizmet grupları),
Excel Dayanak sayfasında aynı satırlar, zamanlama kapsamında aralık + n + hizmet saklanır ve koşuda uygulanır.
Veriler uydurma (t41a tohumu)."""
import io
import sqlite3
from datetime import datetime, timedelta

from openpyxl import load_workbook

from app.services import rapor_paylasim as P
from tests.test_t41a_donem_ozeti import Q3, c  # noqa: F401  (fikstür)


def _par(out):
    return {p["ad"]: p["deger"] for p in out["parametreler"]}


def test_hazir_yanitinda_parametreler(c):  # noqa: F811
    out = c.get("/api/raporlar/hazir/donem-ozeti", params={**Q3, "n": 3, "hizmet": [2]}).json()
    p = _par(out)
    assert p["Dönem"] == "01.07.2025–30.09.2025"
    assert p["Evrak tipi"] == "PO001"
    assert p["İlk N ürün"] == "3"
    assert p["Hizmet sayılacak ürün grupları"] == "Hizmetler (alt grupları dahil)"
    v = _par(c.get("/api/raporlar/hazir/donem-ozeti", params={"year": 2025}).json())
    assert v["Dönem"] == "Yıl 2025" and v["Evrak tipi"] == "tümü" and v["İlk N ürün"] == "8"
    assert v["Hizmet sayılacak ürün grupları"] == "seçilmedi"
    k = _par(c.get("/api/raporlar/hazir/donem-ozeti-kisi", params={**Q3, "n": 3}).json())
    assert k["Dönem"] == "01.07.2025–30.09.2025" and k["Evrak tipi"] == "PO001" and "İlk N ürün" not in k
    # parametresiz rapor alanı boş liste taşır
    assert c.get("/api/raporlar/hazir/tedarikci-harcama", params={"year": 2025}).json()["parametreler"] == []


def test_excel_dayanakta_parametreler(c):  # noqa: F811
    x = c.get("/api/raporlar/hazir/donem-ozeti.xlsx", params={**Q3, "n": 2, "hizmet": [2, 1]})
    assert x.status_code == 200, x.text
    wb = load_workbook(io.BytesIO(x.content))
    kv = {r[0]: r[1] for r in wb["Dayanak"].iter_rows(values_only=True) if r and r[0]}
    assert kv["Parametre · Dönem"] == "01.07.2025–30.09.2025"
    assert kv["Parametre · Evrak tipi"] == "PO001"
    assert kv["Parametre · İlk N ürün"] == "2"
    assert kv["Parametre · Hizmet sayılacak ürün grupları"] == "Hammadde, Hizmetler (alt grupları dahil)"


def _admin_id(c):  # noqa: F811
    return c.get("/api/auth/me").json()["id"]


def _zamanla(c, kapsam, kayan="sabit"):  # noqa: F811
    return c.post("/api/raporlar/zamanlamalar", json={
        "hazir_id": "donem-ozeti", "siklik": "gunluk", "saat": "08:00", "kayan_donem": kayan, "bicim": "xlsx",
        "alicilar": [{"tur": "kullanici", "id": _admin_id(c)}], "kapsam": kapsam})


def test_zamanlama_aralik_n_hizmet_saklanir_ve_kosuda_uygulanir(c, db_path):  # noqa: F811
    kapsam = {"firma": None, "yil": None, "f": ["evrak_tipi:PO001"], "bas": "2025-07-01", "bit": "2025-09-30",
              "n": 2, "hizmet": [2]}
    r = _zamanla(c, kapsam)
    assert r.status_code == 200, r.text
    z = r.json()
    assert z["kapsam"]["bas"] == "2025-07-01" and z["kapsam"]["bit"] == "2025-09-30"
    assert z["kapsam"]["n"] == 2 and z["kapsam"]["hizmet"] == [2]
    k = sqlite3.connect(db_path)
    # Q3 dışında (nisan) büyük bir PO001 alımı: aralık koşuda uygulanmazsa ilk 2 ürün değişir
    k.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, "
              "currency, exchange_rate, source, buyer) VALUES (9, 'S-9', 1, 2, '2025-04-10', '2025-04-10', 'PO001', "
              "'TRY', 1.0, 'SA', 'Alici Bir')")
    k.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax) "
              "VALUES (9, 2, 1000, 'AD', 50.0, 50000.0)")
    k.execute("UPDATE rapor_zamanlama SET olusma = ? WHERE id = ?",
              ((datetime.now() - timedelta(days=3)).strftime(P.ZAMAN_BICIMI), z["id"]))
    k.commit()
    k.close()
    s = P.vadesi_gelenler(datetime.now() + timedelta(days=1))
    assert s and s[0]["gonderilen"] == 1, s
    g = c.get("/api/raporlar/gelen").json()["kayitlar"][0]
    d = c.get(f"/api/raporlar/gelen/{g['id']}").json()
    ekran = c.get("/api/raporlar/hazir/donem-ozeti", params={**Q3, "n": 2, "hizmet": [2]}).json()
    assert [x["deger"] for x in d["ozet"]["sayilar"]] == [x["deger"] for x in ekran["sayilar"][:len(d["ozet"]["sayilar"])]]
    assert len(d["ozet"]["satirlar"]) == 2                         # ilk N = 2 koşuda uygulandı
    assert [x["kod"] for x in d["ozet"]["satirlar"]] == [x["kod"] for x in ekran["tablo"]["satirlar"][:2]]
    assert "Y-1" not in [x["kod"] for x in d["ozet"]["satirlar"]]   # nisan alımı (aralık dışı) girmedi
    assert "01.07.2025–30.09.2025" in (d.get("kapsam") or {}).get("donem", "")
    # aralıksız (yıl) koşunun sayıları farklı — aralık gerçekten taşındı
    yil = c.get("/api/raporlar/hazir/donem-ozeti", params={"f": "evrak_tipi:PO001", "n": 2, "hizmet": [2]}).json()
    assert [x["deger"] for x in yil["sayilar"]] != [x["deger"] for x in ekran["sayilar"]]


def test_zamanlama_parametre_dogrulama(c):  # noqa: F811
    taban = {"firma": None, "yil": None, "f": []}
    assert _zamanla(c, {**taban, "bas": "2025-07-01", "bit": "2025-09-30"}, kayan="bu_yil").status_code == 400
    assert _zamanla(c, {**taban, "bas": "2025-07-01"}).status_code == 400
    assert _zamanla(c, {**taban, "bas": "2025-09-30", "bit": "2025-07-01"}).status_code == 400
    assert _zamanla(c, {**taban, "n": 0}).status_code == 400
    assert _zamanla(c, {**taban, "n": "8"}).status_code == 400
    assert _zamanla(c, {**taban, "hizmet": ["x"]}).status_code == 400
    assert _zamanla(c, {**taban, "hizmet": [999]}).status_code == 400
    ok = _zamanla(c, taban)
    assert ok.status_code == 200 and "bas" not in ok.json()["kapsam"] and "n" not in ok.json()["kapsam"]
