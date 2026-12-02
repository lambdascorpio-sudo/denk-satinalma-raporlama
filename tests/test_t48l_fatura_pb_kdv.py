"""Tur 48-L — Canias dökümüne iki yeni sütun: fatura para birimi (order_items.invoice_currency, kanonik kod) ve KDV durumu
(order_items.invoice_vat_included 1/0/NULL). İçe aktarma (takma ad, normalleştirme, tanınmayan → NULL + uyarı, eski dosya
sütunsuz), göç (birebir + idempotent + extra'dan geri kazanım), fiyat sınıfı (dökümden PB → tahmin yok; KDV dahil → en yakın
aday oran düşülür; PB boş → eski kural BİREBİR) ve görünürlük (açık siparişler fatura kuyruğu, kalem çekmecesi).
Veriler UYDURMA."""
import itertools
import json
import sqlite3

import pytest

from app.services import importer as IM
from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M
from tests.test_veri_girisi import _Bellek, _oneri


# ─── Takma ad + normalleştirme ─────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("baslik", ["Fatura PB", "Fatura Döviz", "Fatura Para Birimi", "Fatura Döviz Cinsi"])
def test_fatura_pb_basligi_taninir(baslik):
    o = _oneri(["Sipariş No", "Para Birimi", "Birim Fiyat", "Fatura Birim Fiyatı", baslik], "orders")
    assert o[baslik] == "fatura_para_birimi"
    assert o["Para Birimi"] == "currency" and o["Fatura Birim Fiyatı"] == "fatura_birim_fiyati"


@pytest.mark.parametrize("baslik", ["Fatura KDV Durumu", "KDV Dahil mi", "Fatura KDV Dahil"])   # 48-T: yalnız bu üçü
def test_kdv_basligi_taninir_tutar_kdv_dahil_bozulmaz(baslik):
    o = _oneri(["Sipariş No", "Tutar KDV Dahil", "Fatura Birim Fiyatı", baslik], "orders")
    assert o[baslik] == "fatura_kdv_dahil"
    assert o["Tutar KDV Dahil"] == "amount_incl_tax"


def test_normallestiriciler():
    kdv = {"1": 1, "0": 0, "1.0": 1, "0,0": 0, "Evet": 1, "HAYIR": 0, "E": 1, "h": 0, "Dahil": 1, "Hariç": 0,
           "True": 1, "false": 0, 1: 1, 0: 0, 1.0: 1, True: 1, False: 0,
           "belki": None, "2": None, "": None, None: None, 0.5: None,
           # Tur 48-T (SARI-2): dar küme — oran/tutar gibi sayılar ve geniş eş anlamlılar NULL (+ uyarı)
           "20": None, "18": None, "0,2": None, 20: None, 0.2: None, "KDV Dahil": None, "Var": None, "Yok": None}
    assert {k: IM.kdv_dahil_normalle(k) for k in kdv} == kdv
    pb = {"TL": "TL", "TRY": "TL", "try": "TL", "₺": "TL", "USD": "USD", "$": "USD", "Euro": "EUR", "EUR": "EUR",
          "RUB": "RUB", "Uydurma PB": None, "": None, None: None}
    assert {k: IM.fatura_pb_normalle(k) for k in pb} == pb
    # sipariş PB'siyle AYNI tek yardımcı (metrikler.para_birimi)
    assert all(IM.fatura_pb_normalle(v) == M.para_birimi(v) for v in ("TRY", "usd", "€"))


# ─── İçe aktarma ───────────────────────────────────────────────────────────────────────────────────────────────

SH = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Miktar", "Birim Fiyat", "Para Birimi",
      "Fatura Birim Fiyatı", "Fatura PB", "Fatura KDV Dahil"]
SM = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "quantity": 4, "unit_price": 5,
      "currency": 6, "fatura_birim_fiyati": 7, "fatura_para_birimi": 8, "fatura_kdv_dahil": 9}


def _kalemler(db_path):
    c = sqlite3.connect(db_path)
    try:
        return c.execute("SELECT p.name, oi.invoice_currency, oi.invoice_vat_included, oi.extra FROM order_items oi "
                         "JOIN products p ON p.id = oi.product_id ORDER BY oi.id").fetchall()
    finally:
        c.close()


def test_iki_sutun_ice_aktarilir_taninmayan_null_ve_uyari(admin_client, db_path):
    rows = [["FP-1", "Z01", "Uyd Ted", "Uyd Vida", 1, 10.0, "TRY", 12.0, "TRY", "Evet"],
            ["FP-1", "Z01", "Uyd Ted", "Uyd Somun", 1, 10.0, "TRY", 10.0, "$", 0],
            ["FP-1", "Z01", "Uyd Ted", "Uyd Pul", 1, 10.0, "TRY", 10.0, "Uydurma PB", "belki"],
            ["FP-1", "Z01", "Uyd Ted", "Uyd Civata", 1, 10.0, "TRY", 10.0, None, None]]
    j = IM.apply_mapping(_Bellek(SH, rows), "orders", SM)
    r = _kalemler(db_path)
    assert [x[1:3] for x in r] == [("TL", 1), ("USD", 0), (None, None), (None, None)]
    ham = json.loads(r[2][3])
    assert ham["invoice_currency"] == "Uydurma PB" and ham["invoice_vat_included"] == "belki"   # ham değer kaybolmaz
    assert r[3][3] is None or not {"invoice_currency", "invoice_vat_included"} & set(json.loads(r[3][3]))
    # sessiz bozulma YOK: tanınmayan iki değer içe aktarma uyarısında sayılır
    assert j["quality"]["unknown_status"]["fields"] == {"invoice_currency": 1, "invoice_vat_included": 1}


