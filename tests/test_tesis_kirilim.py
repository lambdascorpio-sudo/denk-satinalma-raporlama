"""Tur 77 P5: firma kırılımı olan analiz yanıtları tesisi de taşır. Tohum uydurma: A kalemleri tesis 100, B kalemleri atanmamış."""
import sqlite3
from collections import Counter

import pytest

from tests.test_firma_yetki_detektor import ortam  # noqa: F401 (fixture)
from tests.test_tesis_cekirdek_detektor import ACIK_KIRILIM, _tesis_ekle
from tests.test_tesis_yetki_cekirdek import A, A1, A2, A2_ISARETLERI, B as B_FIRMA, B1, _kisitli, _seed

ALANLAR = ("gecikmis_kalem", "gelecek_tumu_kalem", "termin_yok_kalem")


def _kirilim(admin, ad):
    r = admin.get(ACIK_KIRILIM, params={"kirilim": ad})
    assert r.status_code == 200, r.text[:200]
    return r.json()["satirlar"]


def _toplam(satirlar):
    return {a: sum(s[a] or 0 for s in satirlar) for a in ALANLAR}


def test_tesis_kirilimi_toplami_firma_ile_ayni_atanmamis_ayri_kova(ortam, db_path):  # noqa: F811
    admin, _ = ortam
    _tesis_ekle(db_path)
    tesis, firma = _kirilim(admin, "tesis"), _kirilim(admin, "firma")
    assert sum(_toplam(tesis).values()) > 0                                # boş liste geçti sayılmaz
    assert _toplam(tesis) == _toplam(firma)
    atanmamis = [s for s in tesis if s["anahtar"] is None]
    assert len(atanmamis) == 1 and atanmamis[0]["ad"] == "Tesis atanmamış"
    assert all(" / " in s["ad"] for s in tesis if s["anahtar"] is not None)


def test_iki_firmada_ayni_kod_ayri_satir(ortam, db_path):  # noqa: F811
    from tests.test_firma_yetki_detektor import B
    admin, _ = ortam
    _tesis_ekle(db_path)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET tesis_id = 200 WHERE order_id IN (SELECT id FROM purchase_orders WHERE company_id = ?)", (B,))
    c.commit()
    c.close()
    satirlar = {s["anahtar"]: s["ad"] for s in _kirilim(admin, "tesis")}
    assert {100, 200} <= set(satirlar) and satirlar[100] != satirlar[200]


def test_kapi_kapaliyken_tesis_kirilimi_yok_firma_birebir(ortam, db_path):  # noqa: F811
    admin, _ = ortam
    _tesis_ekle(db_path)
    acik = _kirilim(admin, "firma")
    c = sqlite3.connect(db_path)
    c.execute("UPDATE settings SET value = 'kapali' WHERE key = 'tesis_boyutu'")
    c.commit()
    c.close()
    assert admin.get(ACIK_KIRILIM, params={"kirilim": "tesis"}).status_code == 400
    assert _kirilim(admin, "firma") == acik


# ─── Gecikmiş kalem ve firma göstergeleri. Tohum: A1 tek kalem, A2 iki kalem, A'da bir atanmamış, B1 tek kalem. ───────
GECIKMIS, GOSTERGE = "/api/analiz/gecikmis-kalem", "/api/analiz/firma-gostergeleri"


def _al(istemci, yol, **q):
    r = istemci.get(yol, params=q)
    assert r.status_code == 200, r.text[:300]
    return r.json()


def _yaz(db_path, sql, *satirlar):
    c = sqlite3.connect(db_path)
    c.executemany(sql, satirlar or [()])
    c.commit()
    c.close()


def _kapi_kapat(db_path):
    _yaz(db_path, "UPDATE settings SET value = 'kapali' WHERE key = 'tesis_boyutu'")


def _geciktir(db_path):
    _yaz(db_path, "UPDATE order_items SET promised_date = '2020-01-01', delivery_status = 'Hiç', received_qty = 0")


