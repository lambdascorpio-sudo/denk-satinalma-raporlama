"""Tur 77 denetim dönüşü: altı kusurun kapatma kanıtı (docs/tesis/SEMA-YETKI-TASARIMI.md, KAPI kararları). Tüm veri UYDURMA."""
import sqlite3
from pathlib import Path

import pytest

from app.services import importer, tesis as T
from tests.test_tesis_cekirdek import SIPARIS_BASLIK, SIPARIS_ESLEME, TESIS_BASLIK, _s, _sor, _yukle
from tests.test_tesis_duzeltme import _ad_yukle
from tests.test_tesis_suzgec import A, A01, A02, B01, _bd, _seed

BASLIK, ESLEME = SIPARIS_BASLIK + TESIS_BASLIK, dict(SIPARIS_ESLEME, tesis_kodu=8, tesis_aciklamasi=9)
TESIS_AD = "SELECT tesis_kodu, aciklama FROM tesisler ORDER BY tesis_kodu"


def _y(c, satirlar):
    return _yukle(c, satirlar, BASLIK, ESLEME)


@pytest.mark.parametrize("deger", ["-", "0", "123", "N/A", "yok"])
def test_gecersiz_aciklama_dolu_adi_ezmez_celiski_uretmez(admin_client, db_path, deger):
    _y(admin_client, [_s("S-1", "A01", "U1", "01", "Örnek Tesis")])
    j = _y(admin_client, [_s("S-1", "A01", "U1", "01", deger), _s("S-1", "A01", "U2", "01", "Örnek Tesis")])
    assert _sor(db_path, TESIS_AD) == [("01", "Örnek Tesis")]
    assert "aciklama_celiskili" not in j["quality"]
    _ad_yukle(admin_client, "orders", "2", "B01", "Örnek Firma", "Firma Açıklaması")
    _ad_yukle(admin_client, "orders", "2", "B01", deger, "Firma Açıklaması")
    assert _sor(db_path, "SELECT name FROM companies WHERE code='B01'") == [("Örnek Firma",)]
    _ad_yukle(admin_client, "orders", "3", "C01", deger, "Firma Adı")
    assert _sor(db_path, "SELECT name FROM companies WHERE code='C01'") == [("C01",)]


def test_rakamli_gercek_ad_gecerli(admin_client, db_path):
    assert T.gecerli_aciklama("  Fabrika   2 ") == "Fabrika 2"
    _y(admin_client, [_s("S-1", "A01", "U1", "01", "Fabrika 2")])
    assert _sor(db_path, TESIS_AD) == [("01", "Fabrika 2")]


@pytest.mark.parametrize("kod", ["N/A", "n/a", "NA", "yok", "YOK", "null", "None", "nan", "#N/A", "boş", "BOŞ", "bos",
                                 "tanımsız", "tanimsiz", "TANIMSIZ", "TANİMSİZ"])
def test_yer_tutucu_kod_tesis_acmaz_bos_sayilir(admin_client, db_path, kod):
    assert T.gecerli_anahtar(kod) is None
    j = _y(admin_client, [_s("S-1", "A01", "U1", kod, ""), _s("S-1", "A01", "U2", "01", "")])
    assert _sor(db_path, "SELECT tesis_kodu FROM tesisler") == [("01",)]
    assert j["quality"]["tesis_kodu_bos"]["fields"] == {"tesis_kodu": 1}
    assert "tesis_kodu_gecersiz" not in j["quality"]
    assert _sor(db_path, "SELECT COUNT(*) FROM order_items WHERE tesis_id IS NULL") == [(1,)]


def test_firmanin_tum_kodlari_yer_tutucu_ise_mevcut_tesis_korunur(admin_client, db_path):
    _y(admin_client, [_s("S-1", "A01", "U1", "01", ""), _s("S-2", "B01", "U1", "01", "")])
    j = _y(admin_client, [_s("S-1", "A01", "U1", "N/A", ""), _s("S-2", "B01", "U1", "02", "")])
    assert j["quality"]["tesis_firma_bos"]["examples"][0]["value"] == "A01"
    assert _sor(db_path, "SELECT t.tesis_kodu FROM order_items k JOIN purchase_orders b ON b.id = k.order_id "
                         "JOIN tesisler t ON t.id = k.tesis_id WHERE b.order_no = 'S-1'") == [("01",)]


def test_sifir_kod_tesis_acar_firma_ve_satir_sayisiyla_uyarir(admin_client, db_path):
    satirlar = [_s(f"S-{i}", "A01", f"U{i}", "0" * (i % 3 + 1), "") for i in range(6)] + [_s("S-9", "B01", "U9", "000", "")]
    j = _y(admin_client, satirlar)
    assert _sor(db_path, "SELECT COUNT(*) FROM tesisler") == [(2,)]
    q = j["quality"]["tesis_kodu_sifir"]
    assert q["fields"] == {"tesis_kodu": 7}
    assert [e["value"] for e in q["examples"]] == ["A01: 6 satır", "B01: 1 satır"]