def test_eski_dosya_sutunsuz_calisir_ve_mevcut_degeri_ezmez(admin_client, db_path):
    rows = [["FP-2", "Z01", "Uyd Ted", "Uyd Vida", 1, 10.0, "USD", 12.0, "EUR", "1"]]
    IM.apply_mapping(_Bellek(SH, rows), "orders", SM)
    assert [x[1:3] for x in _kalemler(db_path)] == [("EUR", 1)]
    eski_h, eski_m = SH[:8], {k: v for k, v in SM.items() if v < 8}
    j = IM.apply_mapping(_Bellek(eski_h, [r[:8] for r in rows]), "orders", eski_m)
    assert not j.get("errors"), j
    assert [x[1:3] for x in _kalemler(db_path)] == [("EUR", 1)]            # eşlenmeyen sütun korunur (KALEM_KAYNAK)
    # tamamen yeni sipariş, sütunsuz dosya → NULL (bilinmiyor)
    IM.apply_mapping(_Bellek(eski_h, [["FP-3", "Z01", "Uyd Ted", "Uyd Pul", 1, 5.0, "TRY", 5.0]]), "orders", eski_m)
    assert [x[1:3] for x in _kalemler(db_path)][-1] == (None, None)


# ─── Göç: birebir + idempotent + extra'dan geri kazanım ────────────────────────────────────────────────────────