def _firma_tohumu(db_path):
    """Onay 2025-03-01, termin 03-10. Kapanma: A1 10 · A2 20 ve 30 · atanmamış 15 gün. Zamanında: A1 evet · A2 biri · atanmamış
    hayır. Fatura: A1 10 ve A2 90000 fazla; A2'nin ikinci kalemi (800000) ve atanmamış kalem (700000) faturasız."""
    _yaz(db_path,
         "UPDATE order_items SET line_status = 'kapandi', closed_date = ?, stock_entry_date = ?, delivery_status = 'OK', "
         "received_qty = 1, promised_date = '2025-03-10', invoice_status = ?, invoice_amount = ?, invoice_unit_price = ?, "
         "invoice_no = ?, invoice_date = ? WHERE order_id = ? AND tesis_id IS ?",
         ("2025-03-11", "2025-03-05", "OK", 110, 110, "F-1", "2025-03-20", 1, A1),
         ("2025-03-21", "2025-03-08", "OK", 990000, 990000, "F-2", "2025-03-20", 1, A2),
         ("2025-03-31", "2025-03-20", "Hiç", None, None, None, None, 2, A2),
         ("2025-03-16", "2025-03-20", "Hiç", None, None, None, None, 3, None))


def test_gecikmis_kalem_tesis_tasir_ve_suzer(admin_client, db_path):
    _seed(db_path)
    _geciktir(db_path)
    tum = _al(admin_client, GECIKMIS)
    assert tum["sayi"] == 5
    assert Counter(s["tesis_id"] for s in tum["satirlar"]) == {A1: 1, A2: 2, None: 1, B1: 1}
    assert all((s["tesis"] is None) == (s["tesis_id"] is None) for s in tum["satirlar"])   # atanmamış satırda tesis None
    assert {x["id"]: x["kalem"] for x in tum["secenekler"]["tesisler"]} == {A1: 1, A2: 2, B1: 1}
    suzulu = _al(admin_client, GECIKMIS, tesis_id=A2)
    assert suzulu["sayi"] == 2 and {s["tesis_id"] for s in suzulu["satirlar"]} == {A2}
    assert suzulu["suzgec"]["tesis_id"] == A2 and suzulu["secenekler"] == tum["secenekler"]


def test_gecikmis_kalem_gorunmeyen_kimlik_var_olmayanla_ayni_yanit(admin_client, db_path):
    _seed(db_path)
    _geciktir(db_path)
    iz = _kisitli(admin_client, "kisitli_g", [A], tesisler=[A1], tesis_firmalari=[])[0]
    r = iz.get(GECIKMIS)
    assert r.status_code == 200, r.text[:300]
    assert {s["tesis_id"] for s in r.json()["satirlar"]} == {A1}
    assert [x["id"] for x in r.json()["secenekler"]["tesisler"]] == [A1]
    assert not [i for i in A2_ISARETLERI if i in r.text]
    # `?f=tesis:` kuralı: görünmeyen ve var olmayan kimlik AYNI 403, gövde kimliği geri yazmaz (varlık sızmaz)
    gorunmeyen, yok = iz.get(GECIKMIS, params={"tesis_id": A2}), iz.get(GECIKMIS, params={"tesis_id": 999999})
    assert gorunmeyen.status_code == yok.status_code == 403
    assert gorunmeyen.json() == yok.json() == {"detail": "Bu tesisin verisini görme yetkiniz yok"}


def test_gecikmis_kalem_gorunur_tesisi_olmayan_kisitlida_kimlik_403(admin_client, db_path):
    _seed(db_path)
    _geciktir(db_path)
    iz = _kisitli(admin_client, "kisitli_a", [A], tesisler=[],
                  tesis_firmalari=[{"company_id": A, "tum": False, "atanmamis": True}])[0]
    tum = _al(iz, GECIKMIS)
    assert tum["sayi"] == 1 and tum["satirlar"][0]["tesis_id"] is None and tum["secenekler"]["tesisler"] == []
    r = iz.get(GECIKMIS, params={"tesis_id": A1})                 # süzgeç sessizce düşüp atanmamış kalemi göstermez
    assert r.status_code == 403 and "satirlar" not in r.json()


