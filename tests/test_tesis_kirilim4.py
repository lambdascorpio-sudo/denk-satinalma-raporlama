"""Tur 77 P5i: tedarikçi/ürün içgörüsü, kardeş firma, teklif bağı ve yalnız atanmamış kapsam kırılımları.
Tohum uydurma (`_seed`): sipariş 1 karışık (A1 100 + A2 900000), 2 A2 800000 (tedarikçi 2), 3 atanmamış 700000, 5 B1 600000."""
import re
import sqlite3

import pytest

from app.services.kimlik import numara_anahtari
from app.services.tesis import ATANMAMIS_ETIKET, KARISIK_ETIKET
from tests.test_firma_yetki_detektor import A, B
from tests.test_tesis_kirilim2 import _vade_tohumu
from tests.test_tesis_kirilim3 import _al, _kapi_kapat, _kardes_tohumu, _yaz
from tests.test_tesis_yetki_cekirdek import A1, A2, B1, T, _kisitli, _seed

TED1 = "/api/icgoru/tedarikci/1"
TED2 = "/api/icgoru/tedarikci/2"
URUN1 = "/api/icgoru/urun/1"
FIYAT = "/api/analiz/fiyat"
NAKIT = "/api/analiz/nakit"
PAZARLIK = "/api/yonetici/pazarlik/1"
TEKLIF = "/api/quotes/comparisons?page=1&page_size=50"
A3 = 12


def _madde(j, anahtar):
    """Yanıtın neresinde olursa olsun `key` alanı `anahtar` olan ilk satır."""
    if isinstance(j, dict):
        if j.get("key") == anahtar:
            return j
        j = list(j.values())
    if isinstance(j, list):
        for v in j:
            b = _madde(v, anahtar)
            if b is not None:
                return b
    return None


def _duz(m):
    """`_satir` ek alanları `basis` altında taşır; sınama okunsun diye tek düzeye indirilir, `basis` = metin."""
    return {**m, **m["basis"], "basis": m["basis"]["text"]}


def _harcama(istemci, yol=TED1):
    m = _madde(_al(istemci, yol), "harcama")
    assert m is not None and m["value"] is not None, m
    return _duz(m)


def _vade(istemci):
    m = _madde(_al(istemci, TED1), "vade_firma_farki")
    assert m is not None and m["basis"].get("tablo"), m
    return _duz(m)


def _kirilimlar(j):
    """Yanıttaki bütün kırılım elemanları (gezinti: boş liste geçti sayılmasın diye çağıran sayar)."""
    if isinstance(j, dict):
        for k, v in j.items():
            if k in ("tesis_kirilimi", "tesis_paylari") and isinstance(v, list):
                yield from v
            else:
                yield from _kirilimlar(v)
    elif isinstance(j, list):
        for v in j:
            yield from _kirilimlar(v)


def _kk(satirlar):
    return {x["tesis_id"]: x for x in satirlar}


# ─── tedarikçi harcaması ─────────────────────────────────────────────────────────────────────────────

def test_tedarikci_tesis_paylari_toplami_harcamaya_esit(admin_client, db_path):
    _seed(db_path)
    m = _harcama(admin_client)
    assert m["value"] == pytest.approx(100 + 900000 + 700000 + 600000)
    t = _kk(m["tesis_paylari"])
    assert set(t) == {A1, A2, None, B1}
    assert {k: v["harcama_try"] for k, v in t.items()} == {A1: 100, A2: 900000, None: 700000, B1: 600000}
    assert sum(x["harcama_try"] for x in t.values()) == pytest.approx(m["value"])
    assert t[None]["tesis"] == ATANMAMIS_ETIKET and "TESISA2ADI" in t[A2]["tesis"]


def test_tedarikci_firma_satiri_kirilim_toplami_satira_esit(admin_client, db_path):
    _seed(db_path)
    m = _harcama(admin_client)
    f = {x["firma_id"]: x for x in m["firma_paylari"]}
    assert set(f) == {A, B}
    assert f[A]["harcama_try"] == pytest.approx(1600100) and f[B]["harcama_try"] == pytest.approx(600000)
    for x in f.values():
        assert sum(k["harcama_try"] for k in x["tesis_kirilimi"]) == pytest.approx(x["harcama_try"])
    assert set(_kk(f[A]["tesis_kirilimi"])) == {A1, A2, None}
    assert set(_kk(f[B]["tesis_kirilimi"])) == {B1}


