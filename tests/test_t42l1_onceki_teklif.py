"""Tur 42 L1 — ÖNCEKİ TEKLİF REFERANSI + "ek sipariş olası" detektörü (karar 2026-10-07: "bunu kaçırmaman çok önemli").

Senaryo: fazla gelen ürünün kabulü için ek sipariş açılır, talebinde teklif yoktur; aynı kaleme kısa süre önce teklif
girilmiştir → o teklif seti referans alınır (tasarruf / diğer teklif ortalaması / vade) ve aynı tedarikçi önceki talepten
de sipariş almışsa "ek sipariş olası" uyarısı çıkar. Kural TEK yerde: tasarruf.onceki_teklif_seti (teklif_bagi_nedeni).

KAÇIRMAMA: her senaryo uydurma fikstürde (aynı gün, 29 / 30 gün içeride, 31 gün dışarıda, farklı birim, farklı para
birimi, iki önceki talep → en yeni, ek sipariş aynı / farklı tedarikçi, talepsiz RFQ kümesi) + canlı tarama betiğinin
(iç kayıt) mantığı aynı fikstürde BİREBİR (`_betik_say` betiğin döngüsünün kopyası,
yalnız pencere parametreli). Veriler uydurma."""
import sqlite3
from collections import defaultdict
from datetime import date, timedelta

import pytest

from app.services.analytics import icgoru as I

SIP = date(2025, 3, 10)        # tüm güncel siparişlerin dönem tarihi


def _g(n):
    return (SIP - timedelta(days=n)).isoformat()


# (ürün, sipariş tedarikçisi, kalem birimi, kalem para birimi, kalem fiyatı, teklifler, beklenen)
# teklif: (talep no, rfq no, tedarikçi, fiyat, birim, para birimi, gün önce)
# beklenen: ("onceki", seçilen talep/rfq, gün, ek sipariş) · ("yok",) · ("talep",)
SENARYO = {
    "ayni_gun": (1, 1, "AD", "TRY", 100.0, [("T-P1", "R-P1", 2, 90.0, "AD", "TRY", 0), ("T-P1", "R-P1", 3, 95.0, "AD", "TRY", 0)],
                 ("onceki", "T-P1", 0, False)),
    "gun_29": (2, 1, "AD", "TRY", 100.0, [("T-P2", "R-P2", 2, 90.0, "AD", "TRY", 29)], ("onceki", "T-P2", 29, False)),
    "gun_30": (9, 1, "AD", "TRY", 100.0, [("T-P9", "R-P9", 2, 90.0, "AD", "TRY", 30)], ("onceki", "T-P9", 30, False)),
    "gun_31_disarida": (3, 1, "AD", "TRY", 100.0, [("T-P3", "R-P3", 2, 90.0, "AD", "TRY", 31)], ("yok",)),
    "farkli_birim": (4, 1, "AD", "TRY", 100.0, [("T-P4", "R-P4", 2, 90.0, "KG", "TRY", 5)], ("yok",)),
    "farkli_para_birimi": (5, 1, "AD", "TRY", 100.0, [("T-P5", "R-P5", 2, 90.0, "AD", "USD", 5)], ("yok",)),
    "iki_talep_en_yeni": (6, 1, "AD", "TRY", 100.0, [("T-P6A", "R-P6A", 2, 80.0, "AD", "TRY", 18),
                                                    ("T-P6A", "R-P6A", 3, 85.0, "AD", "TRY", 18),
                                                    ("T-P6B", "R-P6B", 2, 90.0, "AD", "TRY", 9),
                                                    ("T-P6B", "R-P6B", 3, 92.0, "AD", "TRY", 9)],
                          ("onceki", "T-P6B", 9, False)),
    "ek_ayni_tedarikci": (7, 1, "AD", "TRY", 100.0, [("T-P7", "R-P7", 1, 100.0, "AD", "TRY", 9),
                                                    ("T-P7", "R-P7", 2, 110.0, "AD", "TRY", 9)],
                          ("onceki", "T-P7", 9, True)),
    "ek_farkli_tedarikci": (8, 1, "AD", "TRY", 100.0, [("T-P8", "R-P8", 2, 90.0, "AD", "TRY", 9),
                                                      ("T-P8", "R-P8", 3, 95.0, "AD", "TRY", 9)],
                            ("onceki", "T-P8", 9, False)),
    "kendi_talebinde_teklif": (10, 1, "AD", "TRY", 100.0, [("T-S10", "R-S10", 2, 90.0, "AD", "TRY", 3)], ("talep",)),
    "talepsiz_rfq_kumesi": (11, 1, "AD", "TRY", 100.0, [(None, "R-11B", 3, 70.0, "AD", "TRY", 5),
                                                       (None, "R-11", 2, 90.0, "AD", "TRY", 5),
                                                       (None, "R-11", 3, 95.0, "AD", "TRY", 5)],
                            ("onceki", "R-11", 5, False)),
}
# Önceki talepten verilmiş siparişler: (sipariş no, tedarikçi, ürün, talep no, gün önce)
ONCEKI_SIPARIS = [("S-70", 1, 7, "T-P7", 8), ("S-80", 2, 8, "T-P8", 8)]


