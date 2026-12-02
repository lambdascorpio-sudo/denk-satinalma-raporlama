"""Tur 16D — başlıksız dosya (ERP dökümü 1. satırdan veriyle başlar). UYDURMA veri.

Sessiz veri kaybı kapısı: 1. satır başlık sanılırsa İLK KAYIT atlanır. Kanıt: K1 `baslik_tespiti` (başlık mı veri mi,
emin değilse None → arayüz sorar) · `baslik_yok` okuması hiçbir satırı atlamaz · tanıma başlık puanı almaz ·
K2 profil konumlu imzayla · K8 öğrenme düzen + konum anahtarıyla."""
import json
import sqlite3

from app.services.sources import ExcelKaynak
from app.services.tanima.dosya import baslik_tespiti, basliksiz_imza, dosya_zekasi

SATIRLAR = [
    ["Z01", "S-100", "15.03.2025", "Uyd Tedarik A.Ş.", "Uyd Malzeme 1", "5", "12,50", "TRY", "62,50"],
    ["Z01", "S-101", "16.03.2025", "Uyd Yapı Ltd. Şti.", "Uyd Malzeme 2", "3", "10,00", "TRY", "30,00"],
    ["Z01", "S-102", "17.03.2025", "Uyd Tedarik A.Ş.", "Uyd Malzeme 3", "2", "7,25", "USD", "14,50"],
]
BASLIK = ["Firma Kodu", "Sipariş No", "Sipariş Tarihi", "Tedarikçi Adı", "Malzeme Adı", "Miktar", "Birim Fiyat", "Para Birimi",
          "Tutar KDV Hariç"]
ESLEME = {"company_code": 0, "order_no": 1, "approval_date": 2, "supplier_name": 3, "product_name": 4, "quantity": 5,
          "unit_price": 6, "currency": 7, "amount_excl_tax": 8}


def _csv(rows):
    return "\n".join(",".join(f'"{v}"' for v in r) for r in rows).encode("utf-8")


def _say(db_path, sql):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(sql).fetchone()[0]
    finally:
        conn.close()


# ─── K1 tespit ────────────────────────────────────────────────────────────────

def test_tespit_veri_satiri_basliksiz_baslik_satiri_baslikli_belirsiz_none():
    t = baslik_tespiti(SATIRLAR)
    assert t["baslik_var"] is False and t["satir"] == 0
    assert "veri" in t["kanit"][0] and any("tarih" in k for k in t["kanit"][1:])
    assert baslik_tespiti([BASLIK] + SATIRLAR)["baslik_var"] is True
    metin = [["Uyd A", "Uyd B"], ["Uyd C", "Uyd D"], ["Uyd E", "Uyd F"]]
    assert baslik_tespiti(metin)["baslik_var"] is None                     # kanıt yok → karar yok, arayüz sorar
    assert baslik_tespiti([])["baslik_var"] is None


def test_tespit_rapor_ust_satirlari_baslikli_kalir():
    rows = [["Satınalma Sipariş Raporu"], ["Rapor Tarihi: 01.09.2026"], [], BASLIK] + SATIRLAR * 3
    t = baslik_tespiti(rows)
    assert t["baslik_var"] is True and t["satir"] == 3


def test_dosya_zekasi_basliksiz_sutun_adlari_hicbir_satir_atlanmaz():
    d = dosya_zekasi(SATIRLAR, basliksiz=True)
    assert d["baslik_yok"] is True and d["baslik_satiri"] == -1 and d["baslik_var"] is False
    assert d["basliklar"] == [f"Sütun {i}" for i in range(1, 10)] and d["ust_satirlar"] == []
    assert d["veri_satiri"] == 3 and d["ayiklanan"] == []


def test_kaynak_okumasi_baslik_yok_ilk_satir_kayit(tmp_path):
    yol = tmp_path / "b.csv"
    yol.write_bytes(_csv(SATIRLAR))
    ok = ExcelKaynak(str(yol)).oku({"baslik_yok": True})
    rows = list(ok[1])
    assert ok[0] == [f"Sütun {i}" for i in range(1, 10)] and len(rows) == 3 and rows[0][1] == "S-100"
    assert ok.ilk_veri_satiri == 1
    ok2 = ExcelKaynak(str(yol)).oku({"baslik_satiri": -1})                  # header_row = -1 eş anlamlı
    assert len(list(ok2[1])) == 3
    ok3 = ExcelKaynak(str(yol)).oku({"baslik_yok": True, "atla": 1})
    assert [r[1] for r in ok3[1]] == ["S-101", "S-102"] and ok3.ilk_veri_satiri == 2