def test_tedarikci_pay_kovanin_kendi_paydasiyla(admin_client, db_path):
    """A2'nin paydası tüm A2 harcaması (1700000): tedarikçi 1 %52,94 + tedarikçi 2 %47,06 = %100."""
    _seed(db_path)
    bir, iki = _kk(_harcama(admin_client)["tesis_paylari"]), _kk(_harcama(admin_client, TED2)["tesis_paylari"])
    assert bir[A2]["pay_pct"] == pytest.approx(52.94) and iki[A2]["pay_pct"] == pytest.approx(47.06)
    assert bir[A1]["pay_pct"] == 100 and bir[None]["pay_pct"] == 100 and bir[B1]["pay_pct"] == 100
    firma_a = next(x for x in _harcama(admin_client)["firma_paylari"] if x["firma_id"] == A)
    assert _kk(firma_a["tesis_kirilimi"])[A2]["pay_pct"] == pytest.approx(52.94)


def test_tedarikci_kapi_kapali_kirilim_bos_sayi_ayni(admin_client, db_path):
    _seed(db_path)
    _kapi_kapat(db_path)
    m = _harcama(admin_client)
    assert m["value"] == pytest.approx(2200100)
    assert m["tesis_paylari"] == []
    assert m["firma_paylari"] and all(x["tesis_kirilimi"] == [] for x in m["firma_paylari"])


def test_tedarikci_atanmis_kalem_yoksa_kisitsiz_kirilim_bos(admin_client, db_path):
    _seed(db_path)
    _yaz(db_path, "UPDATE order_items SET tesis_id = NULL")
    m = _harcama(admin_client)
    assert m["tesis_paylari"] == [] and all(x["tesis_kirilimi"] == [] for x in m["firma_paylari"])


def test_tedarikci_kisitli_a1_obur_tesisi_gormez(admin_client, db_path):
    _seed(db_path)
    iz, _u, _p = _kisitli(admin_client, "k4_ted_a1", [A], tesisler=[A1], tesis_firmalari=[])
    r = iz.get(TED1)
    assert r.status_code == 200, r.text[:300]
    assert "TESISA2ADI" not in r.text and "TESISB1ADI" not in r.text
    m = _harcama(iz)
    assert m["value"] == pytest.approx(100)
    assert set(_kk(m["tesis_paylari"])) == {A1} and _kk(m["tesis_paylari"])[A1]["pay_pct"] == 100
    assert [x["firma_id"] for x in m["firma_paylari"]] == [A]
    assert set(_kk(m["firma_paylari"][0]["tesis_kirilimi"])) == {A1}


# ─── vade ────────────────────────────────────────────────────────────────────────────────────────────

def _vade_90(db_path):
    """Sipariş 4 (A, tedarikçi 1): A2'de 90 gün. A2 kovası [30, 90], A1 kovası [30, 30]."""
    _yaz(db_path, "INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
                  "tesis_id) VALUES(4, 1, 1, 'AD', 500, 500, 500, ?)", A2)
    _yaz(db_path, "UPDATE purchase_orders SET payment_terms = '90 gun' WHERE id = 4")
    c = sqlite3.connect(db_path)
    T.basliklari_turet(c, [4])
    c.commit()
    c.close()


