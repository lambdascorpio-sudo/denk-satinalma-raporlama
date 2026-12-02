"""Tur 77 P5: analytics uçlarının firma satırı satır içi `tesis_kirilimi` taşır; Σ kırılım = satır, kapı kapalıyken birebir eskisi,
kısıtlı kullanıcıda karışık siparişin öbür tesisi hiçbir kırılımda yok. Tohum uydurma: sipariş 1 karışık (A1 + A2), sipariş 3 atanmamış."""
import json
import re
import sqlite3

import pytest

from app.filters import alan_suzgecleri_coz, alanlari_ayarla
from app.services import rapor_motoru as RM
from app.services import tesis as T
from app.services.analytics import icgoru as I
from app.services.analytics import uyum as U
from app.services.ekip import hesap as EH
from tests.test_firma_yetki_detektor import A, B
from tests.test_tesis_yetki_cekirdek import A1, A2, B1, _kisitli, api  # noqa: F401 (api: fikstür)
from tests.test_veri_girisi import _kural

KIRILIMLI = {"/api/analytics/category-spend": ("total_spend", lambda g: g),
             "/api/analytics/firm-discipline": ("age_180_plus", lambda g: g),
             "/api/analytics/sankey": ("value", lambda g: g["links"] if isinstance(g, dict) else g),
             "/api/analytics/payments": ("total_spend", lambda g: g["upcoming_payments"])}


def _kapat(db_path):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE settings SET value = 'kapali' WHERE key = 'tesis_boyutu'")
    c.commit()
    c.close()


def _fatura_bekliyor(db_path):
    """Tohumda fatura durumu boş; `upcoming_payments` boş durumu saymaz, satır oluşsun."""
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET invoice_status = 'Bekliyor'")
    c.commit()
    c.close()


def _sade(x):
    """`tesis_kirilimi` anahtarları atılmış kopya: kapalı kapı yanıtı bununla birebir karşılaştırılır."""
    if isinstance(x, dict):
        return {k: _sade(v) for k, v in x.items() if k != "tesis_kirilimi" and k not in ("tesis_id", "tesis", "tesis_durumu")}
    return [_sade(v) for v in x] if isinstance(x, list) else x


@pytest.mark.parametrize("uc", KIRILIMLI)
def test_kirilim_toplami_satirla_ayni(api, db_path, uc):  # noqa: F811
    _fatura_bekliyor(db_path)
    alan, sec = KIRILIMLI[uc]
    satirlar = sec(api.get(uc).json())
    assert satirlar                                                     # boş liste geçti sayılmaz
    for s in satirlar:
        assert s["tesis_kirilimi"], s
        assert sum(k[alan] or 0 for k in s["tesis_kirilimi"]) == pytest.approx(s[alan] or 0)
        assert all(k["tesis_id"] is not None or k["tesis"] == T.ATANMAMIS_ETIKET for k in s["tesis_kirilimi"])
        assert all(k["tesis_id"] is None or " / " in k["tesis"] for k in s["tesis_kirilimi"])


def test_karisik_siparis_tutar_toplanir_siparis_sayisi_toplanmaz(api):  # noqa: F811
    a = [s for s in api.get("/api/analytics/category-spend").json() if s["company_name"] == "Örnek Firma A"]
    assert len(a) == 1 and a[0]["order_count"] == 3
    kovalar = {k["tesis_id"]: k for k in a[0]["tesis_kirilimi"]}
    assert set(kovalar) == {A1, A2, None} and kovalar[None]["tesis"] == T.ATANMAMIS_ETIKET
    assert kovalar[A1]["total_spend"] == 100 and kovalar[A2]["total_spend"] == 1700000 and kovalar[None]["total_spend"] == 700000
    assert sum(k["order_count"] for k in kovalar.values()) == 4          # karışık sipariş iki tesiste: toplanmaz, kural dayanakta


