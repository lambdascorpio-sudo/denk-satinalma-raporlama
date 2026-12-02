"""Tur 14D — K1 dosya zekâsı · K3 tür tanıma · K2 profil parmak izi · K8 öğrenilen başlıklar · göç (uydurma veri)."""
import io
import json
import os
import sqlite3

import openpyxl
import pytest

from app.services.importer import suggest_mapping
from app.services.sources import ExcelKaynak
from app.services.tanima import tani, tani_hepsi
from app.services.tanima.dosya import dosya_zekasi, imza, profil_eslestir, tur_oner

BASLIK = ["Firma Kodu", "Sipariş No", "Tedarikçi Adı", "Malzeme Adı", "Miktar", "Birim Fiyat", "Tutar KDV Hariç"]


def _kayitlar(n=25):
    # Sipariş başına TEK tedarikçi (Tur 38: tipsiz dosyada aynı no farklı tedarikçi = çelişki, siparkimlik B6 reddeder)
    out = []
    for i in range(n):
        m, f = (i % 7) + 1, 10.0 + i
        out.append(["Z01", f"S-{1000 + i // 3}", f"Uyd Tedarik {(i // 3) % 4}", f"Uyd Malzeme {i % 9}", m, f, round(m * f, 2)])
    return out


def _rapor(n=25, toplam=None, ara=False):
    """ERP raporu: üstte rapor adı + tarih satırı, boş satır, başlık, kayıtlar, [ara toplam], genel toplam, alt bilgi."""
    kay = _kayitlar(n)
    rows = [["Satınalma Sipariş Raporu"], ["Rapor Tarihi: 01.09.2026", None, "Kullanıcı: uyd"], [], list(BASLIK)]
    for i, r in enumerate(kay):
        rows.append(r)
        if ara and i == n // 2:
            rows.append([None, None, None, "Ara Toplam", None, None, 1.0])
    t = round(sum(r[6] for r in kay), 2) if toplam is None else toplam
    rows += [[None, None, None, "GENEL TOPLAM", None, None, t], [], ["Rapor sonu — sayfa 1/1"]]
    return rows, kay


def _xlsx(tmp_path, sayfalar, ad="rapor.xlsx"):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for sayfa, rows in sayfalar.items():
        ws = wb.create_sheet(sayfa)
        for r in rows:
            ws.append(r)
    yol = tmp_path / ad
    wb.save(yol)
    return yol


# ─── K1 ──────────────────────────────────────────────────────────────────────

def test_k1_rapor_basligi_toplam_ve_alt_bilgi():
    rows, kay = _rapor()
    d = dosya_zekasi(rows)
    assert d["baslik_satiri"] == 3 and d["baslik_satir_sayisi"] == 1
    assert d["basliklar"] == BASLIK
    turler = {a["satir"]: a["tur"] for a in d["ayiklanan"]}
    assert turler[4 + len(kay)] == "toplam" and turler[6 + len(kay)] == "alt_bilgi"
    assert [(k["sutun"], k["deger"]) for k in d["kontrol_toplami"]] == [(6, round(sum(r[6] for r in kay), 2))]
    assert [u["satir"] for u in d["ust_satirlar"]] == [0, 1]


def test_k1_duz_dosya_bugunku_kesimle_ayni():
    d = dosya_zekasi([list(BASLIK)] + _kayitlar())
    assert (d["baslik_satiri"], d["baslik_satir_sayisi"], d["ayiklanan"], d["kontrol_toplami"]) == (0, 1, [], [])


def test_k1_iki_satirli_birlesik_baslik():
    ust = ["Sipariş No", "Tedarikçi Adı", "Tutar", None, "Miktar"]
    alt = [None, None, "KDV Hariç", "KDV Dahil", None]
    veri = [[f"S{i}", f"Uyd {i % 3}", 100.0 + i, 120.0 + i, i + 1] for i in range(15)]
    d = dosya_zekasi([["Rapor"], ust, alt] + veri)
    assert (d["baslik_satiri"], d["baslik_satir_sayisi"]) == (1, 2)
    assert d["basliklar"] == ["Sipariş No", "Tedarikçi Adı", "Tutar KDV Hariç", "Tutar KDV Dahil", "Miktar"]