def test_vade_kovasi_kendi_medyani_ortalama_yok(admin_client, db_path):
    _seed(db_path)
    _vade_tohumu(db_path)
    _vade_90(db_path)
    m = _vade(admin_client)
    assert m["vade_gizli_siparis"] == 0 and "okunamayan" not in m["basis"]
    s = {x["firma_id"]: x for x in m["tablo"]}
    assert s[A]["vade_medyan"] == 30 and s[A]["siparis"] == 3 and s[B]["vade_medyan"] == 60
    k = _kk(s[A]["tesis_kirilimi"])
    assert set(k) == {A1, A2}                                   # sipariş 3'ün vadesi yok: atanmamış kovası doğmaz
    assert (k[A1]["vade_medyan"], k[A1]["siparis"]) == (30, 2)
    assert (k[A2]["vade_medyan"], k[A2]["siparis"]) == (60, 2)  # karışık sipariş 1 iki kovada: kovalar toplanmaz
    assert all("vade_ortalama" not in x for f in m["tablo"] for x in f["tesis_kirilimi"])


def test_vade_kisitli_maskeli_siparis_etkiye_ve_kovaya_girmez(admin_client, db_path):
    _seed(db_path)
    _vade_tohumu(db_path)
    iz, _u, _p = _kisitli(admin_client, "k4_vade", [A, B], tesisler=[A1, B1], tesis_firmalari=[])
    m = _vade(iz)
    assert m["vade_gizli_siparis"] == 1 and "okunamayan 1 sipariş" in m["basis"]
    gun = int(re.search(r"/ (\d+) gün\)", m["basis"]).group(1))
    assert m["impact_try"] == pytest.approx(1000 / gun * 30, abs=0.01)    # sipariş 1'in A1 100 TL'si yok, sipariş 6'nın 1000'i var
    s = {x["firma_id"]: x for x in m["tablo"]}
    assert _kk(s[A]["tesis_kirilimi"]) == {A1: {"tesis_id": A1, "tesis": _kk(s[A]["tesis_kirilimi"])[A1]["tesis"],
                                                "vade_medyan": 30, "siparis": 1}}


def test_vade_kapi_kapali_kirilim_bos(admin_client, db_path):
    _seed(db_path)
    _vade_tohumu(db_path)
    _kapi_kapat(db_path)
    m = _vade(admin_client)
    assert all(x["tesis_kirilimi"] == [] for x in m["tablo"]) and "tesis kırılımı" not in m["basis"]


def _nakit_nokta(istemci, firma):
    v = _al(istemci, NAKIT)["vade"]
    assert v["satirlar"], v
    return next(n for n in v["satirlar"][0]["noktalar"] if n["company_id"] == firma)


def test_nakit_vade_kirilimi_maskeli_siparis_sayilmaz(admin_client, db_path):
    """`_vade_farki`: A1 kovasında sipariş 1 maskeli, sayılan yalnız sipariş 6. Satır bozulursa siparis 2 olur."""
    _seed(db_path)
    _vade_tohumu(db_path)
    iz, _u, _p = _kisitli(admin_client, "k4_nakit", [A, B], tesisler=[A1, B1], tesis_firmalari=[])
    k = _kk(_nakit_nokta(iz, A)["tesis_kirilimi"])
    assert set(k) == {A1}
    assert (k[A1]["gun"], k[A1]["siparis"]) == (30, 1)


def test_nakit_vade_yalniz_maskeli_siparisli_kova_satir_vermez(admin_client, db_path):
    """Kovadaki tek sipariş maskeli: `icgoru._vade_tesis_kovalari` gibi kova doğmaz; 0 sipariş ya da 0 gün gösterilmez."""
    _seed(db_path)
    _vade_tohumu(db_path)
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO tesisler(id, company_id, tesis_kodu, tesis_anahtari, aciklama) VALUES(?, ?, '03', '03', 'TESISA3ADI')",
              (A3, A))
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_type, currency, "
              "exchange_rate, source, payment_terms) VALUES(8, 'UYD-8', ?, 1, '2025-03-01', 'PO001', 'TRY', 1.0, 'SA', '30 gun')", (A,))
    for tesis, urun in ((A3, 1), (A2, 2)):
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
                  "tesis_id) VALUES(8, ?, 1, 'AD', 50, 50, 50, ?)", (urun, tesis))
    T.basliklari_turet(c, [8])
    c.commit()
    c.close()
    iz, _u, _p = _kisitli(admin_client, "k4_nakit3", [A, B], tesisler=[A1, A3, B1], tesis_firmalari=[])
    k = _kk(_nakit_nokta(iz, A)["tesis_kirilimi"])
    assert A3 not in k
    assert (k[A1]["gun"], k[A1]["siparis"]) == (30, 1)