# ─── Uçlar ───────────────────────────────────────────────────────────────────

def test_onizleme_otomatik_basliksiz_ornekler_ilk_satirdan_icerikten_tanindi(admin_client):
    r = admin_client.post("/api/import/preview", files={"file": ("e.csv", _csv(SATIRLAR))},
                          data={"otomatik_baslik": "true"}).json()
    d = r["dosya"]
    assert d["baslik_var"] is False and d["baslik_yok"] is True and d["parametreler"]["baslik_yok"] is True
    assert r["headers"] == [f"Sütun {i}" for i in range(1, 10)]
    assert r["total_rows"] == 3 and r["preview_rows"][0][1] == "S-100"
    t = r["tanima"]
    assert t["basliksiz"]["imza"][:2] == ["#basliksiz", "#sutun 9"]
    for alan, x in t["turler"]["orders"].items():
        assert x.get("oneri_kaynagi") == "icerik", (alan, x)               # başlık puanı 0
        assert not [k for k in x["kanitlar"] if k["tur"] == "baslik"], alan
    # bayraksız istek (16H): K1 'başlık yok' dediyse başlıksız okunur — 1. satır kayıt (eskiden sessizce başlık oluyordu)
    r0 = admin_client.post("/api/import/preview", files={"file": ("e.csv", _csv(SATIRLAR))}).json()
    assert r0["dosya"]["baslik_var"] is False and r0["dosya"]["baslik_yok"] is True and r0["total_rows"] == 3
    assert r0["preview_rows"][0][1] == "S-100"


def test_onizleme_kullanici_secimi_ezer_ve_celiski_400(admin_client):
    f = {"file": ("e.csv", _csv(SATIRLAR))}
    r = admin_client.post("/api/import/preview", files=f, data={"otomatik_baslik": "true", "baslik_yok": "false"}).json()
    assert r["headers"][1] == "S-100" and r["total_rows"] == 2 and r["dosya"]["baslik_yok"] is False
    b = {"file": ("b.csv", _csv([BASLIK] + SATIRLAR))}
    r = admin_client.post("/api/import/preview", files=b, data={"otomatik_baslik": "true"}).json()
    assert r["dosya"]["baslik_var"] is True and r["headers"] == BASLIK
    assert r["tanima"]["turler"]["orders"]["order_no"]["oneri_kaynagi"] == "baslik"
    r = admin_client.post("/api/import/preview", files=b, data={"baslik_yok": "true"}).json()
    assert r["total_rows"] == 4 and r["preview_rows"][0][1] == "Sipariş No"      # kullanıcı "veri" dedi
    assert admin_client.post("/api/import/preview", files=b,
                             data={"baslik_yok": "true", "header_row": "0"}).status_code == 400
    metin = {"file": ("m.csv", _csv([["Uyd A", "Uyd B"], ["Uyd C", "Uyd D"], ["Uyd E", "Uyd F"]]))}
    r = admin_client.post("/api/import/preview", files=metin, data={"otomatik_baslik": "true"}).json()
    assert r["dosya"]["baslik_var"] is None and r["dosya"]["baslik_yok"] is False       # emin değil → sorulur


def test_uygula_uc_satirlik_basliksiz_uc_kayit(admin_client, db_path):
    f = {"file": ("e.csv", _csv(SATIRLAR))}
    govde = {"data_type": "orders", "mapping_json": json.dumps(ESLEME), "baslik_yok": "true",
             "rates_json": json.dumps({"USD": 40.0})}
    kuru = admin_client.post("/api/import/apply", files=f, data=dict(govde, dry_run="true")).json()
    assert kuru["total_rows"] == 3 and kuru["skipped"] == 0, kuru
    s = admin_client.post("/api/import/apply", files=f, data=govde).json()
    assert s["total_rows"] == 3 and s["skipped"] == 0 and not s["errors"], s
    assert _say(db_path, "SELECT COUNT(*) FROM order_items") == 3
    assert _say(db_path, "SELECT COUNT(*) FROM purchase_orders WHERE order_no='S-100'") == 1     # İLK satır kayıt
    esleme = json.loads(_say(db_path, "SELECT esleme FROM import_runs WHERE dry_run=0 ORDER BY id DESC LIMIT 1"))
    assert esleme["kaynak_parametreleri"]["baslik_yok"] is True and esleme["baslik_satiri"] == -1
    # header_row = -1 eş anlamlı (yeni tablo yok, aynı kayıtlar güncellenir)
    s2 = admin_client.post("/api/import/apply", files=f, data={"data_type": "orders", "dry_run": "true",
                                                               "mapping_json": json.dumps(ESLEME), "header_row": "-1",
                                                               "rates_json": json.dumps({"USD": 40.0})}).json()
    assert s2["total_rows"] == 3