def test_goc_fatura_pb_kdv_birebir_idempotent_geri_kazanim(db_path):
    from app import database
    database.init_db()
    c = sqlite3.connect(db_path)
    c.execute("ALTER TABLE order_items DROP COLUMN invoice_currency")
    c.execute("ALTER TABLE order_items DROP COLUMN invoice_vat_included")
    c.execute("ALTER TABLE order_items DROP COLUMN invoice_vat_rate")
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'Z01', 'Uyd Firma');
        INSERT INTO suppliers(id, name) VALUES (1, 'Uyd Ted A');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id) VALUES (1, 'UP-1', 1, 1);
        INSERT INTO field_registry(key, label, entity, source) VALUES
            ('fatura_pb', 'Fatura PB', 'order_items', 'serbest'),
            ('kdv_durumu', 'Fatura KDV Durumu', 'order_items', 'serbest'),
            ('kdv_orani', 'Fatura KDV Oranı', 'order_items', 'serbest'), ('kdv', 'KDV', 'order_items', 'serbest'),
            ('proje_x', 'Proje X', 'order_items', 'serbest');
        INSERT INTO settings(key, value) VALUES ('goc_siparis_yukleme', '{"onceki": 1}');
    """)
    ex = [json.dumps({"fatura_pb": "TRY", "kdv_durumu": "Evet", "proje_x": "P1", "kdv_orani": "%20"}, ensure_ascii=False),
          json.dumps({"fatura_pb": "Uydurma", "kdv_durumu": "0", "kdv_orani": "0,2", "kdv": 200}, ensure_ascii=False),
          None]
    for i, e in enumerate(ex, 1):
        c.execute("INSERT INTO order_items(id, order_id, unit_price, quantity, extra) VALUES (?, 1, ?, 1, ?)",
                  (i, 10.0 * i, e))
    c.commit()
    yeni = ("invoice_currency", "invoice_vat_included", "invoice_vat_rate", "extra")

    def satirlar():
        c.row_factory = sqlite3.Row
        out = {r["id"]: {k: r[k] for k in r.keys() if k not in yeni} for r in c.execute("SELECT * FROM order_items")}
        c.row_factory = None
        return out
    once = satirlar()
    sayim = database.goc_fatura_pb_kdv(c)
    c.commit()
    assert satirlar() == once                                                   # birebir
    r = c.execute("SELECT id, invoice_currency, invoice_vat_included, invoice_vat_rate, extra FROM order_items "
                  "ORDER BY id").fetchall()
    assert r[0][:4] == (1, "TL", 1, 20.0) and json.loads(r[0][4]) == {"proje_x": "P1"}
    # tanınmayan extra'da KALDI; KDV TUTARI ('KDV' etiketi) oran sütununa TAŞINMAZ (48-T SARI-2)
    assert r[1][1:4] == (None, 0, None) and json.loads(r[1][4]) == {"fatura_pb": "Uydurma", "kdv_orani": "0,2", "kdv": 200}
    assert r[2] == (3, None, None, None, None)
    beklenen = {"order_items": {"invoice_currency": {"tasinan": 1, "bilinmiyor": 0, "ayristirilamadi": 1},
                                "invoice_vat_included": {"tasinan": 2, "bilinmiyor": 0, "ayristirilamadi": 0},
                                "invoice_vat_rate": {"tasinan": 1, "bilinmiyor": 0, "ayristirilamadi": 1}}}
    assert sayim == beklenen
    assert json.loads(c.execute("SELECT value FROM settings WHERE key='goc_fatura_pb_kdv'").fetchone()[0]) == beklenen
    assert json.loads(c.execute("SELECT value FROM settings WHERE key='goc_siparis_yukleme'").fetchone()[0]) == {"onceki": 1}
    durum = [tuple(x) for x in c.execute("SELECT * FROM order_items ORDER BY id")]
    assert database.goc_fatura_pb_kdv(c) is None                                # idempotent (ikinci koşu)
    database._migrate(c)                                                        # üçüncü: tam göç zinciri
    assert [tuple(x) for x in c.execute("SELECT * FROM order_items ORDER BY id")] == durum
    c.close()


def test_goc_bos_veritabaninda_sutunlar_var_sayim_yok(db_path):
    from app import database
    database.init_db()
    c = sqlite3.connect(db_path)
    try:
        tip = {r[1]: r[2] for r in c.execute("PRAGMA table_info(order_items)")}
        assert tip["invoice_currency"] == "TEXT" and tip["invoice_vat_included"] == "INTEGER"
        assert tip["invoice_vat_rate"] == "REAL"                                # Tur 48-T
        assert c.execute("SELECT 1 FROM settings WHERE key='goc_fatura_pb_kdv'").fetchone() is None
    finally:
        c.close()


# ─── Fiyat sınıfı (SQL ↔ Python birebir; PB boş → eski kural birebir) ─────────────────────────────────────────

def _eski_sinif_sql(po="po", oi="oi"):
    """PB/KDV boşken tahmin kuralının BAĞIMSIZ metni (fatura_ifadesi_sql katmanlarından ayrı yazılmış) — yeni ifadeyle
    birebir aynı sonuç vermeli. Tur 89: eski 0,1–10 bandı (FATURA_SUPHE_KAT) kaldırıldı; aynı yerde artık satır toplamı
    (x = fatura br ÷ karşılaştırılan sipariş br ≈ miktar / gelen / KDV hariç tutar ÷ sipariş br, ±%0,5) ve K bandı
    (1/K–K, K = varsayılan; fikstürde settings boş) var."""
    f, b = f"{oi}.invoice_unit_price", f"{oi}.unit_price"
    r = f"({f} * 1.0 / {b})"
    lo, hi = M.FATURA_FIYAT_BANDI
    kur = M.kalem_kur_sql(po, oi)
    dv = f"({M.yerel_degil_sql(po, oi)} AND {M.kur_gecerli_sql(po, oi)})"
    ref = (f"(CASE WHEN {dv} AND MAX({f} * 1.0 / ({b} * {kur}), ({b} * {kur}) / ({f} * 1.0)) < MAX({r}, {b} / ({f} * 1.0)) "
           f"THEN {b} * {kur} ELSE {b} END)")
    x, p, k = f"({f} * 1.0 / {ref})", M.SATIR_TOPLAMI_PAY, M.FATURA_FARK_BANDI_VARSAYILAN
    q, g, ex = f"{oi}.quantity", f"{oi}.received_qty", f"{oi}.amount_excl_tax"
    st = (f"COALESCE({q} > 1 AND (ABS({x} - {q}) <= {p!r} * {q} OR ({g} > 0 AND ABS({x} - {g}) <= {p!r} * {g}) "
          f"OR ({ex} > 0 AND ABS({x} - {ex} * 1.0 / {b}) <= {p!r} * {ex} / {b})), 0)")
    return (f"(CASE WHEN NOT (COALESCE({f} > 0, 0) AND COALESCE({b} > 0, 0)) THEN NULL "
            f"WHEN {r} BETWEEN {lo!r} AND {hi!r} THEN 'ayni' "
            # Tur 90-B: fatura günü kuru yok (fikstürde fatura tarihi boş) → kalem kuruyla oran ±tolerans (varsayılan %3;
            # settings boş) içi 'tl', dışı 'kur_farki' (kur farkı olabilir)
            f"WHEN {dv} AND {r} / {kur} BETWEEN {lo!r} AND {hi!r} THEN (CASE WHEN ABS({r} / {kur} - 1) <= "
            f"{M.FATURA_KUR_TOL_VARSAYILAN!r} / 100.0 + 1e-9 THEN 'tl' ELSE 'kur_farki' END) "
            f"WHEN {st} THEN 'supheli' "
            f"WHEN {r} BETWEEN {1.0 / k!r} AND {k!r} THEN 'normal' ELSE 'supheli' END)")


def _eski_fark_sql(po="po", oi="oi"):
    c = _eski_sinif_sql(po, oi)
    # Tur 90-B (KAPI): 'tl' + fatura günü kuru yok → fark 0 × gelen (tolerans içi; eski: kalem kuruyla fark);
    # 'kur_farki' → NULL (toplama girmez)
    return (f"(CASE {c} WHEN 'tl' THEN 0.0 * {oi}.received_qty "
            f"WHEN 'ayni' THEN ({oi}.invoice_unit_price - {oi}.unit_price) * {oi}.received_qty "
            f"WHEN 'normal' THEN ({oi}.invoice_unit_price - {oi}.unit_price) * {oi}.received_qty END)")


@pytest.fixture
def bos_db(db_path):
    from app import database
    database.init_db()
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    c.executescript("INSERT INTO companies(id, code, name) VALUES (1, 'Z01', 'Uyd');"
                    "INSERT INTO suppliers(id, name) VALUES (1, 'Uyd Ted');"
                    "INSERT INTO products(id, code, name) VALUES (1, 'P1', 'Uyd Urun');")
    yield c
    c.close()


def _ekle(c, sira, pb, kur, b, f, fp=None, v=None, gelen=10.0, vr=None, ex=None, ic=None, kt=None, extra=None):
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, currency, exchange_rate) "
              "VALUES (?, ?, 1, 1, ?, ?)", (sira, f"S-{sira}", pb, kur))
    if extra is None and kt is not None:
        extra = json.dumps({"kdv": kt})
    c.execute("INSERT INTO order_items(id, order_id, product_id, quantity, received_qty, unit_price, currency, "
              "exchange_rate, invoice_unit_price, invoice_currency, invoice_vat_included, invoice_vat_rate, "
              "amount_excl_tax, amount_incl_tax, extra) VALUES (?, ?, 1, 10, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
              (sira, sira, gelen, b, pb, kur, f, fp, v, vr, ex, ic, extra))


def _oku(c):
    sec = (f"oi.id, {M.fatura_fiyat_sinifi_sql()} AS c, {M.fatura_br_kalem_pb_sql()} AS fbr, "
           f"{M.fatura_kdv_orani_sql()} AS o, {M.fatura_pb_sql()} AS fpb, {M.fiyat_farki_sql()} AS fark, "
           f"{M.kdv_metni_sql()} AS kdv, {M.para_birimi_sql()} AS cur, {M.spend_sql('1.0')} AS kur, "
           f"{M.fatura_kdv_durumu_sql()} AS kd, {M.kdv_tutari_sql()} AS kdv_tutari, oi.invoice_vat_rate, "
           f"oi.amount_excl_tax, oi.amount_incl_tax, "
           f"oi.invoice_unit_price, oi.unit_price, oi.invoice_currency, oi.invoice_vat_included, oi.received_qty, "
           f"{_eski_sinif_sql()} AS eski_c, {_eski_fark_sql()} AS eski_fark")
    return {r["id"]: dict(r) for r in c.execute(f"SELECT {sec} FROM order_items oi "
                                                 "JOIN purchase_orders po ON po.id = oi.order_id ORDER BY oi.id")}


def _py(r):
    return {"c": M.fatura_fiyat_sinifi(r), "o": M.fatura_kdv_orani(r), "fbr": M.fatura_br_kalem_pb(r),
            "fpb": M.fatura_para_birimi(r), "kdv": M.kdv_metni(r), "kd": M.fatura_kdv_durumu(r)}


def _sapma(r, esik_pct=1.0):
    return abs(r["fbr"] - r["unit_price"]) - r["unit_price"] * esik_pct / 100.0 > 1e-9 * r["unit_price"]


def test_sinif_ornekleri(bos_db):
    c = bos_db
    _ekle(c, 1, "USD", 30.0, 2.0, 60.3, fp="TL")                 # TL fatura + USD sipariş, kurla tutuyor
    _ekle(c, 2, "TRY", 1.0, 10.0, 12.0, fp="TL", v=1, vr=20.0)   # KDV dahil, dökümde oran %20 → net 10
    _ekle(c, 3, "TRY", 1.0, 10.0, 11.5, fp="TL", v=1, vr=20.0)   # KDV dahil %20 ama gerçek fark → sapma
    _ekle(c, 4, "TRY", 1.0, 10.0, 11.0, fp="TL", v=1, ex=100.0, kt=10)        # KDV tutarından %10
    _ekle(c, 5, "TRY", 1.0, 10.0, 10.1, fp="TL", v=1, ex=100.0, ic=101.0)     # standart alanlardan %1
    _ekle(c, 6, "USD", 30.0, 2.0, 2.0, fp="EUR")                 # EUR fatura + USD sipariş → kur yok (şüpheli değil)
    _ekle(c, 7, "USD", None, 2.0, 60.0, fp="TL")                 # TL fatura + kursuz USD → kur yok
    _ekle(c, 8, "TRY", 1.0, 100.0, 3.4, fp="USD")                # USD fatura + TL sipariş → kur yok
    _ekle(c, 9, "USD", 30.0, 2.0, 72.0, fp="TL", v=1, vr=20)     # TL fatura KDV dahil %20, USD sipariş kurla
    _ekle(c, 10, "USD", 30.0, 2.0, 72.0, v=1, ex=20.0, kt=4.0)   # PB boş + KDV dahil (tutardan %20): tahmin 'tl' 
    _ekle(c, 11, "USD", 30.0, 2.0, 2.6, fp="USD")                # aynı PB, bant dışı → normal (tahmin yapılmaz)
    _ekle(c, 12, "USD", 30.0, 2.0, 60.0, fp="USD")               # aynı PB, r=30 → şüpheli (TL tahmini YAPILMAZ)
    _ekle(c, 13, "USD", 30.0, 2.0, 60.0)                         # PB boş → eski tahmin 'tl'
    _ekle(c, 14, "TRY", 1.0, 10.0, 12.0, fp="TL", v=0)           # KDV hariç → aynen (%20 fark sapmadır)
    _ekle(c, 15, "TRY", 1.0, 10.0, 12.0, fp="TL", v=1)           # 48-T: oran yok → kdv_belirsiz (tahmin YOK)
    _ekle(c, 16, "TRY", 1.0, 10.0, 12.0, fp="TL", v=1, ex=100.0, kt=16.7)     # %16,7 → kdv_tutarsiz
    _ekle(c, 17, "TRY", 1.0, 10.0, 12.0, v=1, vr=18.5)           # dökümdeki oran doğrudan (aday değil)
    _ekle(c, 18, "TRY", 1.0, 10.0, 12.0, v=1, ex=100.0, kt=20.5)  # ±0,5 puan sınırı içinde → %20
    _ekle(c, 19, "TRY", 1.0, 10.0, 12.0, v=1, ex=100.0, kt=20.6)  # sınır dışı → tutarsız
    _ekle(c, 20, "TRY", 1.0, 10.0, 12.0, v=1, ex=100.0, kt=0)     # KDV tutarı 0 → %0 geçerli oran (KAPI: muaf/ihracat) → arındırma yok, fark sayılır
    _ekle(c, 21, "TRY", 1.0, 10.0, 12.0, v=1, ex=100.0, extra=json.dumps({"kdv": "20"}))   # metin tutar sayılmaz
    _ekle(c, 22, "USD", 30.0, 2.0, 2.0, fp="EUR", v=1)           # kur yok önce gelir (KDV sınıfı değil)
    c.commit()
    s = _oku(c)
    assert s[1]["c"] == "tl" and not _sapma(s[1]) and s[1]["fpb"] == "TL"
    # Tur 90-B (KAPI): fatura günü kuru yok, oran kurla 1,005 — ±%3 içi → 'tl' ama fiyat farkı 0 (o küçük fark da kur
    # farkı olabilir; eski: (60,3 ÷ 30 − 2) × 10 = 0,1)
    assert s[1]["fark"] == pytest.approx(0.0, abs=1e-12) and M.kur_toleransi_ici(s[1])
    assert (s[2]["c"], s[2]["o"], s[2]["kdv"]) == ("ayni", 20, "Dahil (%20 düşüldü)") and not _sapma(s[2])
    assert s[2]["fark"] == pytest.approx(0.0, abs=1e-9)
    assert (s[3]["o"], round(s[3]["fbr"], 4)) == (20, round(11.5 / 1.2, 4)) and _sapma(s[3])
    assert s[3]["fark"] == pytest.approx((11.5 / 1.2 - 10.0) * 10)
    assert (s[4]["o"], s[5]["o"]) == (10, 1) and not _sapma(s[4]) and not _sapma(s[5])
    for i in (6, 7, 8):
        assert (s[i]["c"], s[i]["fbr"], s[i]["fark"], s[i]["o"]) == ("kur_yok", None, None, None), i
    assert (s[6]["fpb"], s[8]["fpb"]) == ("EUR", "USD")
    assert (s[9]["c"], s[9]["o"]) == ("tl", 20) and not _sapma(s[9])
    assert (s[10]["c"], s[10]["o"], s[10]["fpb"]) == ("tl", 20, "TL") and not _sapma(s[10])
    assert s[11]["c"] == "normal" and s[12]["c"] == "supheli" and s[13]["c"] == "tl"
    assert (s[14]["c"], s[14]["o"], s[14]["kdv"]) == ("ayni", None, "Hariç") and _sapma(s[14])
    assert (s[15]["c"], s[15]["fbr"], s[15]["fark"], s[15]["o"], s[15]["kdv"], s[15]["kd"]) == \
        ("kdv_belirsiz", None, None, None, "Dahil (oran yok)", "belirsiz")
    assert (s[16]["c"], s[16]["fark"], s[16]["kdv"]) == ("kdv_tutarsiz", None, "Dahil (oran tutarsız)")
    assert (s[17]["o"], s[17]["kdv"]) == (18.5, "Dahil (%18,5 düşüldü)") and s[17]["fbr"] == pytest.approx(12.0 / 1.185)
    assert (s[18]["c"], s[18]["o"], s[19]["c"], s[20]["c"], s[21]["c"]) == \
        ("ayni", 20, "kdv_tutarsiz", "ayni", "kdv_belirsiz")
    assert (s[22]["c"], s[22]["kd"]) == ("kur_yok", "belirsiz")
    for i, r in s.items():                                                      # SQL ↔ Python birebir
        p = _py(r)
        assert p["c"] == r["c"] and p["o"] == r["o"] and p["fpb"] == r["fpb"] and p["kdv"] == r["kdv"], (i, p, r)
        assert p["kd"] == r["kd"], (i, p, r)
        assert (p["fbr"] is None and r["fbr"] is None) or p["fbr"] == pytest.approx(r["fbr"], rel=1e-12), i


def test_pb_bos_kdv_bos_eski_kural_birebir_izgara(bos_db):
    """PB ve KDV boşken yeni ifade 48-L öncesi metinle AYNI sınıf ve AYNI fark (kayan noktada bit bit); KDV 0 da aynı."""
    c = bos_db
    fiyatlar = (None, 0.0, 0.05, 0.5, 0.79, 0.8, 1.0, 1.25, 1.26, 9.0, 10.5, 24.0, 30.0, 37.5, 380.0)
    sira = 0
    for (pb, kur), b, f, v in itertools.product((("TRY", 1.0), ("USD", 30.0), ("EUR", 0.9), ("USD", None), ("TL", 35.0)),
                                               (None, 1.0, 2.0), fiyatlar, (None, 0)):
        sira += 1
        _ekle(c, sira, pb, kur, b, f if f is None or b is None else f * b, v=v)
    c.commit()
    s = _oku(c)
    assert len(s) == sira
    for i, r in s.items():
        assert r["c"] == r["eski_c"], (i, r)
        assert r["fark"] == r["eski_fark"], (i, r)
        assert M.fatura_fiyat_sinifi(r) == r["c"], (i, r)


def test_supheli_ve_kur_yok_sayaclari(bos_db):
    c = bos_db
    _ekle(c, 1, "USD", 30.0, 2.0, 2.0, fp="EUR")
    _ekle(c, 2, "TRY", 1.0, 1.0, 50.0)
    c.commit()
    n_ky = c.execute(f"SELECT COUNT(*) FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                     f"WHERE {M.FATURA_KUR_YOK_SQL}").fetchone()[0]
    n_sp = c.execute(f"SELECT COUNT(*) FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                     f"WHERE {M.SUPHELI_FIYAT_SQL}").fetchone()[0]
    assert (n_ky, n_sp) == (1, 1)                                               # kur yok ŞÜPHELİ sayılmaz


# ─── Görünürlük: açık siparişler fatura kuyruğu + kalem çekmecesi ───────────────────────────────────────────────

TOHUM = """
INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Firma A');
INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (1, 'Ted Bir', '1001', 'T1');
INSERT INTO products(id, code, name, unit) VALUES (1, 'P-1', 'Urun Bir', 'AD');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, currency, exchange_rate) VALUES
    (1, 'S-1', 1, 1, '2025-06-01', 'TRY', 1.0), (2, 'S-2', 1, 1, '2025-06-01', 'TRY', 1.0),
    (3, 'S-3', 1, 1, '2025-06-01', 'USD', 30.0), (4, 'S-4', 1, 1, '2025-06-01', 'USD', 30.0),
    (5, 'S-5', 1, 1, '2025-06-01', 'TRY', 1.0), (6, 'S-6', 1, 1, '2025-06-01', 'TRY', 1.0),
    (7, 'S-7', 1, 1, '2025-06-01', 'TRY', 1.0);