def test_gecikmis_kalem_kapi_kapali_alanlar_bos_sayilar_birebir(admin_client, db_path):
    _seed(db_path)
    _geciktir(db_path)
    acik = _al(admin_client, GECIKMIS)
    _kapi_kapat(db_path)
    kapali = _al(admin_client, GECIKMIS)
    assert kapali["secenekler"]["tesisler"] == [] and len(kapali["satirlar"]) == 5
    assert all(s["tesis_id"] is None and s["tesis"] is None for s in kapali["satirlar"])
    suzulu = _al(admin_client, GECIKMIS, tesis_id=A2)                      # süzgeç kapıdan bağımsız: tüm veri "süzülü" görünmez
    assert suzulu["sayi"] == 2 and suzulu["suzgec"]["tesis_id"] == A2
    assert all(s["tesis_id"] is None and s["tesis"] is None for s in suzulu["satirlar"])

    def sade(j):
        return {**j, "secenekler": {k: v for k, v in j["secenekler"].items() if k != "tesisler"},
                "satirlar": [{k: v for k, v in s.items() if k not in ("tesis_id", "tesis")} for s in j["satirlar"]]}
    assert sade(kapali) == sade(acik)


def test_firma_gostergeleri_toplanan_olculer_tutar_medyan_ve_yuzde_kendi_hesabi(admin_client, db_path):
    _seed(db_path)
    _firma_tohumu(db_path)
    j = _al(admin_client, GOSTERGE)
    assert j["tesis_kirilimi_kurali"]
    a = next(s for s in j["satirlar"] if s["company_id"] == A)
    kir = a["tesis_kirilimi"]
    assert [k["tesis_id"] for k in kir] == [A1, A2, None] and kir[-1]["tesis"] == "Tesis atanmamış"
    assert a["kalem"] == 4 and sum(k["kalem"] for k in kir) == 4
    assert a["nakit"]["faturasiz"]["deger"] == 1500000 and a["nakit"]["fatura_farki"]["deger"] == 90010   # boş liste geçti sayılmaz
    for olcu in ("faturasiz", "fatura_farki"):
        firma = a["nakit"][olcu]
        assert sum(k["nakit"][olcu]["deger"] or 0 for k in kir) == pytest.approx(firma["deger"], abs=0.01), olcu
        assert sum(k["nakit"][olcu]["n"] or 0 for k in kir) == firma["n"], olcu
    assert {k["tesis_id"]: k["performans"]["kapanma"]["deger"] for k in kir} == {A1: 10, A2: 25, None: 15}
    assert a["performans"]["kapanma"]["deger"] == 17.5                     # kovaların ne toplamı ne ortalaması
    assert {k["tesis_id"]: k["performans"]["zamaninda"]["deger"] for k in kir} == {A1: 100, A2: 50, None: 0}
    assert a["performans"]["zamaninda"]["deger"] == 50


def test_firma_gostergeleri_kapi_kapali_bos_kirilim_sayilar_birebir(admin_client, db_path):
    _seed(db_path)
    _firma_tohumu(db_path)
    acik = _al(admin_client, GOSTERGE)
    _kapi_kapat(db_path)
    kapali = _al(admin_client, GOSTERGE)
    assert kapali["satirlar"] and all(s["tesis_kirilimi"] == [] for s in kapali["satirlar"])
    assert "tesis_kirilimi_kurali" not in kapali

    def sade(j):
        return {**{k: v for k, v in j.items() if k != "tesis_kirilimi_kurali"},
                "satirlar": [{k: v for k, v in s.items() if k != "tesis_kirilimi"} for s in j["satirlar"]]}
    assert sade(kapali) == sade(acik)


def test_firma_gostergeleri_kisitlida_gorunmeyen_tesis_kirilimda_yok(admin_client, db_path):
    _seed(db_path)
    _firma_tohumu(db_path)
    iz = _kisitli(admin_client, "kisitli_f", [A], tesisler=[A1], tesis_firmalari=[])[0]
    r = iz.get(GOSTERGE)
    assert r.status_code == 200, r.text[:300]
    satir = r.json()["satirlar"]
    assert [s["company_id"] for s in satir] == [A] and satir[0]["kalem"] == 1
    assert [k["tesis_id"] for k in satir[0]["tesis_kirilimi"]] == [A1]
    assert not [i for i in A2_ISARETLERI if i in r.text]