def _kur(db_path, ek_ayar=None):
    from app.database import anahtar_tamamla
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Firma A')")
    c.executemany("INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (?, ?, ?, ?)",
                  [(1, "Alfa Ambalaj", "1001", "T1"), (2, "Beta Plastik", "1002", "T2"), (3, "Gama Kimya", "1003", "T3")])
    oid = 100
    for ad, (urun, ted, birim, pb, fiyat, teklifler, _) in SENARYO.items():
        c.execute("INSERT INTO products(id, code, name, unit) VALUES (?, ?, ?, ?)", (urun, f"U-{urun}", f"Urun {ad}", birim))
        for talep, rfq, qted, qf, qb, qpb, gun in teklifler:
            c.execute("INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, "
                      "unit, currency, quote_date) VALUES (?, ?, ?, 1, ?, ?, 2, ?, ?, ?)",
                      (rfq, talep, qted, urun, qf, qb, qpb, _g(gun)))
        oid += 1
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, "
                  "order_type, currency, exchange_rate, source) VALUES (?, ?, 1, ?, ?, ?, 'PO001', ?, 1.0, 'SA')",
                  (oid, f"S-{urun}", ted, SIP.isoformat(), SIP.isoformat(), pb))
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, currency, "
                  "internal_req_no) VALUES (?, ?, 2, ?, ?, ?, ?, ?)",
                  (oid, urun, birim, fiyat, fiyat * 2, pb, f"T-S{urun}"))
    for no, ted, urun, talep, gun in ONCEKI_SIPARIS:
        oid += 1
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, "
                  "order_type, currency, exchange_rate, source) VALUES (?, ?, 1, ?, ?, ?, 'PO001', 'TRY', 1.0, 'SA')",
                  (oid, no, ted, _g(gun), _g(gun)))
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, currency, "
                  "internal_req_no) VALUES (?, ?, 2, 'AD', 100.0, 200.0, 'TRY', ?)", (oid, urun, talep))
    for k, v in (ek_ayar or {}).items():
        c.execute("INSERT INTO settings(key, value) VALUES (?, ?)", (k, str(v)))
    anahtar_tamamla(c)
    c.commit()
    c.close()
    I.onbellek_temizle()


def _tasarruf():
    from app.database import get_db
    from app.services.analytics.tasarruf import tasarruf
    conn = get_db()
    try:
        return tasarruf(conn, None, None)
    finally:
        conn.close()


def _kalem_urun(db_path):
    c = sqlite3.connect(db_path)
    try:
        return {r[0]: r[1] for r in c.execute("SELECT oi.id, oi.product_id FROM order_items oi JOIN purchase_orders po "
                                              "ON po.id = oi.order_id WHERE po.order_no LIKE 'S-%' AND po.order_no "
                                              "NOT IN ('S-70', 'S-80')")}
    finally:
        c.close()