# ─── ürün firma tablosu ──────────────────────────────────────────────────────────────────────────────

def _urun_tohumu(db_path):
    """Ürün 1: A'da A1 100, A2 120, atanmamış 130; B'de B1 150 (10× şüphesine düşmez)."""
    _yaz(db_path, "UPDATE order_items SET unit_price = 150, amount_excl_tax = 150, amount_incl_tax = 150 WHERE order_id = 5")
    c = sqlite3.connect(db_path)
    for sid, fiyat, tesis in ((4, 120, A2), (3, 130, None)):
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
                  "tesis_id) VALUES(?, 1, 1, 'AD', ?, ?, ?, ?)", (sid, fiyat, fiyat, fiyat, tesis))
    T.basliklari_turet(c, [3, 4])
    c.commit()
    c.close()


def _urun_tablo(istemci):
    m = _madde(_al(istemci, URUN1), "firma_fiyat")
    assert m is not None and m["basis"].get("tablo"), m
    return {x["firma_id"]: x for x in m["basis"]["tablo"]}


def test_urun_firma_tablosu_kovalari_alim_toplami(admin_client, db_path):
    _seed(db_path)
    _urun_tohumu(db_path)
    s = _urun_tablo(admin_client)
    assert s[A]["alim"] == 3 and s[B]["alim"] == 1
    for x in s.values():
        assert sum(k["alim"] for k in x["tesis_kirilimi"]) == x["alim"]
    k = _kk(s[A]["tesis_kirilimi"])
    assert set(k) == {A1, A2, None} and k[None]["tesis"] == ATANMAMIS_ETIKET
    assert (k[A1]["ortalama"], k[A1]["son_fiyat"]) == (100, 100)
    assert (k[A2]["ortalama"], k[A2]["son_fiyat"]) == (120, 120)
    assert (k[None]["ortalama"], k[None]["son_fiyat"]) == (130, 130)
    assert set(_kk(s[B]["tesis_kirilimi"])) == {B1}


def test_urun_firma_tablosu_kapi_kapali_bos(admin_client, db_path):
    _seed(db_path)
    _urun_tohumu(db_path)
    _kapi_kapat(db_path)
    s = _urun_tablo(admin_client)
    assert s[A]["alim"] == 3 and all(x["tesis_kirilimi"] == [] for x in s.values())


def test_urun_firma_tablosu_kisitli_obur_tesis_yok(admin_client, db_path):
    _seed(db_path)
    _urun_tohumu(db_path)
    iz, _u, _p = _kisitli(admin_client, "k4_urun", [A, B], tesisler=[A1, B1], tesis_firmalari=[])
    r = iz.get(URUN1)
    assert r.status_code == 200 and "TESISA2ADI" not in r.text
    s = _urun_tablo(iz)
    assert s[A]["alim"] == 1 and set(_kk(s[A]["tesis_kirilimi"])) == {A1}
    assert set(_kk(s[B]["tesis_kirilimi"])) == {B1}


# ─── kardeş firma ────────────────────────────────────────────────────────────────────────────────────

def _kardes_satiri(istemci, urun):
    k = _al(istemci, FIYAT)["kardes"]
    return next(x for x in k["satirlar"] if x["product_id"] == urun)


def test_kardes_cok_kova_karisik_toplamlar_tutar(admin_client, db_path):
    """Ürün 1: A = A1 100 + A2 40 (ort. 70), B = B1 50. Etki (70-50)*2 = 40; kovalara kalem başına 20, B1'e 0."""
    _seed(db_path)
    _kardes_tohumu(db_path)
    s = _kardes_satiri(admin_client, 1)
    assert s["tesis"] == KARISIK_ETIKET and s["tesis_id"] is None
    k = _kk(s["tesis_kirilimi"])
    assert set(k) == {A1, A2, B1}
    assert sum(x["alim"] for x in k.values()) == 3
    assert s["etki_try"] == pytest.approx(40)
    assert sum(x["etki_try"] for x in k.values()) == pytest.approx(s["etki_try"])
    assert (k[A1]["etki_try"], k[A2]["etki_try"], k[B1]["etki_try"]) == (20, 20, 0)