# ─── Nakit, dövizli taahhüt, HHI, kilit kişi, portföy. Tohum `_analiz_tohumu`. ─────────────────────────────────────────
NAKIT, OZET_EK, RISK, PORTFOY = "/api/analiz/nakit", "/api/analiz/ozet-ek", "/api/analiz/risk-turleri", "/api/analiz/portfoy"
DORT = (NAKIT, OZET_EK, RISK, PORTFOY)
KIRILIM_ALANLARI = ("tesis_kirilimi", "tesis_kirilimi_kurali")


def _analiz_tohumu(db_path, doviz=False):
    """Sipariş 1 (A, ted 1, peşin + kart): A1 100 + A2 900000 · 2 (A, ted 2, 30 gün): A2 800000 · 3 (A, ted 1, 30 gün): atanmamış
    700000 · 5 (B, ted 1, 60 gün): B1 600000. Hepsi teslim bekler, tek kategori, talep eden aynı. Varsayılan TRY kur 1;
    `doviz`: 1, 3, 5 USD, 2 EUR, kur 2 (dövizde kur ≤ 1 "kur yok" sayılır, harcamaya girmez)."""
    _geciktir(db_path)
    _yaz(db_path, "INSERT INTO product_categories(id, name, parent_id) VALUES(10, 'Kok1', NULL)")
    _yaz(db_path, "UPDATE products SET category_id = 10")
    _yaz(db_path, "UPDATE purchase_orders SET payment_terms = ?, payment_method = ?, requestor = 'KISI-1' WHERE id = ?",
         ("PEŞİN", "KREDİ KARTI", 1), ("30 GÜN", "HAVALE", 2), ("30 GÜN", "HAVALE", 3), ("60 GÜN", "HAVALE", 5))
    if doviz:
        _yaz(db_path, "UPDATE purchase_orders SET currency = ?, exchange_rate = 2 WHERE id = ?",
             ("USD", 1), ("EUR", 2), ("USD", 3), ("USD", 5))


def _firma_satiri(satirlar, cid):
    return next(s for s in satirlar if s["company_id"] == cid)


def _kovalar(satir):
    return {k["tesis_id"]: k for k in satir["tesis_kirilimi"]}


def _kirilimsiz(x):
    if isinstance(x, dict):
        return {k: _kirilimsiz(v) for k, v in x.items() if k not in KIRILIM_ALANLARI}
    return [_kirilimsiz(v) for v in x] if isinstance(x, list) else x


def _tum_kirilimlar(x):
    if isinstance(x, dict):
        for k, v in x.items():
            if k == "tesis_kirilimi":
                yield from v
            yield from _tum_kirilimlar(v)
    elif isinstance(x, list):
        for v in x:
            yield from _tum_kirilimlar(v)


def _toplam_tutar(kovalar):
    t = Counter()
    for k in kovalar:
        t.update(k["tutarlar"])
    return dict(t)


def test_nakit_pesin_kart_kirilimi_firmaya_toplanir_yuzde_kendi_paydasiyla(admin_client, db_path):
    _seed(db_path)
    _analiz_tohumu(db_path)
    j = _al(admin_client, NAKIT)
    a = _firma_satiri(j["pesin_kart"]["satirlar"], A)
    assert a["harcama_try"] == 2400100 and sum(k["harcama_try"] for k in a["tesis_kirilimi"]) == 2400100
    kova = _kovalar(a)
    assert set(kova) == {A1, A2, None} and kova[None]["tesis"] == "Tesis atanmamış"
    assert a["pesin_pct"] == a["kart_pct"] == pytest.approx(37.5, abs=0.01)
    assert (kova[A1]["pesin_pct"], kova[A2]["pesin_pct"], kova[None]["pesin_pct"]) == (100.0, 52.94, 0.0)
    assert (kova[A1]["kart_pct"], kova[A2]["kart_pct"], kova[None]["kart_pct"]) == (100.0, 52.94, 0.0)
    assert "tesis_kirilimi_kurali" in j["basis"]