def test_k1_toplam_kelimeli_urun_adi_kayittir_ara_toplam_kontrol_degildir():
    rows, kay = _rapor(ara=True)
    rows[5][3] = "Toplam Kalite Seti"            # kayıt satırı: ürün adında "Toplam" geçiyor
    d = dosya_zekasi(rows)
    ayik = {a["satir"]: a["tur"] for a in d["ayiklanan"]}
    assert 5 not in ayik
    assert "ara_toplam" in ayik.values()
    assert len(d["kontrol_toplami"]) == 1 and d["kontrol_toplami"][0]["deger"] == round(sum(r[6] for r in kay), 2)


def test_k1_kaynak_okumasi_ayiklar_satir_no_kaymaz_ve_iki_satiri_birlestirir(tmp_path):
    rows, kay = _rapor(ara=True)
    d = dosya_zekasi(rows)
    yol = _xlsx(tmp_path, {"S": rows})
    ok = ExcelKaynak(str(yol)).oku(dict(d["parametreler"]) if "parametreler" in d else
                                   {"baslik_satiri": d["baslik_satiri"],
                                    "ayikla": [a["satir"] for a in d["ayiklanan"] if a["tur"] != "bos"]})
    basliklar, veri = ok
    veri = list(veri)
    assert basliklar == BASLIK and ok.ilk_veri_satiri == 5            # Excel'de 5. satır ilk kayıt
    dolu = [r for r in veri if any(v not in (None, "") for v in r)]
    assert len(dolu) == len(kay)                                     # toplam/ara toplam/alt bilgi tabloya girmez
    assert {i for i, _ in ok.ayiklanan} == {a["satir"] for a in d["ayiklanan"] if a["tur"] != "bos"}
    ust = ["No", "Tutar", None]
    alt = [None, "Hariç", "Dahil"]
    yol2 = _xlsx(tmp_path, {"S": [ust, alt, ["A1", 1, 2]]}, "iki.xlsx")
    b2, v2 = ExcelKaynak(str(yol2)).oku({"baslik_satir_sayisi": 2})
    assert b2 == ["No", "Tutar Hariç", "Tutar Dahil"] and list(v2) == [["A1", 1, 2]]


def test_k1_uc_onizleme_otomatik_baslik_ve_once_dene_kontrol_toplami(admin_client, tmp_path):
    rows, kay = _rapor()
    duz = [list(BASLIK)] + _kayitlar(5)
    yol = _xlsx(tmp_path, {"Rapor": rows, "Duz": duz})
    icerik = yol.read_bytes()
    dosya = {"file": ("rapor.xlsx", icerik)}
    r = admin_client.post("/api/import/preview", files=dosya, data={"sheet": "Rapor"}).json()
    assert r["headers"][0] == "Satınalma Sipariş Raporu"            # bayraksız: bugünkü kesim, öneri yanında
    assert r["dosya"]["uygulandi"] is False and r["dosya"]["baslik_satiri"] == 3
    r = admin_client.post("/api/import/preview", files=dosya,
                          data={"sheet": "Rapor", "otomatik_baslik": "true"}).json()
    assert r["headers"] == BASLIK and r["dosya"]["uygulandi"] is True and r["total_rows"] == len(kay) + 3
    p = r["dosya"]["parametreler"]
    r2 = admin_client.post("/api/import/preview", files=dosya, data={"sheet": "Duz", "otomatik_baslik": "true"}).json()
    assert r2["dosya"]["baslik_satiri"] == 0 and r2["headers"] == BASLIK       # her sayfa ayrı tanınır
    esleme = {"company_code": 0, "order_no": 1, "supplier_name": 2, "product_name": 3, "quantity": 4,
              "unit_price": 5, "amount_excl_tax": 6}
    govde = {"sheet": "Rapor", "data_type": "orders", "mapping_json": json.dumps(esleme), "dry_run": "true",
             "header_row": str(p["baslik_satiri"]), "baslik_satir_sayisi": str(p["baslik_satir_sayisi"]),
             "ayikla_json": json.dumps(p["ayikla"])}
    s = admin_client.post("/api/import/apply", files=dosya, data=govde).json()
    assert s["kontrol_toplami"]["esit"] is True and s["kontrol_toplami"]["uyari"] is None
    assert s["kontrol_toplami"]["sutunlar"][0]["alan"] == "amount_excl_tax"
    assert s["ayiklanan_satir"] == 2 and s["inserted"] == len({r[1] for r in kay}) and not s["errors"]
    # dosyanın toplamı kayıtlarla tutmuyor → uyarı (uygulamayı DURDURMAZ; kapı 14G)
    rows_b, _ = _rapor(toplam=1.0)
    yol_b = _xlsx(tmp_path, {"Rapor": rows_b}, "bozuk.xlsx")
    s = admin_client.post("/api/import/apply", files={"file": ("bozuk.xlsx", yol_b.read_bytes())}, data=govde).json()
    assert s["kontrol_toplami"]["esit"] is False and "tutmuyor" in s["kontrol_toplami"]["uyari"]
    # gerçek uygulama: toplam satırı tabloya girmez
    govde["dry_run"] = "false"
    s = admin_client.post("/api/import/apply", files=dosya, data=govde).json()
    assert s["ok"] and s["kontrol_toplami"]["esit"] is True
    from app.database import get_db
    conn = get_db()
    try:
        n_kalem = conn.execute("SELECT COUNT(*) FROM order_items").fetchone()[0]
        toplam_ad = conn.execute("SELECT COUNT(*) FROM products WHERE name LIKE '%TOPLAM%'").fetchone()[0]
    finally:
        conn.close()
    assert n_kalem == len(kay) and toplam_ad == 0