INSERT INTO order_items(id, order_id, product_id, quantity, received_qty, unit, unit_price, amount_excl_tax,
    delivery_status, invoice_status, stock_entry_date, invoice_unit_price, invoice_currency, invoice_vat_included, extra)
    VALUES
    (1, 1, 1, 10, 10, 'AD', 10.0, 100.0, 'OK', 'OK', '2025-06-05', 12.0, 'TL', 1, '{"kdv": 20}'),
    (2, 2, 1, 10, 10, 'AD', 10.0, 100.0, 'OK', 'OK', '2025-06-05', 11.5, 'TL', 1, '{"kdv": 20}'),
    (3, 3, 1, 10, 10, 'AD', 2.0, 20.0, 'OK', 'OK', '2025-06-05', 60.3, 'TL', NULL, NULL),
    (4, 4, 1, 10, 10, 'AD', 2.0, 20.0, 'OK', 'OK', '2025-06-05', 2.0, 'EUR', NULL, NULL),
    (5, 5, 1, 10, 10, 'AD', 10.0, 100.0, 'OK', 'OK', '2025-06-05', 12.0, NULL, 0, NULL),
    (6, 6, 1, 10, 10, 'AD', 10.0, 100.0, 'OK', 'OK', '2025-06-05', 11.99, 'TL', 1, NULL),
    (7, 7, 1, 10, 10, 'AD', 10.0, 100.0, 'OK', 'OK', '2025-06-05', 12.0, 'TL', 1, '{"kdv": 16.7}');