def test_disiplin_skoru_kirilimda_kendi_paydasi(api, db_path):  # noqa: F811
    for s in api.get("/api/analytics/firm-discipline").json():
        for k in s["tesis_kirilimi"]:
            eski = k["age_91_180"] + k["age_180_plus"]
            assert k["discipline_score"] == round(max(0, 100 - eski / (k["total_orders"] or 1) * 100))
        assert "_firma" not in s


def test_risk_kalem_satiri_ve_eski_siparis_tesis_tasir(api, db_path):  # noqa: F811
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET promised_date = '2020-01-15'")
    c.execute("UPDATE purchase_orders SET approval_date = '2026-06-01' WHERE id = 5")
    c.commit()
    c.close()
    g = api.get("/api/analytics/risk").json()
    kalem = g["gecikmis_kalem_items"]
    assert kalem and {r["tesis_id"] for r in kalem} >= {A1, A2, None}
    assert all(r["tesis_id"] is None and r["tesis"] is None or " / " in r["tesis"] for r in kalem)
    for s in g["old_pending_orders"]:
        assert sum(k["total_spend"] or 0 for k in s["tesis_kirilimi"]) == pytest.approx(s["total_spend"] or 0)
        assert sum(k["pending_items"] for k in s["tesis_kirilimi"]) == s["pending_items"]


def test_nakliye_firma_ve_genel_kirilim_toplami(api):  # noqa: F811
    _kural(api, {"kurallar": [{"tur": "kod", "deger": "URUN-A2-KOD"}]})
    g = api.get("/api/analytics/nakliye").json()
    assert g["firma"] and g["toplam"]["nakliye_try"]
    for alan in ("nakliye_try", "mal_try", "nakliye_kalem", "mal_kalem"):
        assert sum(k[alan] or 0 for k in g["tesis_kirilimi"]) == pytest.approx(g["toplam"][alan] or 0)
        for f in g["firma"]:
            assert sum(k[alan] or 0 for k in f["tesis_kirilimi"]) == pytest.approx(f[alan] or 0)
    a = next(f for f in g["firma"] if f["company_id"] == A)
    assert {k["tesis_id"]: k["nakliye_try"] for k in a["tesis_kirilimi"]}[A2] == 1700000


def _uyum_kumesi():
    ks = [{"order_id": 1, "tesis_id": A1, "requestor": "AY", "company_id": A, "company_name": "F", "product_id": 1, "tl": 100.0, "kur": 1},
          {"order_id": 1, "tesis_id": A2, "requestor": "AY", "company_id": A, "company_name": "F", "product_id": 2, "tl": 900.0, "kur": 1},
          {"order_id": 2, "tesis_id": None, "requestor": "AY", "company_id": A, "company_name": "F", "product_id": 2, "tl": None, "kur": None}]
    return ks, {A1: "A01 / 01", A2: "A01 / 02"}


def test_uyum_talep_eden_harcama_toplanir(api):  # noqa: F811
    ks, sozluk = _uyum_kumesi()
    s = U._talep_eden(ks, {}, sozluk)["rows"][0]
    assert sum(k["harcama_try"] or 0 for k in s["tesis_kirilimi"]) == s["harcama_try"] == 1000.0
    assert sum(k["kur_yok_kalem"] for k in s["tesis_kirilimi"]) == s["kur_yok_kalem"] == 1
    kova = {k["tesis_id"]: k for k in s["tesis_kirilimi"]}
    assert kova[None]["tesis"] == T.ATANMAMIS_ETIKET and kova[None]["harcama_try"] is None      # veri yok, 0 değil
    assert U._talep_eden(ks, {}, {})["rows"][0]["tesis_kirilimi"] == []