def test_kardes_tek_kova_atanmamis_satir_tesisi_bos(admin_client, db_path):
    """Ürün 3 iki firmada da tesissiz: tek kova, satırda kimlik ve etiket None; kırılımda atanmamış kovası."""
    _seed(db_path)
    _yaz(db_path, "UPDATE order_items SET unit_price = 20, amount_excl_tax = 20, amount_incl_tax = 20 WHERE order_id = 3")
    _yaz(db_path, "INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
                  "tesis_id) VALUES(5, 3, 1, 'AD', 10, 10, 10, NULL)")
    s = _kardes_satiri(admin_client, 3)
    assert s["tesis_id"] is None and s["tesis"] is None
    assert [(x["tesis_id"], x["tesis"], x["alim"]) for x in s["tesis_kirilimi"]] == [(None, ATANMAMIS_ETIKET, 2)]


def test_kardes_kapi_kapali_kirilim_bos(admin_client, db_path):
    _seed(db_path)
    _kardes_tohumu(db_path)
    _kapi_kapat(db_path)
    s = _kardes_satiri(admin_client, 1)
    assert "tesis_kirilimi" not in s and s["tesis_id"] is None and s["tesis"] is None
    assert s["etki_try"] == pytest.approx(40)


def test_kardes_kisitli_obur_tesis_yok(admin_client, db_path):
    _seed(db_path)
    _kardes_tohumu(db_path)
    iz, _u, _p = _kisitli(admin_client, "k4_kardes", [A, B], tesisler=[A1, B1], tesis_firmalari=[])
    r = iz.get(FIYAT)
    assert r.status_code == 200 and "TESISA2ADI" not in r.text
    assert set(_kk(_kardes_satiri(iz, 1)["tesis_kirilimi"])) == {A1, B1}


def test_pazarlik_kardes_eski_alanlar_korunur(admin_client, db_path):
    _seed(db_path)
    _kardes_tohumu(db_path)
    _yaz(db_path, "UPDATE order_items SET unit_price = 40.123456 WHERE order_id = 6")
    satirlar = _al(admin_client, PAZARLIK)["ekler"]["kardes"]["rows"]
    s = next(x for x in satirlar if x["product_id"] == 1 and x["firma_id"] == A)
    assert {"product_id", "firma_id", "son_fiyat", "tesis_kirilimi"} <= set(s)
    assert _kk(s["tesis_kirilimi"])[A2]["son_fiyat"] == pytest.approx(s["son_fiyat"], abs=0.01)


# ─── teklif bağı ─────────────────────────────────────────────────────────────────────────────────────

def _teklif_tohumu(db_path):
    """T-1: ürün 2, sipariş 1'in (karışık) A2 kalemine bağlı; teklifler A1'de. T-2: ürün 2, sipariş 2'ye bağlı; teklifler A2'de."""
    c = sqlite3.connect(db_path)
    k1, k2 = numara_anahtari("T-1"), numara_anahtari("T-2")
    c.execute("UPDATE order_items SET internal_req_no = 'T-1', internal_req_key = ? WHERE order_id = 1 AND product_id = 2", (k1,))
    c.execute("UPDATE order_items SET internal_req_no = 'T-2', internal_req_key = ? WHERE order_id = 2", (k2,))
    for no, anahtar, ted, fiyat, tesis in (("T-1", k1, 1, 900000, A1), ("T-1", k1, 2, 950000, A1),
                                           ("T-2", k2, 2, 800000, A2), ("T-2", k2, 1, 850000, A2)):
        c.execute("INSERT INTO quotes(rfq_no, internal_req_no, internal_req_key, supplier_id, company_id, product_id, price, "
                  "quantity, unit, currency, quote_date, tesis_id) VALUES(?, ?, ?, ?, ?, 2, ?, 1, 'AD', 'TRY', '2025-02-01', ?)",
                  (f"RFQ-{no}-{ted}", no, anahtar, ted, A, fiyat, tesis))
    c.commit()
    c.close()