def test_nakit_diger_satiri_da_tesis_kirilimi_tasir(admin_client, db_path, monkeypatch):
    from app.routers import analiz_ekranlari as AE
    monkeypatch.setattr(AE, "PESIN_ILK", 1)
    _seed(db_path)
    _analiz_tohumu(db_path)
    d = _al(admin_client, NAKIT)["pesin_kart"]["diger"]
    assert d["firma"] == 1 and d["odeme_gizli_kalem"] == 0
    assert [(k["tesis_id"], k["harcama_try"]) for k in d["tesis_kirilimi"]] == [(B1, 600000)]


def test_nakit_vade_medyani_kovanin_kendi_siparislerinden(admin_client, db_path):
    _seed(db_path)
    _analiz_tohumu(db_path)
    r = next(s for s in _al(admin_client, NAKIT)["vade"]["satirlar"] if s["supplier_id"] == 1)
    a, b = _firma_satiri(r["noktalar"], A), _firma_satiri(r["noktalar"], B_FIRMA)
    assert a["gun"] == 15                        # sipariş 1 (0) ve 3 (30)
    assert {t: (k["gun"], k["siparis"]) for t, k in _kovalar(a).items()} == {A1: (0, 1), A2: (0, 1), None: (30, 1)}
    assert {t: (k["gun"], k["siparis"]) for t, k in _kovalar(b).items()} == {B1: (60, 1)}


def test_maskeli_kalem_harcamada_kalir_payda_pesin_karta_girmez(admin_client, db_path):
    """Kısmi görünümde (sipariş 1'in A2 kalemi görünmez) ödeme alanı maskeli kalem kart ve peşin payını sessizce düşürmez.
    Tutarlar: maskeli 100 · peşin + kart 300 · gerçekten boş ödeme alanlı 200."""
    _seed(db_path)
    _analiz_tohumu(db_path)
    _yaz(db_path, "INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_type, currency, exchange_rate, "
                  "source, payment_terms, payment_method) VALUES(?, ?, ?, 1, '2025-03-01', 'PO001', 'TRY', 1.0, 'SA', ?, ?)",
         (6, "UYD-6", A, "PEŞİN", "KREDİ KARTI"), (7, "UYD-7", A, None, None))
    _yaz(db_path, "INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, tesis_id) "
                  "VALUES(?, 1, 1, 'AD', ?, ?, ?, ?)", (6, 300, 300, 300, A1), (7, 200, 200, 200, A1))
    iz = _kisitli(admin_client, "kisitli_m", [A], tesisler=[A1], tesis_firmalari=[])[0]
    pk = _al(iz, NAKIT)["pesin_kart"]
    a = _firma_satiri(pk["satirlar"], A)
    assert a["harcama_try"] == 600
    assert (a["pesin_pct"], a["kart_pct"], a["odeme_gizli_kalem"]) == (60.0, 60.0, 1)      # maskeli paydada olsa 50,0 çıkardı
    assert (pk["grup_pesin_pct"], pk["grup_kart_pct"], pk["odeme_gizli_kalem"]) == (60.0, 60.0, 1)
    assert pk["vade_okunamayan_kalem"] == 1                                                # yalnız gerçekten boş olan
    assert "1 kalemin ödeme alanı" in pk["kural"]
    k = _kovalar(a)[A1]
    assert (k["harcama_try"], k["pesin_pct"], k["kart_pct"], k["odeme_gizli_kalem"]) == (600, 60.0, 60.0, 1)
    tam = _al(admin_client, NAKIT)["pesin_kart"]                                           # kısıtsızda maske yok, payda = toplam
    assert tam["odeme_gizli_kalem"] == 0 and _firma_satiri(tam["satirlar"], A)["odeme_gizli_kalem"] == 0
    assert "ödeme alanı" not in tam["kural"]
    assert _firma_satiri(tam["satirlar"], A)["pesin_pct"] == round((900100 + 300) / 2400600 * 100, 2)