# ─── K3 ──────────────────────────────────────────────────────────────────────

DERLEM = os.path.join(os.path.dirname(__file__), "fixtures", "erp_dokumleri")
GRUP = {"orders": "orders", "orders_sd": "orders", "requisitions": "requisitions", "quotes": "quotes",
        "ledger": "ledger"}


def _derlem():
    for ad in sorted(os.listdir(DERLEM)):
        if ad.endswith(".altin.json"):
            with open(os.path.join(DERLEM, ad), encoding="utf-8") as f:
                altin = json.load(f)
            yol = os.path.join(DERLEM, altin["dosya"])
            if os.path.exists(yol):
                yield altin, yol


def test_k3_derlemde_tur_onerisi_dogru_ve_uygulanmaz():
    sayi = 0
    for altin, yol in _derlem():
        h, rows = ExcelKaynak(yol).oku({"baslik_yok": True} if altin.get("basliksiz") else None)   # Tur 16D
        t = tur_oner(tani_hepsi(h, list(rows)))
        assert t["tur"] == GRUP[altin["veri_turu"]], (altin["dosya"], t)
        assert altin["veri_turu"] in t["veri_turleri"] and t["kanit"]
        sayi += 1
    assert sayi >= 5


def test_k3_bos_tanima_oneri_yok():
    assert tur_oner(None) is None


# ─── K2 ──────────────────────────────────────────────────────────────────────

def _basliklar(n=35):
    return [f"Uyd Alan {chr(65 + i // 26)}{chr(65 + i % 26)}" for i in range(n)]


def test_k2_imza_sira_ve_anlamsiz_basliktan_bagimsiz():
    assert imza(["B", "a", "Kolon7", "", "Column 3"]) == imza(["A", "b"]) == ["a", "b"]


def test_k2_ortusme_esik_yeni_ve_kaybolan_sutun():
    kayitli = _basliklar()
    sablon = {"id": 7, "name": "Uyd ERP", "data_type": "orders", "imza": json.dumps(imza(kayitli)),
              "mapping": {"order_no": kayitli[0], "supplier_name": kayitli[34]}}
    dosya = list(reversed(kayitli[:34])) + ["Yeni Sütun"]           # sıra değişti, 1 kayboldu, 1 eklendi
    p = profil_eslestir(dosya, [sablon])
    o = p["oneri"]
    assert o is not None and (o["ortak"], o["toplam"]) == (34, 36) and o["oran"] >= 0.9
    assert o["esleme"] == {"order_no": dosya.index(kayitli[0])}
    assert o["kaybolan_alanlar"] == [{"alan": "supplier_name", "baslik": kayitli[34]}]
    assert [y["baslik"] for y in o["yeni_sutunlar"]] == ["Yeni Sütun"]
    az = profil_eslestir(kayitli[:30] + ["x1", "x2", "x3"], [sablon])
    assert az["oneri"] is None and az["adaylar"][0]["oran"] < 0.9
    ikiz = profil_eslestir(kayitli, [sablon, dict(sablon, id=8, name="Uyd ERP 2")])
    assert ikiz["oneri"] is None and len(ikiz["adaylar"]) == 2        # eşit iki profil: öneri yok