def _teklif_gruplari(istemci):
    j = _al(istemci, TEKLIF)
    return {g["internal_req_no"]: g for g in j["data"] if g.get("internal_req_no")}


def test_teklif_karisik_siparisin_gizli_kalemi_yetki_disi(admin_client, db_path):
    _seed(db_path)
    _teklif_tohumu(db_path)
    assert _teklif_gruplari(admin_client)["T-1"]["link_status"] == "linked"   # karşı sınama: kısıtsızda aynı grup bağlı
    iz, _u, _p = _kisitli(admin_client, "k4_teklif", [A], tesisler=[A1], tesis_firmalari=[])
    r = iz.get(TEKLIF)
    assert r.status_code == 200 and "TESISA2ADI" not in r.text and "TESISB1ADI" not in r.text
    g = _teklif_gruplari(iz)
    assert set(g) == {"T-1"}                                                  # T-2 teklifleri A2'de, görünmez
    assert g["T-1"]["link_status"] == "yetki_disi"


def test_teklif_kazanan_siparisinde_tesis_yanitta(admin_client, db_path):
    _seed(db_path)
    _teklif_tohumu(db_path)
    g = _teklif_gruplari(admin_client)
    s1, s2 = g["T-1"]["winner"]["siparisler"], g["T-2"]["winner"]["siparisler"]
    assert [(x["id"], x["tesis"], x["tesis_id"]) for x in s1] == [(1, KARISIK_ETIKET, None)]
    assert [x["id"] for x in s2] == [2] and s2[0]["tesis_id"] == A2 and "TESISA2ADI" in s2[0]["tesis"]


def test_teklif_kapi_kapali_siparis_tesisi_bos(admin_client, db_path):
    _seed(db_path)
    _teklif_tohumu(db_path)
    _kapi_kapat(db_path)
    s = _teklif_gruplari(admin_client)["T-2"]["winner"]["siparisler"]
    assert [x["id"] for x in s] == [2] and s[0].get("tesis") is None


def test_pazarlik_son_teklif_siparisinde_tesis(admin_client, db_path):
    _seed(db_path)
    _teklif_tohumu(db_path)
    son = _al(admin_client, PAZARLIK)["teklifler"]["son"]
    dolu = [s for x in son for s in (x.get("siparisler") or [])]
    assert dolu, son
    assert {(s["id"], s["tesis"]) for s in dolu} == {(1, KARISIK_ETIKET)}


# ─── yalnız atanmamış kapsam (`etiket_sozlugu` atanmamış tek kovası) ─────────────────────────────────

def _yalniz_atanmamis(admin):
    iz, _u, _p = _kisitli(admin, "k4_atanmamis", [A], tesisler=[],
                          tesis_firmalari=[{"company_id": A, "tum": False, "atanmamis": True}])
    return iz


def test_yalniz_atanmamis_firma_kirilimi_toplam_tutar(admin_client, db_path):
    _seed(db_path)
    iz = _yalniz_atanmamis(admin_client)
    m = _harcama(iz)
    assert m["value"] == pytest.approx(700000)
    for satirlar in (m["tesis_paylari"], m["firma_paylari"][0]["tesis_kirilimi"]):
        assert [(x["tesis_id"], x["tesis"], x["harcama_try"], x["pay_pct"]) for x in satirlar] == \
            [(None, ATANMAMIS_ETIKET, 700000, 100)]
    assert m["firma_paylari"][0]["harcama_try"] == pytest.approx(700000)


def test_yalniz_atanmamis_kapi_kapali_kirilim_bos(admin_client, db_path):
    _seed(db_path)
    iz = _yalniz_atanmamis(admin_client)
    _kapi_kapat(db_path)
    m = _harcama(iz)
    assert m["tesis_paylari"] == [] and all(x["tesis_kirilimi"] == [] for x in m["firma_paylari"])