def _betik_say(db_path, pencere=30):
    """Canlı tarama betiğinin (onceki_teklif_tara.py) karar döngüsü — birebir kopya, yalnız PENCERE parametre ve
    çıktı Excel yerine kalem kimliği kümeleri. Döner: {"onceki": {kalem}, "ek": {kalem}}."""
    import datetime
    c = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    c.row_factory = sqlite3.Row

    def birim(u):
        return (u or "").strip().upper()

    def tarih(s):
        try:
            return datetime.date.fromisoformat((s or "")[:10])
        except ValueError:
            return None
    tek = defaultdict(list)
    for q in c.execute("""SELECT q.id, q.product_id, q.price, q.currency, q.unit, q.quote_date, q.internal_req_key,
                                 q.supplier_id FROM quotes q WHERE q.product_id IS NOT NULL"""):
        tek[q["product_id"]].append(q)
    talep_sip = defaultdict(set)
    for r in c.execute("""SELECT oi.internal_req_key k, po.supplier_id s FROM order_items oi
                          JOIN purchase_orders po ON po.id = oi.order_id WHERE oi.internal_req_key IS NOT NULL"""):
        talep_sip[r["k"]].add(r["s"])
    kal = c.execute("""SELECT oi.id, po.donem_tarihi, oi.product_id, po.supplier_id, oi.unit, oi.currency,
                              oi.internal_req_key FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
                       JOIN products p ON p.id = oi.product_id""").fetchall()
    out = {"onceki": set(), "ek": set()}
    for k in kal:
        st = tarih(k["donem_tarihi"])
        if not st:
            continue
        adaylar = [q for q in tek.get(k["product_id"], []) if birim(q["unit"]) == birim(k["unit"])
                   and (q["currency"] or "") == (k["currency"] or "")]
        talepte = [q for q in adaylar if k["internal_req_key"] and q["internal_req_key"] == k["internal_req_key"]]
        if talepte:
            continue
        once = [q for q in adaylar if tarih(q["quote_date"]) and st - datetime.timedelta(days=pencere) <= tarih(q["quote_date"]) <= st]
        if not once:
            continue
        en_yeni = max(once, key=lambda q: (tarih(q["quote_date"]), q["id"]))
        talep = en_yeni["internal_req_key"]
        ayni_ted = k["supplier_id"] in talep_sip.get(talep, set()) if talep else False
        out["onceki"].add(k["id"])
        if ayni_ted:
            out["ek"].add(k["id"])
    c.close()
    return out


@pytest.fixture
def kur(db_path, client):
    _kur(db_path)
    return db_path


@pytest.mark.parametrize("ad", list(SENARYO))
def test_senaryo(kur, ad):
    """Her senaryo: önceki teklif bağı (yol, seçilen set, gün, ek sipariş) beklendiği gibi; olmayan senaryoda kalem
    önceki teklife BAĞLANMAZ."""
    urun, ted, _, _, fiyat, teklifler, bek = SENARYO[ad]
    t = _tasarruf()
    ku = _kalem_urun(kur)
    kid = next(i for i, p in ku.items() if p == urun)
    onceki = t["kalem_onceki"].get(kid)
    kalem = next((k for k in t["items"] if k["item_id"] == kid), None)
    if bek[0] == "yok":
        assert onceki is None, onceki
        assert kalem is None or kalem["link"] != "onceki"
        return
    if bek[0] == "talep":
        assert onceki is None and kalem is not None and kalem["link"] == "talep"
        return
    _, sec, gun, ek = bek
    assert onceki is not None, (ad, t["kalem_nedeni"].get(kid))
    assert (onceki["talep_no"] or onceki["rfq_no"]) == sec
    assert onceki["gun"] == gun and onceki["tarih"] == _g(gun)
    assert onceki["ek_siparis"] is ek
    assert kalem is not None and kalem["link"] == "onceki"
    setteki = [q for q in teklifler if (q[0] or q[1]) == sec]
    assert kalem["candidate_quotes"] == len(setteki)
    # en yeni talebin seti (eskisi karışmaz); Tur 81-B: kıyas yalnız rakipten, sipariş tedarikçisinin kendi teklifi hariç
    assert kalem["min_quote_price"] == min((q[3] for q in setteki if q[2] != ted), default=None)


def test_ek_siparis_onceki_siparis_no(kur):
    t = _tasarruf()
    ek = [o for o in t["kalem_onceki"].values() if o["ek_siparis"]]
    assert [(o["order_no"], o["onceki_siparis"]) for o in ek] == [("S-7", ["S-70"])]
    assert "Önceki teklif: " in ek[0]["not"] and "talep T-P7" in ek[0]["not"] and "9 gün önce" in ek[0]["not"]