def test_profil_ve_ogrenme_duzen_konum_anahtariyla(admin_client):
    esleme_ad = {"order_no": "Sütun 2", "supplier_name": "Sütun 4", "product_name": 4}
    assert admin_client.post("/api/settings/templates", json={"name": "Uyd ERP başlıksız", "data_type": "orders",
                                                              "mapping": esleme_ad}).status_code == 200
    sid = admin_client.get("/api/settings/templates").json()[0]["id"]
    f = {"file": ("e.csv", _csv(SATIRLAR))}
    s = admin_client.post("/api/import/apply", files=f, data={
        "data_type": "orders", "mapping_json": json.dumps(ESLEME), "baslik_yok": "true", "sablon_id": str(sid),
        "rates_json": json.dumps({"USD": 40.0})}).json()
    assert s["profil_imzasi"] == {"sablon_id": sid, "guncellendi": True}
    assert s["ogrenilen"]["olumlu"] == len(ESLEME)
    kay = admin_client.get("/api/import/ogrenilen").json()["kayitlar"]
    assert kay and all(k["baslik"].startswith("Başlıksız düzen ") for k in kay)
    assert {k["baslik"].rsplit("· ", 1)[1] for k in kay if k["alan"] == "order_no"} == {"Sütun 2"}
    # aynı ERP dökümü (başka kayıtlar, aynı düzen) tekrar gelir
    yeni = [["Z01", "S-2%02d" % i, "0%d.04.2025" % (i + 1), "Uyd Kimya A.Ş.", f"Uyd Malzeme {i}", str(i + 1), "4,00", "EUR",
             "%d,00" % (4 * (i + 1))] for i in range(4)]
    r = admin_client.post("/api/import/preview", files={"file": ("y.csv", _csv(yeni))},
                          data={"otomatik_baslik": "true"}).json()
    assert r["dosya"]["baslik_yok"] is True
    o = r["profil"]["oneri"]
    assert o and o["sablon_id"] == sid and o["esleme"] == {"order_no": 1, "supplier_name": 3, "product_name": 4}
    t = r["tanima"]["turler"]["orders"]
    assert t["order_no"]["sutun"] == 1 and t["order_no"]["oneri_kaynagi"] == "ogrenilmis"
    assert "Sütun 2" in t["order_no"]["kanit"] and "Başlıksız düzen" not in json.dumps(r["tanima"], ensure_ascii=False)
    # başlıklı dosya başlıksız profile önerilmez (imza jetonları örtüşmez)
    rb = admin_client.post("/api/import/preview", files={"file": ("b.csv", _csv([BASLIK] + SATIRLAR))},
                           data={"otomatik_baslik": "true"}).json()
    assert rb["profil"]["oneri"] is None
    # sütun sayısı farklı düzen: aynı öğrenme anahtarı DEĞİL
    kisa = [r_[:8] for r_ in yeni]
    rk = admin_client.post("/api/import/preview", files={"file": ("k.csv", _csv(kisa))},
                           data={"otomatik_baslik": "true"}).json()
    assert rk["tanima"]["turler"]["orders"]["order_no"].get("oneri_kaynagi") != "ogrenilmis"


def test_basliksiz_imza_konumlu_ve_baslikli_imzayla_ortusmez():
    i1 = basliksiz_imza(SATIRLAR)
    assert i1[:2] == ["#basliksiz", "#sutun 9"] and i1[3] == "#2 kod" and i1[4] == "#3 tarih"
    assert basliksiz_imza([list(reversed(r)) for r in SATIRLAR]) != i1              # sıra imzaya girer (konum)