@pytest.mark.parametrize("yol", [TED1, "/api/icgoru/urun/3", FIYAT, NAKIT, TEKLIF, "/api/analytics/risk", "/api/analytics/sankey",
                                 "/api/analytics/payments", "/api/analytics/firm-discipline", "/api/analytics/category-spend",
                                 "/api/analytics/nakliye", "/api/products/3/fiyat-gecmisi"])
def test_yalniz_atanmamis_tuketiciler_patlamaz_yabanci_etiket_yok(admin_client, db_path, yol):
    _seed(db_path)
    iz = _yalniz_atanmamis(admin_client)
    r = iz.get(yol)
    assert r.status_code == 200, (yol, r.status_code, r.text[:300])
    for yabanci in ("TESISA1ADI", "TESISA2ADI", "TESISB1ADI"):
        assert yabanci not in r.text, yol
    assert all(x["tesis_id"] is None and x["tesis"] == ATANMAMIS_ETIKET for x in _kirilimlar(r.json())), yol


def test_yalniz_atanmamis_tuketici_sinamasi_bos_gecmez(admin_client, db_path):
    """Yukarıdaki gezinti boş yanıtta da geçer: en az tedarikçi yanıtı kova taşımalı."""
    _seed(db_path)
    iz = _yalniz_atanmamis(admin_client)
    assert list(_kirilimlar(_al(iz, TED1)))

def _fiyat_liste_tohumu(db_path):
    """Ürün 3: üç temiz alım (10) + A1'de anomali (40) + atanmamış anomali (50) + A2'de şüpheli (5000)."""
    for sid, fiyat, tesis in ((31, 10, A1), (32, 10, A1), (33, 10, A2), (34, 40, A1), (35, 50, None), (36, 5000, A2)):
        _yaz(db_path, "INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_type, currency, "
                      f"exchange_rate, source) VALUES({sid}, 'UYD-{sid}', ?, 1, '2025-05-01', 'PO001', 'TRY', 1.0, 'SA')", A)
        _yaz(db_path, "INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
                      f"tesis_id) VALUES({sid}, 3, 1, 'AD', {fiyat}, {fiyat}, {fiyat}, ?)", tesis)


def test_fiyat_kalem_listesi_dolu_tesis_tasir(admin_client, db_path):
    _seed(db_path)
    _fiyat_liste_tohumu(db_path)
    f = _al(admin_client, FIYAT)
    anomali = {x["order_no"]: x for x in f["anomali"]["liste"]}
    assert anomali["UYD-34"]["tesis_id"] == A1 and "TESISA1ADI" in anomali["UYD-34"]["tesis"]
    assert anomali["UYD-35"]["tesis_id"] is None and anomali["UYD-35"]["tesis"] is None
    suphe = {x["order_no"]: x for x in f["suphe"]["liste"]}
    assert suphe["UYD-36"]["tesis_id"] == A2 and "TESISA2ADI" in suphe["UYD-36"]["tesis"]


def test_fiyat_kalem_listesi_kapi_kapali_etiket_yok(admin_client, db_path):
    _seed(db_path)
    _fiyat_liste_tohumu(db_path)
    _kapi_kapat(db_path)
    f = _al(admin_client, FIYAT)
    assert f["anomali"]["liste"] and f["suphe"]["liste"]
    assert all(x["tesis_id"] is None and x["tesis"] is None for x in f["anomali"]["liste"] + f["suphe"]["liste"])


def test_nakit_vade_kovasi_icgoru_ile_ayni_sayim(admin_client, db_path):
    """Yalnız okunamayan vadeli kova satır vermez; `siparis` iki ekranda aynı (sipariş 3 vadesiz, kovası doğmaz)."""
    _seed(db_path)
    _vade_tohumu(db_path)
    _vade_90(db_path)
    ic = _kk({x["firma_id"]: x for x in _vade(admin_client)["tablo"]}[A]["tesis_kirilimi"])
    k = _kk(_nakit_nokta(admin_client, A)["tesis_kirilimi"])
    assert set(k) == set(ic)
    assert {t: (v["gun"], v["siparis"]) for t, v in k.items()} == {t: (v["vade_medyan"], v["siparis"]) for t, v in ic.items()}
