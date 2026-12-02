"""Tur 16H — denetim 16H bulgularının düzeltmesi (başlıksız dosya). UYDURMA veri.

#2 dosya ucu başlık bilgisi (baslik_yok / header_row) gelmezse sunucu K1 tespitini uygular: başlıksız → 1. satır KAYIT;
   emin değil → 422 (pano ucu ile aynı). Sessiz ilk satır kaybı yok (8 satır → 8 kayıt ya da 422, asla 7).
#3 1. satır yalnız tam sayı (1..N sıra / kısa tam sayılar) → 'emin değil' (sütun numarası başlığı olabilir).
#4 başlıksız öğrenilmiş konum, sütunun İÇERİĞİYLE çelişiyorsa önerilmez; yanıtta 'öğrenilen konum bu dosyada tutmuyor'
   uyarısı + kanıt."""
import json

from app.services.tanima.dosya import baslik_tespiti


def _csv(rows):
    return "\n".join(",".join(f'"{v}"' for v in r) for r in rows).encode("utf-8")


def _tl(x):
    return f"{x:.2f}".replace(".", ",")


# 8 satır, başlık YOK: miktar tam sayı, birim fiyat kesirli, tutar = miktar × birim fiyat (kısıt tutar)
VERI = [["Z01", f"S-{100 + i}", f"{15 + i}.03.2025", "Uyd Tedarik A.Ş." if i % 2 else "Uyd Yapı Ltd. Şti.",
         f"Uyd Malzeme {i}", str(i + 2), _tl(10.5 + i), "TRY", _tl((i + 2) * (10.5 + i))] for i in range(8)]
ES = {"company_code": 0, "order_no": 1, "approval_date": 2, "supplier_name": 3, "product_name": 4, "quantity": 5,
      "unit_price": 6, "currency": 7, "amount_excl_tax": 8}
BASLIK = ["Firma Kodu", "Sipariş No", "Sipariş Tarihi", "Tedarikçi Adı", "Malzeme Adı", "Miktar", "Birim Fiyat",
          "Para Birimi", "Tutar KDV Hariç"]
BELIRSIZ = [[f"Uyd Ad {i}", f"Uyd Yer {i}", f"Uyd Not {i}"] for i in range(8)]      # başlık mı veri mi: kanıt yok


# ─── #2 dosya ucu ────────────────────────────────────────────────────────────

def test_apply_bayraksiz_basliksiz_dosya_8_kayit_ilk_satir_kaybolmaz(admin_client):
    ap = admin_client.post("/api/import/apply", files={"file": ("e.csv", _csv(VERI))},
                           data={"data_type": "orders", "mapping_json": json.dumps(ES), "dry_run": "true"})
    assert ap.status_code == 200, ap.text
    assert ap.json()["total_rows"] == 8


def test_preview_bayraksiz_basliksiz_dosya_8_satir(admin_client):
    pv = admin_client.post("/api/import/preview", files={"file": ("e.csv", _csv(VERI))}).json()
    assert pv["total_rows"] == 8 and pv["dosya"]["baslik_yok"] is True
    assert pv["headers"] == [f"Sütun {i}" for i in range(1, 10)]


def test_bayraksiz_belirsiz_ilk_satir_422_acik_secimle_gecer(admin_client):
    es = {"supplier_name": 0, "product_name": 1}
    for uc, data in (("/api/import/apply", {"data_type": "orders", "mapping_json": json.dumps(es), "dry_run": "true"}),
                     ("/api/import/preview", {})):
        r = admin_client.post(uc, files={"file": ("b.csv", _csv(BELIRSIZ))}, data=data)
        assert r.status_code == 422, (uc, r.status_code, r.text)
        assert "başlık mı veri mi" in r.text
    evet = admin_client.post("/api/import/apply", files={"file": ("b.csv", _csv(BELIRSIZ))},
                             data={"data_type": "orders", "mapping_json": json.dumps(es), "dry_run": "true",
                                   "baslik_yok": "true"})
    assert evet.status_code == 200 and evet.json()["total_rows"] == 8
    hayir = admin_client.post("/api/import/apply", files={"file": ("b.csv", _csv(BELIRSIZ))},
                              data={"data_type": "orders", "mapping_json": json.dumps(es), "dry_run": "true",
                                    "header_row": "0"})
    assert hayir.status_code == 200 and hayir.json()["total_rows"] == 7          # açık seçim: 1. satır başlık
    # otomatik_baslik açık önizleme soruyu YANITTA taşır (arayüz sorar) — 422 değil
    oto = admin_client.post("/api/import/preview", files={"file": ("b.csv", _csv(BELIRSIZ))},
                            data={"otomatik_baslik": "true"})
    assert oto.status_code == 200 and oto.json()["dosya"]["baslik_var"] is None