"""
# 1: KDV tutarından %20 → net 10, tutuyor · 2: KDV tutarından %20, net 9,58 → sapma · 6: gerçek +%9 artış, gerçek KDV %10
# ama oran dökümde YOK → kdv_belirsiz (eski kural %20 seçip −%0,08 "uyum" gösterirdi) · 7: KDV tutarından %16,7 → tutarsız


@pytest.fixture
def k(admin_client, db_path):
    b = sqlite3.connect(db_path)
    b.executescript(TOHUM)
    b.commit()
    b.close()
    I.onbellek_temizle()
    return admin_client


def test_fatura_kuyrugu_pb_kdv_sutunlari(k):
    r = k.get("/api/acik-siparisler/liste", params={"kuyruk": "fatura", "alt": "fiyat", "limit": 50})
    assert r.status_code == 200, r.text
    satir = {x["item_id"]: x for x in r.json()["satirlar"]}
    j = r.json()
    satir = {x["item_id"]: x for x in j["satirlar"]}
    # 1: KDV %20 düşülünce tutuyor · 3: TL fatura kurla tutuyor · 4: kur yok · 6/7: KDV doğrulanamaz — GÖRÜNÜR satır
    assert set(satir) == {2, 5, 6, 7}
    assert (satir[2]["fatura_pb"], satir[2]["fatura_pb_dokumden"], satir[2]["kdv_dahil"], satir[2]["kdv_orani"]) == \
        ("TL", 1, 1, 20)
    assert (satir[5]["fatura_pb"], satir[5]["fatura_pb_dokumden"], satir[5]["kdv_dahil"]) == ("TL", 0, 0)
    # Tur 48-T: +%9 artış %20'ye YUTULMAZ — sınıf kdv_belirsiz, tutar yok, ipucunda üç aday
    assert (satir[6]["fiyat_sinifi"], satir[6]["tutar_try"], satir[6]["kdv_orani"], satir[6]["kdv_durumu"]) == \
        ("kdv_belirsiz", None, None, "belirsiz")
    assert satir[6]["kdv_ipucu"] == ("KDV dahil fatura, oran dökümde yok — fark doğrulanamadı; adaylar: "
                                     "%20 → −%0,08, %10 → +%9,00, %1 → +%18,71, %0 → +%19,90")
    assert (satir[7]["fiyat_sinifi"], satir[7]["tutar_try"]) == ("kdv_tutarsiz", None)
    assert "%16,7" in satir[7]["kdv_ipucu"] and "adaylar: %20 →" in satir[7]["kdv_ipucu"]
    # liste: KDV satırları ayrı sayılır, "tutarı bilinmeyen"e ve plan şeridine karışmaz
    assert (j["toplam"], j["kdv_belirsiz"], j["kdv_tutarsiz"], j["tutar_yok"]) == (4, 1, 1, 0)
    assert sum(a["kalem"] for a in j["plan"]["aylik"]) == 2
    assert (j["dayanak"]["kdv_belirsiz"], j["dayanak"]["kdv_tutarsiz"], j["dayanak"]["fatura_kur_yok"]) == (1, 1, 1)
    o = k.get("/api/acik-siparisler/").json()
    fy = o["kuyruklar"]["fatura"]["alt"]["fiyat"]
    # özet sapma sayısı YALNIZ 2 ve 5 — KDV doğrulanamayan sapma da uyum da sayılmaz, AYRI sayılır
    assert (fy["sayi"], fy["fatura_kur_yok"], fy["kdv_belirsiz"], fy["kdv_tutarsiz"]) == (2, 1, 1, 1)
    # Süzgeç: KDV sütunu 'Dahil' / 'Hariç' değerleriyle (kuyruk hesap sütunu)
    r = k.get("/api/acik-siparisler/liste", params={"kuyruk": "fatura", "alt": "fiyat", "tf": "kuyruk_kdv:in:Dahil"})
    assert r.status_code == 200, r.text
    assert {x["item_id"] for x in r.json()["satirlar"]} == {2, 6, 7}


def _excel(k, **p):
    from io import BytesIO
    from openpyxl import load_workbook
    r = k.get("/api/acik-siparisler/excel", params={"kuyruk": "fatura", "alt": "fiyat", **p})
    assert r.status_code == 200, r.text
    satirlar = list(load_workbook(BytesIO(r.content))["Fatura sapmaları"].iter_rows(values_only=True))
    return list(satirlar[0]), [dict(zip(satirlar[0], row)) for row in satirlar[1:]]


def test_fatura_kuyrugu_excel_pb_kdv(k):
    bas, _ = _excel(k)                                   # varsayılan: KDV ekrandaki yerinde, Fatura PB gizli
    assert bas.index("KDV") == bas.index("Fark TL") + 1 and "Fatura PB" not in bas
    bas, veri = _excel(k, sutunlar="order_no,kuyruk_tutar,kuyruk_kdv,kuyruk_fatura_pb")
    assert bas.index("Fatura PB") > bas.index("KDV")
    assert {(x["Fatura PB"], x["KDV"]) for x in veri if x.get("Fatura PB")} == {
        ("TL", "Dahil (%20 düşüldü)"), ("TL (tahmin)", "Hariç"), ("TL", "Dahil (oran yok)"), ("TL", "Dahil (oran tutarsız)")}


def test_kalem_cekmecesi_pb_kdv(k):
    r = k.get("/api/orders/1")
    assert r.status_code == 200, r.text
    i = r.json()["items"][0]
    assert (i["fatura_para_birimi"], i["fatura_pb_dokumden"], i["fatura_kdv_dahil"], i["fatura_kdv_orani"],
            i["fatura_kdv_metni"]) == ("TL", True, 1, 20, "Dahil (%20 düşüldü)")
    assert i["fatura_br_net"] == pytest.approx(10.0)
    i = k.get("/api/orders/5").json()["items"][0]
    assert (i["fatura_pb_dokumden"], i["fatura_kdv_metni"], i["fatura_br_net"]) == (False, "Hariç", None)
    i = k.get("/api/orders/6").json()["items"][0]                                   # Tur 48-T: oran yok
    assert (i["fatura_fiyat_sinifi"], i["fatura_kdv_orani"], i["fatura_kdv_durumu"], i["fatura_kdv_metni"],
            i["fatura_br_net"]) == ("kdv_belirsiz", None, "belirsiz", "Dahil (oran yok)", None)
    assert i["fatura_kdv_ipucu"].endswith("adaylar: %20 → −%0,08, %10 → +%9,00, %1 → +%18,71, %0 → +%19,90")


# ─── Tur 48-T (DOGRULAMA-48L SARI-1 / SARI-2) ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("baslik", ["Fatura KDV", "KDV Durumu", "KDV", "Fatura KDV Oranı"])
def test_kdv_tutar_ve_oran_basligi_kdv_durumuna_eslenmez(baslik):
    o = _oneri(["Sipariş No", "Fatura Birim Fiyatı", baslik], "orders")
    assert o.get(baslik) != "fatura_kdv_dahil"
    _m, supheli = IM.suggest_mapping_detay(["Sipariş No", "Fatura Birim Fiyatı", baslik], "orders")
    assert "fatura_kdv_dahil" not in supheli                                    # kısmi öneri de yok


@pytest.mark.parametrize("baslik", ["Fatura KDV Oranı", "Fatura KDV Oran", "Invoice VAT Rate"])
def test_fatura_kdv_orani_basligi_taninir(baslik):
    assert _oneri(["Sipariş No", "Fatura KDV Dahil", baslik], "orders")[baslik] == "fatura_kdv_orani"


def test_kdv_orani_normallestirici():
    beklenen = {"20": 20.0, "%20": 20.0, "20 %": 20.0, "18,5": 18.5, 10: 10.0, 1: 1.0, "0": 0.0, 100: 100.0,
                "0,2": None, 0.2: None, "101": None, "-1": None, "yirmi": None, "": None, None: None}
    assert {k: IM.kdv_orani_normalle(k) for k in beklenen} == beklenen
    assert IM.kdv_orani_normalle(True) is None                           # bool oran değildir


SH2 = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Miktar", "Birim Fiyat", "Para Birimi",
       "Fatura Birim Fiyatı", "Fatura KDV Dahil", "Fatura KDV Oranı", "KDV Hariç Tutar", "Tutar KDV Dahil"]
SM2 = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "quantity": 4, "unit_price": 5,
       "currency": 6, "fatura_birim_fiyati": 7, "fatura_kdv_dahil": 8, "fatura_kdv_orani": 9, "amount_excl_tax": 10,
       "amount_incl_tax": 11}


def test_ice_aktarma_kdv_orani_ve_dogrulanamaz_uyarisi(admin_client, db_path):
    rows = [["FK-1", "Z01", "Uyd Ted", "Uyd A", 1, 10.0, "TRY", 11.0, "Evet", "%10", 10.0, None],   # oran dökümden
            ["FK-1", "Z01", "Uyd Ted", "Uyd B", 1, 10.0, "TRY", 12.0, "1", None, 10.0, 12.0],      # tutarlardan %20
            ["FK-1", "Z01", "Uyd Ted", "Uyd C", 1, 10.0, "TRY", 12.0, "Evet", None, 10.0, None],   # oran/tutar yok
            ["FK-1", "Z01", "Uyd Ted", "Uyd D", 1, 10.0, "TRY", 12.0, "20", None, 10.0, None],     # "20" KDV durumu değil
            ["FK-1", "Z01", "Uyd Ted", "Uyd E", 1, 10.0, "TRY", 12.0, 1, "0,2", 10.0, None]]       # oran belirsiz
    j = IM.apply_mapping(_Bellek(SH2, rows), "orders", SM2)
    c = sqlite3.connect(db_path)
    try:
        r = c.execute("SELECT p.name, oi.invoice_vat_included, oi.invoice_vat_rate, oi.extra FROM order_items oi "
                      "JOIN products p ON p.id = oi.product_id ORDER BY oi.id").fetchall()
    finally:
        c.close()
    assert [x[1:3] for x in r] == [(1, 10.0), (1, None), (1, None), (None, None), (1, None)]
    assert json.loads(r[3][3])["invoice_vat_included"] == "20" and json.loads(r[4][3])["invoice_vat_rate"] == "0,2"
    q = j["quality"]
    assert q["unknown_status"]["fields"] == {"invoice_vat_included": 1, "invoice_vat_rate": 1}   # NULL + uyarı
    # tek uyarı kategorisi: KDV dahil ama oran/tutar yok (C ve E) — B'de tutarlar var, A'da oran var
    assert q["kdv_orani_yok"]["fields"] == {"invoice_vat_included": 2}


def test_dokuz_artis_oran_yoksa_yutulmaz_oran_varsa_sapma(bos_db):
    """DOGRULAMA-48L SARI-1 tablosu: sipariş br 100, gerçek +%9 artış, gerçek KDV %10 → fatura br 119,9. Eski kural %20'yi
    seçip −%0,08 (eşik altı → gizli) gösteriyordu. Şimdi: oran yoksa kdv_belirsiz (toplama girmez, ayrı); KDV tutarı ya da
    döküm oranı varsa %10 düşülür → +%9 sapma görünür."""
    c = bos_db
    f = 100 * 1.09 * 1.10
    _ekle(c, 1, "TRY", 1.0, 100.0, f, fp="TL", v=1)                                   # oran yok
    _ekle(c, 2, "TRY", 1.0, 100.0, f, fp="TL", v=1, ex=1000.0, kt=100.0)               # KDV tutarı %10
    _ekle(c, 3, "TRY", 1.0, 100.0, f, fp="TL", v=1, vr=10.0)                           # döküm oranı %10
    _ekle(c, 4, "TRY", 1.0, 100.0, 100 * 0.876 * 1.20, fp="TL", v=1)                   # −%12,4 / %20: işaret dönmez
    c.commit()
    s = _oku(c)
    assert (s[1]["c"], s[1]["fark"], s[4]["c"]) == ("kdv_belirsiz", None, "kdv_belirsiz")
    for i in (2, 3):
        assert (s[i]["c"], s[i]["o"]) == ("normal", 10) or (s[i]["c"], s[i]["o"]) == ("ayni", 10), i
        assert _sapma(s[i]) and s[i]["fbr"] == pytest.approx(109.0)
        assert s[i]["fark"] == pytest.approx(9.0 * 10)
    n_b = c.execute(f"SELECT COUNT(*) FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                    f"WHERE {M.FATURA_KDV_BELIRSIZ_SQL}").fetchone()[0]
    assert n_b == 2
    # icgoru: ayrı sayılır, sapma da uyum da değil
    ks = [dict(r, quantity=10.0, delivery_status="OK", invoice_status="OK", line_status=None, closed_date=None,
               stock_entry_date="2025-01-01") for r in s.values()]
    bf = I._birim_fiyat_ozeti(ks, 1.0)
    assert (bf["karsilastirilan"], bf["farkli"], bf["kdv_belirsiz"], bf["kdv_tutarsiz"]) == (2, 2, 2, 0)


def test_v1_izgara_sql_python_birebir(bos_db):
    """KDV dahil (v=1) her oran kaynağı bileşiminde SQL ↔ Python aynı sınıf / oran / durum / metin / net br."""
    c = bos_db
    sira = 0
    kaynaklar = ((None, None, None, None), (20.0, None, None, None), (18.5, None, None, None), (0.0, None, None, None),
                 (None, 100.0, 120.0, None), (None, 100.0, 110.4, None), (None, 100.0, 110.6, None),
                 (None, 100.0, None, 1), (None, 100.0, None, 20.5), (None, 100.0, None, 0), (None, 0.0, None, 20),
                 (None, None, None, 20), (None, 100.0, 90.0, None), (None, 100.0, None, -20))
    for (pb, kur, fp), b, f, (vr, ex, ic, kt) in itertools.product(
            (("TRY", 1.0, None), ("TRY", 1.0, "TL"), ("USD", 30.0, None), ("USD", 30.0, "TL"), ("USD", None, "TL"),
             ("USD", 30.0, "EUR")), (None, 2.0), (None, 0.0, 2.2, 2.4, 72.0, 30.0), kaynaklar):
        sira += 1
        _ekle(c, sira, pb, kur, b, f, fp=fp, v=1, vr=vr, ex=ex, ic=ic, kt=kt)
    c.commit()
    s = _oku(c)
    assert len(s) == sira
    for i, r in s.items():
        p = _py(r)
        assert (p["c"], p["o"], p["kd"], p["kdv"]) == (r["c"], r["o"], r["kd"], r["kdv"]), (i, p, r)
        # fpb: sınıf yokken (fiyat boş) Python kalem PB'si, SQL NULL döner — 48-L'den kalan fark, kapsam dışı (RAPOR-48T)
        assert r["c"] is None or p["fpb"] == r["fpb"], (i, p, r)
        assert (p["fbr"] is None and r["fbr"] is None) or p["fbr"] == pytest.approx(r["fbr"], rel=1e-12), (i, p, r)
        assert r["c"] not in M.FATURA_KDV_SINIFLARI or (r["fbr"], r["fark"]) == (None, None), (i, r)


def test_goc_iki_sutunlu_ara_surumden_ucuncuyu_tamamlar_ve_iki_kez_kosar(db_path):
    """48-L'nin iki sütunlu göçü koşmuş bir kopya: üçüncü sütun (invoice_vat_rate) eklenir, mevcut iki sütun DOKUNULMAZ;
    ikinci koşu None (idempotent)."""
    from app import database
    database.init_db()
    c = sqlite3.connect(db_path)
    c.execute("ALTER TABLE order_items DROP COLUMN invoice_vat_rate")
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'Z01', 'Uyd Firma');
        INSERT INTO suppliers(id, name) VALUES (1, 'Uyd Ted A');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id) VALUES (1, 'UP-1', 1, 1);
        INSERT INTO order_items(id, order_id, unit_price, quantity, invoice_currency, invoice_vat_included)
            VALUES (1, 1, 10.0, 1, 'USD', 1);
    """)
    c.commit()
    assert database.goc_fatura_pb_kdv(c) == {}                     # sütun eklendi, geri kazanılacak etiket yok
    c.commit()
    assert c.execute("SELECT invoice_currency, invoice_vat_included, invoice_vat_rate FROM order_items").fetchone() == \
        ("USD", 1, None)
    assert database.goc_fatura_pb_kdv(c) is None
    assert database.goc_fatura_pb_kdv(c) is None
    c.close()