def test_uyum_onay_medyani_tesisin_kendi_adimlarindan(api):  # noqa: F811
    from datetime import datetime as D
    ks, sozluk = _uyum_kumesi()
    adim = [{"stage": 1, "name": "ON", "ts": D(2025, 1, 1)}, {"stage": 2, "name": "ON", "ts": D(2025, 1, 5)}]
    sip = {o: {"order_id": o, "company_id": A, "company_name": "F", "request_date": None, "onay": (adim, 0)} for o in (1, 2)}
    s = U._onay_hizi(sip, 1, ks, sozluk)["rows"][0]
    kova = {k["tesis_id"]: k for k in s["tesis_kirilimi"]}
    assert set(kova) == {A1, A2, None} and kova[A1]["medyan_gun"] == 4 and kova[A1]["siparis"] == 1
    assert sum(k["siparis"] for k in kova.values()) == 3 and s["siparis"] == 2      # karışık sipariş iki tesiste: toplanmaz
    assert U._onay_hizi(sip, 1, ks, {})["rows"][0]["tesis_kirilimi"] == []


@pytest.mark.parametrize("uc", [*KIRILIMLI, "/api/analytics/nakliye", "/api/analytics/uyum"])
def test_kapi_kapaliyken_satirlar_birebir_kirilim_bos(api, db_path, uc):  # noqa: F811
    acik = api.get(uc).json()
    _kapat(db_path)
    kapali = api.get(uc).json()
    assert _sade(kapali) == _sade(acik)

    def kirilimlar(x):
        if isinstance(x, dict):
            yield from ([x["tesis_kirilimi"]] if "tesis_kirilimi" in x else [])
            for v in x.values():
                yield from kirilimlar(v)
        elif isinstance(x, list):
            for v in x:
                yield from kirilimlar(v)
    assert all(k == [] for k in kirilimlar(kapali))


@pytest.mark.parametrize("uc", ["/api/analytics/category-spend", "/api/analytics/sankey", "/api/analytics/payments",
                                "/api/analytics/firm-discipline"])
def test_kisitli_kullanici_karisik_siparisin_obur_tesisini_gormez(api, db_path, uc):  # noqa: F811
    _fatura_bekliyor(db_path)
    iz, _u, _p = _kisitli(api, "izle_a1", [A], tesisler=[A1], tesis_firmalari=[])
    r = iz.get(uc)
    assert r.status_code == 200, r.text[:200]
    assert "TESISA2ADI" not in r.text and "1700000" not in r.text and "900000" not in r.text

    def tesisler(x):
        if isinstance(x, dict):
            for k in x.get("tesis_kirilimi") or []:
                yield k["tesis_id"]
            for v in x.values():
                yield from tesisler(v)
        elif isinstance(x, list):
            for v in x:
                yield from tesisler(v)
    gorulen = set(tesisler(r.json()))
    assert gorulen == {A1}, gorulen                                       # boş küme geçti sayılmaz; B1, A2, atanmamış yok
    assert B1 not in gorulen and A2 not in gorulen


NAKIT = "/api/analiz/nakit"


# --- P5: teklif/talep kaynakları `?f=tesis:` süzgecini alır; maskeli vade etkiye girmez ---

def _ham(db_path):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    return c


def _suzgecli(c, tesis):
    alanlar = alan_suzgecleri_coz(c, [f"tesis:{tesis}"])
    alanlari_ayarla(alanlar)
    return alanlar


def test_urun_teklif_gecmisi_tesis_suzgeci(api):  # noqa: F811
    tumu = api.get("/api/products/1/teklifler").json()["data"]
    assert {x["rfq_no"] for x in tumu} == {"RFQ-A1", "RFQ-A2", "RFQ-BOS", "RFQ-B1"}
    for tesis, rfq in ((A1, "RFQ-A1"), (A2, "RFQ-A2"), (B1, "RFQ-B1")):
        j = api.get("/api/products/1/teklifler", params={"f": f"tesis:{tesis}"}).json()["data"]
        assert [x["rfq_no"] for x in j] == [rfq]