def test_sifir_kod_yokken_kategori_gizli_etiket_var(admin_client, db_path):
    assert "tesis_kodu_sifir" in importer._TESIS_KALITE
    assert "tesis_kodu_sifir" not in _y(admin_client, [_s("S-1", "A01", "U1", "01", "")])["quality"]
    assert "tesis_kodu_sifir:" in (Path(__file__).resolve().parents[1] / "web/src/pages/iceriAktar/veri.ts").read_text(encoding="utf-8")


@pytest.mark.parametrize("tur", ["orders", "requisitions", "quotes"])
@pytest.mark.parametrize("baslik", ["Firma Adı", "Şirket Adı", "Company Name"])
def test_firma_adi_basligi_mevcut_adi_ezmez_yeni_firmaya_yazar(admin_client, db_path, tur, baslik):
    _ad_yukle(admin_client, tur, "1", "A01", "Örnek Firma", "Firma Açıklaması")
    j = _ad_yukle(admin_client, tur, "1", "A01", "Uyd Karşı Taraf", baslik)
    assert _sor(db_path, "SELECT name FROM companies WHERE code='A01'") == [("Örnek Firma",)]
    assert "aciklama_degisti" not in j["quality"]
    _ad_yukle(admin_client, tur, "2", "B01", "Uyd Yeni Firma", baslik)
    assert _sor(db_path, "SELECT name FROM companies WHERE code='B01'") == [("Uyd Yeni Firma",)]


@pytest.mark.parametrize("baslik", ["Şube", "Şube Kodu", "Şube Adı", "İşyeri", "İşyeri Kodu", "İşyeri Adı", "Plant"])
def test_sube_isyeri_plant_kendiliginden_eslenmez_elle_eslenir(admin_client, db_path, baslik):
    oneri = importer.suggest_mapping([baslik], "orders")
    assert oneri["tesis_kodu"] is None and oneri["tesis_aciklamasi"] is None
    _yukle(admin_client, [_s("S-1", "A01", "U1", "07")], SIPARIS_BASLIK + [baslik], dict(SIPARIS_ESLEME, tesis_kodu=8))
    assert _sor(db_path, "SELECT tesis_kodu FROM tesisler") == [("07",)]


@pytest.fixture
def api(admin_client, db_path):
    _seed(db_path)
    c = sqlite3.connect(db_path)
    ek = ((1, 70, A01, "iptal", "TRY"), (3, 80, None, "iptal", "TRY"), (6, 90, A02, None, "USD"), (6, 95, None, None, "USD"))
    for sid, tutar, tesis, durum, para in ek:
        c.execute("UPDATE purchase_orders SET currency=?, exchange_rate=? WHERE id=?",
                  (para, 1.0 if para == "TRY" else None, sid))
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
                  "tesis_id, line_status) VALUES(?, 1, 1, 'AD', ?, ?, ?, ?, ?)", (sid, tutar, tutar, tutar, tesis, durum))
    c.execute("INSERT INTO tesisler(id, company_id, tesis_kodu, tesis_anahtari) VALUES(30, ?, '77', '77')", (A,))
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_type, currency, "
              "source) VALUES(7, 'UYD-7', ?, 1, '2025-03-01', 'PO001', 'USD', 'SA')", (A,))
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
              "tesis_id) VALUES(7, 1, 1, 'AD', 5, 5, 5, 30)")
    c.commit()
    c.close()
    return admin_client


def _liste(c, **q):
    r = c.get("/api/analytics/tesisler", params=q)
    assert r.status_code == 200, r.text
    return r.json()


def test_liste_satirlari_ve_kapsama_iptal_disi_ayni_toplam(api, db_path):
    j = _liste(api)
    k = j["basis"]["tesis_kapsama"]
    tum = _sor(db_path, "SELECT COUNT(*) FROM order_items WHERE line_status IS NULL OR line_status != 'iptal'")[0][0]
    assert sum(r["item_count"] for r in j["tesisler"]) == k["kalem_atanmis"]
    assert k["kalem_atanmis"] + k["kalem_atanmamis"] == tum == 11
    assert k["tum_veri"]["kalem_atanmis"] + k["tum_veri"]["kalem_atanmamis"] == 13   # ham sayım iptal dahil
    assert "tum_veri ham sayim" in j["basis"]["rule"]


def test_liste_kur_yok_gorunur_hesaplanamayan_none_kalir(api):
    j = _liste(api)
    s = {r["tesis_id"]: r for r in j["tesisler"]}
    assert (s[A02]["kur_yok"], s[A02]["total_spend"]) == (1, 700)
    assert (s[30]["kur_yok"], s[30]["item_count"], s[30]["total_spend"]) == (1, 1, None)
    assert s[B01]["kur_yok"] == 0
    assert j["basis"]["kur_yok"] == 2 and j["basis"]["missing_rate"] == 2


def test_dim_tesis_kirilimi_satir_toplami_genel_toplam(api):
    b = _bd(api)
    assert any(x["kind"] == "bos" for x in b["rows"])
    toplam = b.get("total", b["basis"].get("total"))
    assert sum(x["value"] or 0 for x in b["rows"]) == toplam
    assert sum(x["kur_yok"] for x in b["rows"]) == b["basis"]["kur_yok"]
    assert sum(x["item_count"] for x in b["rows"]) == b["basis"]["tesis_kapsama"]["kalem_atanmis"] + \
        b["basis"]["tesis_kapsama"]["kalem_atanmamis"]
