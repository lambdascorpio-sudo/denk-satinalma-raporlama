"""Tesis çekmecesinin dayandığı sözleşme: `?f=tesis:` tutarı kalem düzeyinde süzer (karışık siparişin öbür tesis kalemi girmez),
yetkisiz tesis 403, kapı kapalıyken satır yok, hazır rapor satırı tesis kaydı taşır."""
import sqlite3

import pytest

from tests.test_firma_yetki_detektor import A, ortam  # noqa: F401 (ortam: fixture)
from tests.test_tesis_cekirdek_detektor import _tesis_ekle
from tests.test_tesis_listeler import _kapat, _karisik
from tests.test_tesis_yetki_cekirdek import A1, A2, _kisitli, api  # noqa: F401 (api: fixture)


def _satir(istemci, tid):
    return next((r for r in istemci.get("/api/analytics/tesisler").json()["tesisler"] if r["tesis_id"] == tid), None)


def _tl_karisik(db_path):
    """Karışık sipariş TL'ye sabitlenir: tesis 100'de 1000, tesis 101'de 7. Dönen: sipariş, tedarikçi, ürün kimliği."""
    oid = _karisik(db_path)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET currency = 'TRY', exchange_rate = 1 WHERE id = ?", (oid,))
    c.execute("UPDATE order_items SET amount_excl_tax = 1000 WHERE order_id = ? AND tesis_id = 100", (oid,))
    sid = c.execute("SELECT supplier_id FROM purchase_orders WHERE id = ?", (oid,)).fetchone()[0]
    pid = c.execute("SELECT product_id FROM order_items WHERE order_id = ? AND tesis_id = 101", (oid,)).fetchone()[0]
    c.commit()
    c.close()
    return oid, sid, pid


def test_tedarikci_ve_urun_tutari_kalem_duzeyinde(ortam, db_path):  # noqa: F811
    admin, _ = ortam
    _tesis_ekle(db_path)
    _, sid, pid = _tl_karisik(db_path)
    s101 = admin.get("/api/suppliers/", params={"f": "tesis:101", "page_size": 200}).json()["data"]
    p101 = admin.get("/api/products/", params={"f": "tesis:101", "page_size": 200}).json()["data"]
    assert [(r["id"], r["total_spend"]) for r in s101] == [(sid, 7)]        # siparişin 1000'i bu tesise yazılmaz
    assert [(r["product_id"], r["total_spend"]) for r in p101] == [(pid, 7)]
    assert _satir(admin, 101)["total_spend"] == 7 and _satir(admin, 101)["karisik_order_count"] == 1


def test_toplamlar_tesis_satiriyla_ayni(ortam, db_path):  # noqa: F811
    admin, _ = ortam
    _tesis_ekle(db_path)
    _tl_karisik(db_path)
    for tid in (100, 101):
        satir = _satir(admin, tid)
        f = {"f": f"tesis:{tid}", "page_size": 500}
        ted = sum(r["total_spend"] or 0 for r in admin.get("/api/suppliers/", params=f).json()["data"])
        urun = sum(r["total_spend"] or 0 for r in admin.get("/api/products/", params=f).json()["data"])
        assert ted == pytest.approx(satir["total_spend"]) and urun == pytest.approx(satir["total_spend"])
    # süzgeçsiz tedarikçi toplamı iki tesisin toplamıdır: kalem iki kez sayılmaz, biri atlanmaz
    tum = sum(r["total_spend"] or 0 for r in admin.get("/api/suppliers/", params={"company_id": A, "page_size": 500}).json()["data"])
    assert tum == pytest.approx(_satir(admin, 100)["total_spend"] + _satir(admin, 101)["total_spend"])


def test_yetkisiz_tesis_403_yetkili_acik(api):  # noqa: F811
    iz = _kisitli(api, "izle_cek", [A], tesisler=[A1], tesis_firmalari=[])[0]
    assert [r["tesis_id"] for r in iz.get("/api/analytics/tesisler").json()["tesisler"]] == [A1]
    for yol in ("/api/suppliers/", "/api/products/", "/api/orders/", "/api/analytics/kpis"):
        assert iz.get(yol, params={"f": f"tesis:{A2}"}).status_code == 403, yol
        assert iz.get(yol, params={"f": f"tesis:{A1}"}).status_code == 200, yol
    assert iz.get("/api/analiz/gecikmis-kalem", params={"tesis_id": A2}).status_code == 403   # görünmeyen tesis `?f=tesis:` gibi kapıda durur
    assert iz.get("/api/analiz/gecikmis-kalem", params={"tesis_id": A1}).status_code == 200


def test_kapi_kapaliyken_satir_yok(ortam, db_path):  # noqa: F811
    admin, _ = ortam
    _tesis_ekle(db_path)
    _kapat(db_path)
    j = admin.get("/api/analytics/tesisler").json()
    assert j["tesisler"] == [] and j["basis"]["boyut_acik"] is False


def test_hazir_rapor_satiri_tesis_kaydi(ortam, db_path):  # noqa: F811
    admin, _ = ortam
    _tesis_ekle(db_path)
    t = admin.get("/api/raporlar/hazir/tesis-harcama").json()["tablo"]
    kayitlar = [s["kayit"] for s in t["satirlar"] if s.get("kayit")]
    assert kayitlar and {k["tur"] for k in kayitlar} == {"tesis"} and all(isinstance(k["id"], int) for k in kayitlar)