@pytest.mark.parametrize("tesis,talep,kalem", [(A1, 2, 2), (A2, 3, 3)])
def test_uyum_talep_dokumu_tesis_suzgeci_karisik_talep(api, tesis, talep, kalem):  # noqa: F811
    t = api.get("/api/analytics/uyum", params={"f": f"tesis:{tesis}"}).json()["talep_dokumu"]
    assert (t["satir"], t["kalem"]) == (talep, kalem)         # karışık talep 4 iki tesiste; yalnız o tesisin kalemi sayılır


def test_uyum_talep_dokumu_suzgecsiz_tum_kalemler(api):  # noqa: F811
    t = api.get("/api/analytics/uyum").json()["talep_dokumu"]
    assert (t["satir"], t["kalem"]) == (5, 6)


@pytest.mark.parametrize("tesis,beklenen", [(A1, {1: {1}, 4: {1}}), (A2, {2: {2}, 4: {2}, 5: {2}})])
def test_ekip_talep_tesis_suzgeci_karisik_kalem(api, db_path, tesis, beklenen):  # noqa: F811
    c = _ham(db_path)
    try:
        _suzgecli(c, tesis)
        t = EH._talepler(c, EH.Kapsam(c, None, A))
        assert {k: v["urunler"] for k, v in t.items()} == beklenen   # 5: bağlı siparişli, kalem tesisi boş, başlıktan
    finally:
        alanlari_ayarla(())
        c.close()


def test_ekip_talep_suzgecsiz_karisik_iki_kalem(api, db_path):  # noqa: F811
    c = _ham(db_path)
    try:
        assert EH._talepler(c, EH.Kapsam(c, None, A))[4]["urunler"] == {1, 2}
    finally:
        c.close()


@pytest.mark.parametrize("f,tutar", [([], 40), ([f"tesis:{A1}"], 10), ([f"tesis:{A1}|{A2}"], 20), ([f"tesis:{B1}"], 10)])
def test_kendin_kur_teklif_tabani_tesis_suzgeci(api, f, tutar):  # noqa: F811
    tanim = {"taban": "teklif", "gruplar": ["firma"], "olculer": ["teklif_tutari"], "suzgec": {"f": f}}
    j = api.get("/api/raporlar/calistir", params={"tanim": json.dumps(tanim)}).json()
    assert j["toplam"]["degerler"]["teklif_tutari"] == tutar
    assert not f or j["dayanak"]["suzgec"]                               # uygulanan tesis süzgeci özette görünür


def test_teklif_fiyat_kumesi_tanim_ve_istek_suzgeci(api, db_path):  # noqa: F811
    c = _ham(db_path)
    try:
        assert len(RM.teklif_fiyat_kumesi(c, None, None, None)) == 4
        tanim = alan_suzgecleri_coz(c, [f"tesis:{A2}"])
        assert len(RM.teklif_fiyat_kumesi(c, None, None, None, tanim)) == 1      # tanımın süzgeci
        _suzgecli(c, A1)
        assert len(RM.teklif_fiyat_kumesi(c, None, None, None)) == 1             # None: isteğin süzgeci
        assert len(RM.teklif_fiyat_kumesi(c, None, None, None, ())) == 4         # (): süzgeç yok
    finally:
        alanlari_ayarla(())
        c.close()


def test_teklif_bandi_notu_suzgec_bagimsizligini_soyler():
    assert "tesis süzgecinden bağımsız, tüm tekliflerden" in I.NOT_TEKLIF_BANDI