@pytest.mark.parametrize("yol, al", [(OZET_EK, lambda j: j["dovizli_taahhut"]), (RISK, lambda j: j["turler"]["dovizli_taahhut"])])
def test_dovizli_taahhut_tutarlari_firmaya_toplanir(admin_client, db_path, yol, al):
    _seed(db_path)
    _analiz_tohumu(db_path, doviz=True)
    j = _al(admin_client, yol)
    d = al(j)
    a = _firma_satiri(d["firmalar"], A)
    assert a["tutarlar"] == {"USD": 1600100, "EUR": 800000}
    assert _toplam_tutar(a["tesis_kirilimi"]) == a["tutarlar"]
    kova = _kovalar(a)
    assert kova[A1]["tutarlar"] == {"USD": 100} and kova[A2]["tutarlar"] == {"USD": 900000, "EUR": 800000}
    assert a["siparis"] == 3 and sum(k["siparis"] for k in a["tesis_kirilimi"]) == 4      # sipariş 1 iki tesisinde de sayılır
    assert _toplam_tutar(d["tesis_kirilimi"]) == {p["currency"]: p["tutar"] for p in d["para_birimleri"]}
    assert "tesis_kirilimi_kurali" in j["basis"]


def test_hhi_kovasi_kendi_kalemleriyle_harcama_firmaya_toplanir(admin_client, db_path):
    _seed(db_path)
    _analiz_tohumu(db_path)
    assert admin_client.put("/api/settings/analiz_hhi_yogun_esik", json={"value": "2500"}).status_code == 200
    y = _al(admin_client, RISK)["turler"]["yogunlasma"]
    r = _firma_satiri(y["satirlar"], A)
    assert r["harcama_try"] == 2400100 and sum(k["harcama_try"] for k in r["tesis_kirilimi"]) == 2400100
    assert r["hhi"] == pytest.approx(5556, abs=1)
    kova = _kovalar(r)
    assert set(kova) == {A1, A2, None}
    assert (kova[A1]["hhi"], kova[A1]["tedarikci"]) == (10000, 1) and (kova[None]["hhi"], kova[None]["tedarikci"]) == (10000, 1)
    assert kova[A2]["hhi"] == pytest.approx(5017, abs=1) and kova[A2]["tedarikci"] == 2 and kova[A2]["yogun"] is True
    assert kova[A2]["baskin_tedarikci_id"] == 1 and kova[A2]["baskin_tedarikci"] == "TEDORTAK"


def test_kilit_kisi_payi_kovanin_kendi_paydasiyla(admin_client, db_path):
    _seed(db_path)
    _analiz_tohumu(db_path)
    assert admin_client.put("/api/settings/risk_kilit_kisi_min_siparis", json={"value": "2"}).status_code == 200
    k = _al(admin_client, RISK)["turler"]["kilit_kisi"]["satirlar"]
    r = next(s for s in k if s["company_id"] == A and s["rol"] == "talep_eden")
    assert (r["siparis"], r["bilinen_siparis"]) == (3, 3)
    assert {t: (x["siparis"], x["bilinen_siparis"], x["pay_pct"]) for t, x in _kovalar(r).items()} == {
        A1: (1, 1, 100.0), A2: (2, 2, 100.0), None: (1, 1, 100.0)}


def test_portfoy_ortak_tedarikci_kirilimi_firmaya_ve_tedarikciye_toplanir(admin_client, db_path):
    _seed(db_path)
    _analiz_tohumu(db_path)
    j = _al(admin_client, PORTFOY)
    r = next(s for s in j["ortak"]["satirlar"] if s["supplier_id"] == 1)
    a, b = _firma_satiri(r["firmalar"], A), _firma_satiri(r["firmalar"], B_FIRMA)
    assert a["harcama_try"] == 1600100 and sum(k["harcama_try"] for k in a["tesis_kirilimi"]) == 1600100
    assert {t: k["harcama_try"] for t, k in _kovalar(a).items()} == {A1: 100, A2: 900000, None: 700000}
    assert {t: k["harcama_try"] for t, k in _kovalar(b).items()} == {B1: 600000}
    assert sum(k["harcama_try"] for k in r["tesis_kirilimi"]) == a["harcama_try"] + b["harcama_try"]
    assert "tesis_kirilimi_kurali" in j["basis"]