def test_k2_eski_profil_esleme_basliklarindan_sayi_eslemeli_aday_olmaz():
    eski = {"id": 1, "name": "Eski", "data_type": "orders", "imza": None,
            "mapping": json.dumps({"order_no": "Sipariş No", "supplier_name": "Tedarikçi Adı"})}
    sayili = {"id": 2, "name": "Sayılı", "data_type": "orders", "imza": None, "mapping": {"order_no": 0}}
    p = profil_eslestir(BASLIK, [eski, sayili])
    assert p["oneri"]["sablon_id"] == 1 and p["oneri"]["kaynak"] == "esleme_basliklari"
    assert [a["sablon_id"] for a in p["adaylar"]] == [1]


def _csv(rows):
    return "\n".join(",".join(str(v) for v in r) for r in rows).encode("utf-8")


def test_k2_uygulama_imzayi_yazar_sonraki_onizleme_profili_onerir(admin_client):
    icerik = _csv([BASLIK] + _kayitlar(6))
    esleme = {"company_code": "Firma Kodu", "order_no": "Sipariş No", "supplier_name": "Tedarikçi Adı",
              "product_name": "Malzeme Adı"}
    assert admin_client.post("/api/settings/templates", json={"name": "Uyd Profil", "data_type": "orders",
                                                              "mapping": esleme}).status_code == 200
    sid = admin_client.get("/api/settings/templates").json()[0]["id"]
    s = admin_client.post("/api/import/apply", files={"file": ("a.csv", icerik)}, data={
        "data_type": "orders", "mapping_json": json.dumps({"company_code": 0, "order_no": 1, "supplier_name": 2,
                                                              "product_name": 3}),
        "sablon_id": str(sid)}).json()
    assert s["profil_imzasi"] == {"sablon_id": sid, "guncellendi": True}
    ters = [list(reversed(r)) for r in [BASLIK] + _kayitlar(3)]         # sütun sırası değişti
    r = admin_client.post("/api/import/preview", files={"file": ("b.csv", _csv(ters))}).json()
    o = r["profil"]["oneri"]
    assert o["sablon_id"] == sid and o["kaynak"] == "imza" and (o["ortak"], o["toplam"]) == (7, 7)
    assert o["esleme"]["order_no"] == len(BASLIK) - 2 and o["yeni_sutunlar"] == []
    ek = [BASLIK + ["Uyd Not"]] + [r + ["n"] for r in _kayitlar(3)]         # 7 başlıkta 1 yeni: 7/8 < %90
    r = admin_client.post("/api/import/preview", files={"file": ("c.csv", _csv(ek))}).json()
    assert r["profil"]["oneri"] is None and r["profil"]["adaylar"][0]["yeni_sutunlar"][0]["baslik"] == "Uyd Not"


# ─── K8 ──────────────────────────────────────────────────────────────────────

K8_BASLIK = ["Firma Kodu", "Belge Seri", "Tedarikçi Adı", "Malzeme Adı", "Kolon9"]


def _k8_rows(n=8):
    return [K8_BASLIK] + [["Z01", f"B-{i}", f"Uyd {i % 2}", f"Uyd Mlz {i}", "x"] for i in range(n)]