def test_bayraksiz_baslikli_dosya_eskisi_gibi(admin_client):
    ap = admin_client.post("/api/import/apply", files={"file": ("h.csv", _csv([BASLIK] + VERI))},
                           data={"data_type": "orders", "mapping_json": json.dumps(ES), "dry_run": "true"})
    assert ap.status_code == 200 and ap.json()["total_rows"] == 8


# ─── #3 sayısal başlık ───────────────────────────────────────────────────────

def test_sira_numarasi_ya_da_kisa_tamsayi_ilk_satir_emin_degil():
    sira = [["1", "2", "3", "4"]] + [[str(i), str(i * 2), str(i * 3), str(i * 4)] for i in range(1, 10)]
    t = baslik_tespiti(sira)
    assert t["baslik_var"] is None and any("sütun numarası" in k for k in t["kanit"])
    sira_int = [[1, 2, 3, 4]] + [[i * 10, i * 20, i * 30, i * 40] for i in range(1, 10)]    # xlsx: sayı hücresi
    assert baslik_tespiti(sira_int)["baslik_var"] is None
    kisa = [["7", "12", "5"]] + [[str(i), str(i + 9), str(i * 2)] for i in range(1, 10)]
    assert baslik_tespiti(kisa)["baslik_var"] is None
    # uzun tam sayılı (kod/numara) veri satırı ve gerçek başlıksız döküm kararını korur
    uzun = [[str(100000 + i), str(200000 + i)] for i in range(10)]
    assert baslik_tespiti(uzun)["baslik_var"] is False
    assert baslik_tespiti(VERI)["baslik_var"] is False


# ─── #4 öğrenilmiş konum × içerik ───────────────────────────────────────────

def test_ogrenilen_konum_icerikle_celisirse_onerilmez_uyari_doner(admin_client):
    s = admin_client.post("/api/import/apply", files={"file": ("e.csv", _csv(VERI))},
                          data={"data_type": "orders", "mapping_json": json.dumps(ES), "baslik_yok": "true"}).json()
    assert s["total_rows"] == 8, s
    # aynı ERP düzeni; Tedarikçi ↔ Malzeme ve Miktar ↔ Birim fiyat yer değiştirmiş (tip dizisi aynı)
    tak = [[r[0], "S-9%02d" % i, r[2], r[4], r[3], r[6], r[5], r[7], r[8]] for i, r in enumerate(VERI)]
    r = admin_client.post("/api/import/preview", files={"file": ("t.csv", _csv(tak))},
                          data={"otomatik_baslik": "true"}).json()
    assert r["dosya"]["baslik_yok"] is True
    t = r["tanima"]["turler"]["orders"]
    for alan, eski in (("supplier_name", 3), ("product_name", 4), ("quantity", 5), ("unit_price", 6)):
        x = t[alan]
        assert x["sutun"] != eski and x.get("oneri_kaynagi") != "ogrenilmis", (alan, x)
        u = x["ogrenilen_uyari"]
        assert u["sutun"] == eski and u["metin"] == "öğrenilen konum bu dosyada tutmuyor" and u["kanit"], (alan, u)
    uy = {(u["veri_turu"], u["alan"]) for u in r["tanima"]["ogrenilen_uyarilari"]}
    assert {("orders", a) for a in ("supplier_name", "product_name", "quantity", "unit_price")} <= uy
    # yeri değişmeyen alan öğrenilmiş öneri olarak kalır (gereksiz uyarı yok)
    assert t["order_no"]["sutun"] == 1 and t["order_no"]["oneri_kaynagi"] == "ogrenilmis"
    assert "ogrenilen_uyari" not in t["order_no"] and "ogrenilen_uyari" not in t["approval_date"]


def test_ogrenilen_konum_ayni_duzende_uyarisiz(admin_client):
    admin_client.post("/api/import/apply", files={"file": ("e.csv", _csv(VERI))},
                      data={"data_type": "orders", "mapping_json": json.dumps(ES), "baslik_yok": "true"})
    ayni = [[r[0], "S-8%02d" % i] + r[2:] for i, r in enumerate(VERI)]
    r = admin_client.post("/api/import/preview", files={"file": ("a.csv", _csv(ayni))},
                          data={"otomatik_baslik": "true"}).json()
    t = r["tanima"]["turler"]["orders"]
    assert r["tanima"]["ogrenilen_uyarilari"] == []
    for alan in ("supplier_name", "product_name", "quantity", "unit_price"):
        assert t[alan]["sutun"] == ES[alan] and t[alan]["oneri_kaynagi"] == "ogrenilmis", (alan, t[alan])