def test_dort_uc_kapi_kapaliyken_kirilim_bos_sayilar_birebir(admin_client, db_path):
    from app.services.analytics import icgoru as I
    _seed(db_path)
    _analiz_tohumu(db_path, doviz=True)
    assert admin_client.put("/api/settings/risk_kilit_kisi_min_siparis", json={"value": "2"}).status_code == 200
    acik = {u: _al(admin_client, u) for u in DORT}
    assert all(list(_tum_kirilimlar(acik[u])) for u in DORT)                     # boş liste geçti sayılmaz
    _kapi_kapat(db_path)
    I.onbellek_temizle()
    kapali = {u: _al(admin_client, u) for u in DORT}
    for u in DORT:
        assert _kirilimsiz(kapali[u]) == _kirilimsiz(acik[u]), u
        assert not list(_tum_kirilimlar(kapali[u])), u
        assert "tesis_kirilimi_kurali" not in kapali[u]["basis"], u
    a = _firma_satiri(kapali[NAKIT]["pesin_kart"]["satirlar"], A)                 # elle hesap: kırılımdan bağımsız eski sayılar
    assert a["harcama_try"] == 4800200 and a["pesin_pct"] == pytest.approx(37.5, abs=0.01)
    assert _firma_satiri(kapali[OZET_EK]["dovizli_taahhut"]["firmalar"], A)["tutarlar"] == {"USD": 1600100, "EUR": 800000}


def test_dort_uc_kisitli_kullanicida_gorunmeyen_tesis_kirilimda_yok(admin_client, db_path):
    _seed(db_path)
    _analiz_tohumu(db_path, doviz=True)
    iz = _kisitli(admin_client, "kisitli_d", [A, B_FIRMA], tesisler=[A1, B1], tesis_firmalari=[])[0]
    for u in DORT:
        r = iz.get(u)
        assert r.status_code == 200, r.text[:300]
        assert not [i for i in A2_ISARETLERI if i in r.text], u
        assert {k["tesis_id"] for k in _tum_kirilimlar(r.json())} == {A1, B1}, u


def _hucreler(r, atla=0):
    """Sayfa → satırlar; kapak (`atla`) ve üretim saati dışarıda, iki koşu arasında yalnız onlar değişir."""
    import io
    import openpyxl
    assert r.status_code == 200, r.text[:300]
    return {ws.title: [v for v in list(ws.iter_rows(values_only=True))[atla:] if v[0] != "Dışa aktarma zamanı"]
            for ws in openpyxl.load_workbook(io.BytesIO(r.content))}


def _tesis_sutunlari(satirlar):
    """(başlık satırı sırası, Tesis Kodu sütunu) ya da None: iki başlık yan yana olmalı; başka sıra ya da tek başına sütun kırmızı."""
    for i, s in enumerate(satirlar):
        if "Tesis Kodu" in s:
            k = s.index("Tesis Kodu")
            assert s[k + 1] == "Tesis", s
            return i, k
    return None


def _tesissiz(sayfalar):
    """İki tesis sütunu çıkarılmış sayfalar; sondaki boş hücre (sayfa genişliği farkı) atılır."""
    def kirp(s):
        s = list(s)
        while s and s[-1] is None:
            s.pop()
        return tuple(s)
    out = {}
    for ad, satirlar in sayfalar.items():
        yer = _tesis_sutunlari(satirlar)
        out[ad] = [kirp(s if yer is None or i < yer[0] else (*s[:yer[1]], *s[yer[1] + 2:])) for i, s in enumerate(satirlar)]
    return out


def _rapor_tesissiz(j):
    """Hazır rapor yanıtından kapıya bağlı tesis izi (P8): `motor_varyant`, Tesis sütunu ve satır alanı. Kalan birebir olmalı."""
    j = {k: v for k, v in j.items() if k not in ("motor_varyant", "motor_varyant_notu")}
    t = j.get("tablo")
    if t:
        j["tablo"] = {**t, "sutunlar": [c for c in t["sutunlar"] if c["anahtar"] != "tesis"],
                      "satirlar": [{k: v for k, v in s.items() if k != "tesis"} for s in t["satirlar"]]}
    return j