def test_k8_onaylanan_ogrenilir_reddedilen_onerilmez_liste_sil(admin_client):
    icerik = _csv(_k8_rows())
    r = admin_client.post("/api/import/preview", files={"file": ("k.csv", icerik)}).json()
    assert r["tanima"]["turler"]["orders"]["order_no"]["sutun"] != 1           # "Belge Seri" bilinmiyor
    govde = {"data_type": "orders", "mapping_json": json.dumps(
        {"company_code": 0, "order_no": 1, "supplier_name": 2, "product_name": 3, "notes": 4}),
        "reddedilen_json": json.dumps({"product_code": 3})}
    kuru = admin_client.post("/api/import/apply", files={"file": ("k.csv", icerik)},
                             data=dict(govde, dry_run="true")).json()
    assert "ogrenilen" not in kuru and admin_client.get("/api/import/ogrenilen").json()["kayitlar"] == []
    s = admin_client.post("/api/import/apply", files={"file": ("k.csv", icerik)}, data=govde).json()
    assert s["ogrenilen"] == {"olumlu": 4, "olumsuz": 1}                            # Kolon9 öğrenilmez
    kay = admin_client.get("/api/import/ogrenilen").json()["kayitlar"]
    assert {(k["baslik"], k["alan"], k["olumlu"], k["kim"]) for k in kay} >= {
        ("Belge Seri", "order_no", 1, "admin"), ("Malzeme Adı", "product_code", 0, "admin")}
    assert all(k["baslik"] != "Kolon9" for k in kay)
    r = admin_client.post("/api/import/preview", files={"file": ("k.csv", icerik)}).json()
    t = r["tanima"]["turler"]["orders"]
    assert t["order_no"]["sutun"] == 1 and "öğrenildi" in t["order_no"]["kanit"]
    assert t["product_code"]["sutun"] != 3
    kid = next(k["id"] for k in kay if k["alan"] == "order_no")
    assert admin_client.delete(f"/api/import/ogrenilen/{kid}").status_code == 200
    assert admin_client.delete(f"/api/import/ogrenilen/{kid}").status_code == 404
    r = admin_client.post("/api/import/preview", files={"file": ("k.csv", icerik)}).json()
    assert "öğrenildi" not in (r["tanima"]["turler"]["orders"]["order_no"]["kanit"] or "")


def test_k8_tanima_olumlu_tam_kanit_olumsuz_engel():
    h = ["Uyd Kolonu", "Tedarikçi Adı"]
    rows = [[f"N{i}", f"Uyd {i}"] for i in range(5)]
    t = tani(h, rows, "orders", ogrenilen={"uyd kolonu": {"order_no": 1}, "tedarikci adi": {"supplier_name": 0}})
    assert t["order_no"]["sutun"] == 0 and t["order_no"]["kanitlar"][0]["guclu"]
    assert t["supplier_name"]["sutun"] != 1


def test_k8_takma_ad_eksikleri_sozlukte():
    beklenen = {"KDV Dahil Tutar": "amount_incl_tax", "Vergi No": "supplier_vkn", "Cari Hesap Ünvanı": "supplier_name",
                "Vendor": "supplier_code", "Vendor Name": "supplier_name", "Material": "product_code",
                "Short Text": "product_name", "Net Price": "unit_price", "Purchasing Doc.": "order_no",
                "STOK ADI": "product_name", "BELGE TARİHİ": "order_date"}   # T24A: belge tarihi = sipariş tarihi
    for baslik, alan in beklenen.items():                      # her başlık tek başına
        assert suggest_mapping(["Uyd Serbest", baslik], "orders")[alan] == 1, (baslik, alan)
    m = suggest_mapping(["Vendor", "Vendor Name", "Material", "Short Text"], "orders")     # SAP komşuları
    assert (m["supplier_code"], m["supplier_name"], m["product_code"], m["product_name"]) == (0, 1, 2, 3)


# ─── Göç ─────────────────────────────────────────────────────────────────────

def test_goc_t14d_idempotent_eski_sablon_korunur(db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE import_templates (id INTEGER PRIMARY KEY, name TEXT NOT NULL, data_type TEXT NOT NULL,"
                 " mapping TEXT NOT NULL, header_row INTEGER DEFAULT 0, skip_rows INTEGER DEFAULT 0,"
                 " created_at TEXT DEFAULT (datetime('now')), UNIQUE(name, data_type))")
    conn.execute("INSERT INTO import_templates(name, data_type, mapping) VALUES('Uyd', 'orders', '{\"order_no\": 0}')")
    conn.commit()
    conn.close()
    from app.database import get_db, goc_t14d, init_db
    init_db()
    init_db()
    conn = get_db()
    try:
        goc_t14d(conn)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(import_templates)")}
        assert "imza" in cols
        assert [tuple(r) for r in conn.execute("SELECT name, mapping, imza FROM import_templates")] == \
            [("Uyd", '{"order_no": 0}', None)]
        tcols = [r[1] for r in conn.execute("PRAGMA table_info(ogrenilen_basliklar)")]
        assert tcols == ["id", "baslik_anahtari", "baslik", "alan", "veri_turu", "olumlu", "kim", "ne_zaman"]
    finally:
        conn.close()