def _vade_tohumu(db_path):
    """Tedarikçi 1: A 30 gün, B 60 gün. Sipariş 1 karışık (A1+A2): A1 kısıtlısına vadesi maskeli, kalem A1 100 TL. Sipariş 6 yalnız
    A1, 1000 TL, vadesi okunur. Sipariş 3 kısıtsızda okunamayan vadeli (700000 TL, tesissiz)."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_type, currency, "
              "exchange_rate, source) VALUES(6, 'UYD-6', ?, 1, '2025-03-01', 'PO001', 'TRY', 1.0, 'SA')", (A,))
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
              "tesis_id) VALUES(6, 1, 1, 'AD', 1000, 1000, 1000, ?)", (A1,))
    T.basliklari_turet(c, [6])
    c.execute("UPDATE purchase_orders SET payment_terms = '30 gun' WHERE id IN (1, 6)")
    c.execute("UPDATE purchase_orders SET payment_terms = '60 gun' WHERE id = 5")
    c.execute("UPDATE purchase_orders SET payment_terms = NULL WHERE id = 3")
    c.commit()
    c.close()


def _vade_satiri(j):
    if isinstance(j, dict):
        if j.get("key") == "vade_firma_farki":
            return j
        j = list(j.values())
    if isinstance(j, list):
        for v in j:
            b = _vade_satiri(v)
            if b:
                return b
    return None


def test_nakit_vade_etkisi_kisitli_maskeli_siparis_girmez(api, db_path):  # noqa: F811
    _vade_tohumu(db_path)
    iz, _u, _p = _kisitli(api, "izle_vade", [A, B], tesisler=[A1, B1], tesis_firmalari=[])
    v = iz.get(NAKIT).json()["vade"]
    assert v["vade_gizli_siparis"] == 1 and "okunamayan 1 sipariş" in v["kural"]
    assert v["etki_try"] == pytest.approx(1000 / v["donem_gun"] * 30, abs=0.01)       # maskeli sipariş 1'in 100 TL'si yok
    assert v["satirlar"][0]["en_kisa_gun"] == 30 and v["satirlar"][0]["en_uzun_gun"] == 60


def test_nakit_vade_etkisi_kisitsiz_okunamayan_vade_etkide_kalir(api, db_path):  # noqa: F811
    _vade_tohumu(db_path)
    v = api.get(NAKIT).json()["vade"]
    assert v["vade_gizli_siparis"] == 0 and "okunamayan" not in v["kural"]
    h = 100 + 900000 + 700000 + 1000                                                  # sipariş 3 vadesiz ama etkide (eski sonuç)
    assert v["etki_try"] == pytest.approx(h / v["donem_gun"] * 30, abs=0.01)


def test_tedarikci_vade_etkisi_kisitli_maskeli_siparis_girmez(api, db_path):  # noqa: F811
    _vade_tohumu(db_path)
    iz, _u, _p = _kisitli(api, "izle_vade2", [A, B], tesisler=[A1, B1], tesis_firmalari=[])
    s = _vade_satiri(iz.get("/api/icgoru/tedarikci/1").json())
    assert s["basis"]["vade_gizli_siparis"] == 1 and "okunamayan 1 sipariş" in s["basis"]["text"]
    gun = int(re.search(r"/ (\d+) gün\)", s["basis"]["text"]).group(1))
    assert s["impact_try"] == pytest.approx(1000 / gun * 30, abs=0.01)


def test_tedarikci_vade_etkisi_kisitsiz_ayni_sonuc(api, db_path):  # noqa: F811
    _vade_tohumu(db_path)
    s = _vade_satiri(api.get("/api/icgoru/tedarikci/1").json())
    assert s["basis"]["vade_gizli_siparis"] == 0 and "okunamayan" not in s["basis"]["text"]
    gun = int(re.search(r"/ (\d+) gün\)", s["basis"]["text"]).group(1))
    assert s["impact_try"] == pytest.approx((100 + 900000 + 700000 + 1000) / gun * 30, abs=0.01)


def test_kendin_kur_teklif_tabani_tesis_disi_suzgec_reddedilir(api):  # noqa: F811
    tanim = {"taban": "teklif", "gruplar": ["firma"], "olculer": ["teklif_tutari"], "suzgec": {"f": ["tedarikci:1"]}}
    r = api.get("/api/raporlar/calistir", params={"tanim": json.dumps(tanim)})
    assert r.status_code == 400 and "teklif tabanında uygulanamaz" in r.text