def _rapor_xlsx_tesissiz(sayfalar):
    """Hazır rapor Excel'inden kapıya bağlı tesis izi: Rapor'da Tesis Kodu + Tesis sütunları (formül harfi kayar, satır numarası kalır),
    Dayanak'ta `Sütun · Tesis` satırı, Açıklamalar'da Tesis sütununun kendi satırı (yalnız birebir `Tesis | Tesis`); sondaki
    boş hücre (sayfa genişliği) atılır. Sütun kayması bu yardımcıdan geçemez: kalan hücreler sırayla karşılaştırılır."""
    import re

    def temiz(s, k):
        s = [re.sub(r"^=SUBTOTAL\(109,[A-Z]+(\d+):[A-Z]+(\d+)\)$", r"=SUBTOTAL(109,\1:\2)", v) if isinstance(v, str) else v
             for i, v in enumerate(s) if i not in k]
        while s and s[-1] is None:
            s.pop()
        return tuple(s)
    out = {}
    for ad, satirlar in sayfalar.items():
        k = {i for i, b in enumerate(satirlar[0]) if b in ("Tesis Kodu", "Tesis")} if ad == "Rapor" else set()
        out[ad] = [temiz(s, k) for s in satirlar if s[0] not in ("Sütun · Tesis Kodu", "Sütun · Tesis")
                   and not (ad == "Açıklamalar" and s[:2] == ("Tesis", "Tesis"))]
    return out


def test_excel_ve_hazir_rapor_kapi_acik_ve_kapaliyken_bozulmaz(admin_client, db_path):
    """Bu uçların yanıtını okuyan Excel ve hazır rapor çıktıları: yeni alan sütuna sızmaz, kapı açık/kapalı aynı tablo
    (kapı açıkken yalnız tesis izi fazladır: Tesis sütunu, `motor_varyant`)."""
    from app.services import hazir_raporlar as HR
    from app.services.analytics import icgoru as I
    kaynak = {"nakit", "ozet_ek", "portfoy"}
    raporlar = [r.id for r in HR.RAPORLAR if ({s.kaynak for s in r.sayilar} | ({r.tablo.kaynak} if r.tablo else set())) & kaynak]
    assert raporlar
    exceller = [("/api/export/mali-isler.xlsx", {}), ("/api/export/portfoy.xlsx", {})] + [
        ("/api/export/risk.xlsx", {"sekme": s}) for s in ("yogunlasma", "dovizli_taahhut", "kilit_kisi")]
    _seed(db_path)
    _analiz_tohumu(db_path, doviz=True)
    assert admin_client.put("/api/settings/risk_kilit_kisi_min_siparis", json={"value": "2"}).status_code == 200

    def cek():
        e = [_hucreler(admin_client.get(y, params=q)) for y, q in exceller]
        h = {i: _kirilimsiz(_al(admin_client, f"/api/raporlar/hazir/{i}")) for i in raporlar}
        x = {i: _hucreler(admin_client.get(f"/api/raporlar/hazir/{i}.xlsx")) for i in raporlar}     # Tur 78: kapak yok
        return e, h, x
    acik = cek()
    assert "tesis_kirilimi" not in str(acik) and "odeme_gizli" not in str(acik)
    _kapi_kapat(db_path)
    I.onbellek_temizle()
    kapali = cek()
    # Kapı kapalıyken tesis izi yok; açıkken Excel'de YALNIZ "Tesis Kodu" + "Tesis" farkı (export.TesisHucre.tablo), kalan birebir
    assert not any(_tesis_sutunlari(s) for e in kapali[0] for s in e.values())
    assert any(_tesis_sutunlari(s) for e in acik[0] for s in e.values())     # açık kapı sınandı: sütunlar gerçekten var
    assert [_tesissiz(e) for e in acik[0]] == [_tesissiz(e) for e in kapali[0]]
    assert any("Tesis" in x["Rapor"][0] for x in acik[2].values())             # açık kapı sınandı: Tesis sütunu gerçekten var
    assert not any("Tesis" in x["Rapor"][0] for x in kapali[2].values())
    assert all(j.get("motor_varyant") is None for j in kapali[1].values())
    # hazır raporlar: tesis izi dışında kapı açık/kapalı birebir
    assert {i: _rapor_tesissiz(j) for i, j in kapali[1].items()} == {i: _rapor_tesissiz(j) for i, j in acik[1].items()}
    assert {i: _rapor_xlsx_tesissiz(x) for i, x in kapali[2].items()} == {i: _rapor_xlsx_tesissiz(x) for i, x in acik[2].items()}