def test_hesap_onceki_sette_kazanan_sirasi(kur):
    """Önceki set tasarruf / diğer teklif ortalamasına girer; kazanan bulma sırası (kimlik → … → teklif vermemiş) aynı."""
    t = _tasarruf()
    ku = {p: i for i, p in _kalem_urun(kur).items()}
    k7 = next(k for k in t["items"] if k["item_id"] == ku[7])
    assert k7["secilen_eslesme"] == "tedarikci" and k7["diger_tedarikci"] == 1 and k7["diger_fiyat"] == 110.0
    k6 = next(k for k in t["items"] if k["item_id"] == ku[6])
    assert k6["secilen_eslesme"] == "teklif_vermemis" and k6["diger_fiyat"] == 91.0      # (90 + 92) / 2 — T-P6A yok
    assert k6["saving"] == 20.0                                                            # (100 − 90) × 2
    bs = t["basis"]
    assert bs["matched_by"]["onceki"] == bs["onceki_teklif"]["hesapli"] == 7
    assert sum(bs["matched_by"].values()) == bs["items_matched"]
    assert bs["onceki_teklif"]["kalem"] == 7 and bs["onceki_teklif"]["ek_siparis"] == 1
    assert bs["onceki_teklif"]["gun"] == 30


def test_betik_ile_birebir(kur):
    """Canlı tarama betiğinin mantığı (30 gün) ile sistemin işaretlediği kalemler BİREBİR (önceki + ek sipariş)."""
    b = _betik_say(kur, 30)
    t = _tasarruf()
    sistem_onceki = set(t["kalem_onceki"])
    sistem_ek = {i for i, o in t["kalem_onceki"].items() if o["ek_siparis"]}
    assert sistem_onceki == b["onceki"] and len(b["onceki"]) == 7
    assert sistem_ek == b["ek"] and len(b["ek"]) == 1


def test_ayar_pencere_degisir(db_path, client):
    """Ayarlar (settings kv `onceki_teklif_gun`): 29 → 30 günlük teklif dışarıda kalır; betik aynı pencereyle birebir."""
    _kur(db_path, {"onceki_teklif_gun": 29})
    t = _tasarruf()
    b = _betik_say(db_path, 29)
    assert set(t["kalem_onceki"]) == b["onceki"] and len(b["onceki"]) == 6
    assert t["basis"]["onceki_teklif"]["gun"] == 29


def test_uyum_sinifi_degismez(kur):
    """Önceki teklif talep bağı DEĞİLDİR: Süreç ve uyum / içgörü teklif sınıfı 'olasi' kalır (B2: teklifli = talep)."""
    from app.database import get_db
    from app.services.analytics.tasarruf import teklif_durumu
    assert teklif_durumu(None, "onceki") == "olasi"
    conn = get_db()
    try:
        tq = I._teklifler(conn, 1)
        ku = {p: i for i, p in _kalem_urun(kur).items()}
        ks = {k["id"]: k for k in I._veri(conn).kalemler}
        assert I.kalem_teklif_durumu(tq, ks[ku[7]]) == "olasi"
        assert I.kalem_teklif_durumu(tq, ks[ku[10]]) == "teklifli"
    finally:
        conn.close()


def test_donem_ozeti_not_ve_dayanak(kur, admin_client):
    r = admin_client.get("/api/quotes/donem-ozeti", params={"n": 50})
    assert r.status_code == 200, r.text
    d = r.json()
    dy = d["dayanak"]
    assert dy["onceki_teklif_kalem"] == 7 and dy["ek_siparis_olasi_kalem"] == 1
    u7 = next(u for u in d["urunler"] if u["product_id"] == 7)
    assert u7["onceki_kalem"] == 1 and u7["ek_siparis_kalem"] == 1
    assert "Önceki teklif: " + _g(9)[8:10] + "." + _g(9)[5:7] + "." + _g(9)[:4] + ", talep T-P7 — 9 gün önce" in u7["neden"]
    assert "Ek sipariş olası: 1 kalem" in u7["neden"] and "S-70" in u7["neden"]
    u3 = next(u for u in d["urunler"] if u["product_id"] == 3)
    assert u3["onceki_kalem"] == 0 and u3["olasi_kalem"] == 1          # 31 gün: pencere (olası) aynen


def test_bulgular_teklifsiz_ek_siparis(kur, admin_client):
    r = admin_client.get("/api/bulgular/")
    assert r.status_code == 200, r.text
    js = r.json()
    items = js["items"] if isinstance(js, dict) else js
    b = next(x for x in items if x["kural"] == "teklifsiz-ek-siparis")
    assert b["hesap"] == "bulgu" and b["sayi"] == 1 and b["tutar_try"] == 200.0
    s = b["kanit"]["satirlar"][0]
    assert s["ad"] == "Urun ek_ayni_tedarikci" and "S-70" in s["deger"] and s["cekmece"]["kind"] == "kalem"
