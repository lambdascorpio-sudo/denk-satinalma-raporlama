"""Tur 81 (karar 2026-11-05): peş peşe alımda tasarruf önceki siparişin teklif setinden hesaplanır (uydurma veri).
Yeni yol yalnız normal akışı kıyas üretmeyen kalemde çalışır; talep bağı sayılmaz, ayrı sayılır; yetkisiz satır referans olamaz."""
import io
import json
import sqlite3
from datetime import date, timedelta

import pytest

from app.services.analytics import donem_ozeti as DO
from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M
from app.services.analytics import tasarruf as T
from app.services.analytics import uyum as U
from tests.test_hazir_raporlar import VERI, _kul
from tests.test_tesis_yetki_detektor import _tesis_ver

SIP = date(2026, 10, 28)
Q = {"bas": (SIP - timedelta(days=2)).isoformat(), "bit": SIP.isoformat(), "n": 50}
# Adlar birbirine benzemez: ad benzerliği kolu kazanan üretemesin. 1 ile 7 aynı VKN (9 hane = baştaki sıfırı düşmüş), kalanı geçersiz.
TEDARIKCI = [(1, "Alfa Ambalaj", "0123456007", "T1"), (2, "Beta Plastik", "1002", "T2"), (3, "Gama Kimya", "1003", "T3"),
             (4, "Delta Metal", "1004", "T4"), (5, "Epsilon Boya", "1005", "T5"), (6, "Zeta Kablo", "1006", "T6"),
             (7, "Omega Lojistik", "123456007", "T7")]
PES ="Peş peşe alım · önceki sipariş {}, aynı fiyat"
PES_HESAP = PES + " · {} teklif setiyle hesaplandı ({} teklif)"
T_A, T_B = 501, 502


def _g(n, sip=SIP):
    return (sip - timedelta(days=n)).isoformat()


def _t(n, sip=SIP):
    return (sip - timedelta(days=n)).strftime("%d.%m.%Y")


def _set(talep, gun, fiyatlar, firma=1, birim="AD", pb="TRY"):
    """fiyatlar: {tedarikçi: fiyat} → teklif satırları (firma, talep, tedarikçi, fiyat, birim, para birimi, gün önce)."""
    return [(firma, talep, t, f, birim, pb, gun) for t, f in fiyatlar.items()]


def _o(gun, talep, fiyat=100.0, ted=1, birim="AD", pb="TRY", durum=None, firma=1):
    """Önceki sipariş kalemi."""
    return (firma, ted, fiyat, birim, pb, gun, durum, talep)


def _s(talep, fiyat, teklifler, gecmis, ted=1, pb="TRY", kur=1.0):
    return {"talep": talep, "fiyat": fiyat, "teklifler": teklifler, "gecmis": gecmis, "ted": ted, "pb": pb, "kur": kur}


ALTILI = {1: 100.0, 2: 110.0, 3: 120.0, 4: 130.0, 5: 140.0, 6: 150.0}    # diğer ortalama 130
UCLU = {1: 100.0, 2: 120.0, 3: 140.0}                                     # diğer ortalama 130
SENARYO = {
    "ALTI": _s("T-A", 100.0, _set("T-A1", 35, ALTILI), [_o(35, "T-A1")]),
    "ESIK": _s("T-E", 100.0, _set("T-E1", 35, UCLU), [_o(35, "T-E1", fiyat=100.4)]),
    "TEK": _s("T-TEK", 100.0, _set("T-TEK", 3, {1: 100.0}) + _set("T-TEK1", 40, UCLU), [_o(40, "T-TEK1")]),
    "TF": _s("T-TF", 100.0, _set("T-TF1", 38, UCLU), [_o(35, "T-TF1")]),
    # negatifler: set var, peş peşe tanımı tutmuyor
    "FF": _s("T-FF", 100.0, _set("T-FFE", 35, UCLU), [_o(35, "T-FFE", fiyat=101.0)]),
    "FT": _s("T-FT", 100.0, _set("T-FTE", 35, UCLU), [_o(35, "T-FTE", ted=2)]),
    "FB": _s("T-FB", 100.0, _set("T-FBE", 35, UCLU), [_o(35, "T-FBE", birim="KG")]),
    "FP": _s("T-FP", 100.0, _set("T-FPE", 35, UCLU), [_o(35, "T-FPE", pb="USD")]),
    "IP": _s("T-IP", 100.0, _set("T-IPE", 35, UCLU), [_o(35, "T-IPE", durum="iptal")]),
    # tek tedarikçili set
    "TS": _s("T-TS", 100.0, _set("T-TSE", 35, {1: 100.0}), [_o(35, "T-TSE")]),
    "TSO": _s("T-TO", 100.0, _set("T-TOE", 35, {1: 100.0}) + _set("T-TOY", 50, UCLU), [_o(35, "T-TOE")]),
    # normal akış kıyas üretiyor: KT ile KT0 yalnız önceki siparişle ayrılır
    "KT": _s("T-KT", 100.0, _set("T-KT", 3, {1: 100.0, 2: 110.0}) + _set("T-KTE", 35, UCLU), [_o(35, "T-KTE")]),
    "KT0": _s("T-KT0", 100.0, _set("T-KT0", 3, {1: 100.0, 2: 110.0}) + _set("T-KT0E", 35, UCLU), []),
    "KO": _s("T-KO", 100.0, _set("T-KOE", 10, {1: 100.0, 2: 110.0}) + _set("T-KOY", 35, UCLU), [_o(8, "T-KOE")]),
    # önceki siparişin talebinde teklif yok: sipariş tarihine kadar en yeni ÇOK tedarikçili set (sonraki ve tekli atlanır)
    "PN": _s("T-PN", 100.0, _set("T-PNE", 50, UCLU) + _set("T-PNY", 40, {1: 100.0}) + _set("T-PNS", 33, {1: 100.0, 2: 500.0}),
             [_o(35, "T-PNP")]),
    "PD": _s("T-PD", 100.0, _set("T-PDE", 400, UCLU), [_o(35, "T-PDP")]),
    # ürün satırında iki kalem: biri hesaplanır, öteki kıyassız kalır
    "MK": _s("T-MK", 100.0, _set("T-MK1", 35, UCLU), [_o(35, "T-MK1"), _o(1, "T-MK2", fiyat=200.0, ted=3)]),
    # seçilen en ucuz değil: tasarruf fırsatı da dolar. (110 − 100) × 2 = 20; ort. (125 − 110) × 2 = 30
    "UC": _s("T-UC", 110.0, _set("T-UC1", 35, {1: 100.0, 2: 110.0, 3: 150.0}), [_o(35, "T-UC1", fiyat=110.0, ted=2)], ted=2),
    # set başka firmada
    "YF": _s("T-YF", 100.0, _set("T-YF2", 35, UCLU, firma=2), [_o(35, "T-YFP")]),
    # 10× şüphesi süzgeçten SONRA sayılır: 5000 dışarıda; X10'da yalnız kalemin tedarikçisi kalır, X10U'da bir başkası da
    "X10": _s("T-X10", 100.0, _set("T-X10E", 35, {1: 100.0, 2: 5000.0}), [_o(35, "T-X10E")]),
    "X10U": _s("T-X10U", 100.0, _set("T-X10UE", 35, {1: 100.0, 2: 120.0, 3: 5000.0}), [_o(35, "T-X10UE")]),
    # kalemin tedarikçisi sette yok: önceki siparişin talep seti (YT) ve pencere seti (YP)
    "YT": _s("T-YT", 100.0, _set("T-YTE", 35, {2: 110.0, 3: 120.0}), [_o(35, "T-YTE")]),
    "YP": _s("T-YP", 100.0, _set("T-YPE", 50, {2: 110.0, 3: 120.0}), [_o(35, "T-YPP")]),
    # VKN: kalem ve önceki sipariş ayrı kayıtta aynı vergi no (VK); VKN ikizi "diğer" sayılmaz, 90'lık teklifi setten çıkar (VI)
    "VK": _s("T-VK", 100.0, _set("T-VKE", 35, UCLU), [_o(35, "T-VKE")], ted=7),
    "VI": _s("T-VI", 100.0, _set("T-VIE", 35, {1: 100.0, 7: 90.0, 2: 120.0}), [_o(35, "T-VIE")]),
    # 10 günlük tek teklif önceki teklif yolunu açar ama kıyas üretmez; hesap peş peşe setinden, sayım çift olmamalı
    "OP": _s("T-OP", 100.0, _set("T-OPY", 10, {1: 100.0}) + _set("T-OPE", 35, UCLU), [_o(35, "T-OPE")]),
    # döviz: ortalama 13; (13 − 10) × 2 = 6 USD; 6 × 30 = 180 TL
    "DV": _s("T-DV", 10.0, _set("T-DVE", 35, {1: 10.0, 2: 12.0, 3: 14.0}, pb="USD"), [_o(35, "T-DVE", fiyat=10.0, pb="USD")],
             pb="USD", kur=30.0),
    # set tarihi [kalem − 365, kalem] dışında: pencere yoluna da düşülmez (ikisinde de pencerede uygun başka set var)
    "PS": _s("T-PS", 100.0, _set("T-PSE", 400, UCLU) + _set("T-PSY", 250, UCLU), [_o(200, "T-PSE")]),
    "SK": _s("T-SK", 100.0, _set("T-SKE", -3, UCLU) + _set("T-SKY", 50, UCLU), [_o(35, "T-SKE")]),
    # eş birim: teklif ADET, kalem AD
    "EB": _s("T-EB", 100.0, _set("T-EBE", 35, UCLU, birim="ADET"), [_o(35, "T-EBE")]),
}


def _kur(db_path, kodlar, sip=SIP):
    from app.database import anahtar_tamamla
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Firma A')")
    c.execute("INSERT INTO companies(id, code, name) VALUES (2, 'B01', 'Firma B')")
    c.executemany("INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (?, ?, ?, ?)", TEDARIKCI)
    oid = 1000
    for pid, kod in enumerate(kodlar, 100):
        s = SENARYO[kod]
        c.execute("INSERT INTO products(id, code, name, unit) VALUES (?, ?, ?, 'AD')", (pid, kod, f"Urun {kod}"))
        for firma, qt, ted, qf, qb, qpb, gun in s["teklifler"]:
            c.execute("INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, "
                      "unit, currency, quote_date, odeme_kosulu) VALUES (?, ?, ?, ?, ?, ?, 2, ?, ?, ?, '60 GÜN')",
                      (f"R-{qt}", qt, ted, firma, pid, qf, qb, qpb, _g(gun, sip)))
        satirlar = [(1, s["ted"], s["fiyat"], "AD", s["pb"], 0, None, s["talep"])] + s["gecmis"]
        for i, (firma, ted, sf, sb, spb, gun, durum, st) in enumerate(satirlar):
            oid += 1
            c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, "
                      "order_type, currency, exchange_rate, source, payment_terms) "
                      "VALUES (?, ?, ?, ?, ?, ?, 'PO001', ?, ?, 'SA', '30 GÜN')",
                      (oid, f"S-{kod}-{i}", firma, ted, _g(gun, sip), _g(gun, sip), spb, s["kur"]))
            c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, currency, "
                      "exchange_rate, internal_req_no, line_status) VALUES (?, ?, 2, ?, ?, ?, ?, ?, ?, ?)",
                      (oid, pid, sb, sf, sf * 2, spb, s["kur"], st, durum))
    anahtar_tamamla(c)
    c.commit()
    c.close()
    I.onbellek_temizle()


def _oz(cl, **p):
    r = cl.get("/api/quotes/donem-ozeti", params={**Q, **p})
    assert r.status_code == 200, r.text
    return r.json()


def _u(oz, kod):
    return next(u for u in oz["urunler"] if u["product_code"] == kod)


def _savings(cl, **p):
    r = cl.get("/api/quotes/savings", params={"bas": Q["bas"], "bit": Q["bit"], **p})
    assert r.status_code == 200, r.text
    return r.json()


def _kalemler():
    from app.database import get_db
    conn = get_db()
    try:
        return T.tasarruf(conn, aralik=(Q["bas"], Q["bit"]))["items"]
    finally:
        conn.close()


@pytest.fixture
def kur(admin_client, db_path):
    def _f(*kodlar, sip=SIP):
        _kur(db_path, kodlar, sip)
        return admin_client
    return _f


def test_alti_teklifli_set_otuz_bes_gun_sonra_ayni_fiyat(kur):
    oz = _oz(kur("ALTI"))
    u = _u(oz, "ALTI")
    assert u["teklifli_birim_fiyat"] == 100.0 and u["diger_fiyat"] == 130.0        # Bizim, Diğer
    assert u["ort_tasarruf_try"] == 60.0 and u["ort_tasarruf"] == 60.0             # (130 − 100) × 2
    assert u["kiyas_vade"] == 30 and u["teklif_vade"] == 60
    assert u["teklifli_kalem"] == 1 and u["tasarruf_kalem"] == 1 and u["pes_pese_kalem"] == 1
    assert PES_HESAP.format(_t(35), _t(35), 6) in u["neden"]
    assert DO.DIGER_YOK not in u["neden"] and not any(t[1] in u["neden"] for t in TEDARIKCI)
    d = oz["dayanak"]
    assert d["pes_pese_hesapli_kalem"] == 1 and d["pes_pese_notu"] == T.PES_PESE_KURALI
    assert d["onceki_durum_notu"] == "1 peş peşe alım önceki sipariş teklif setiyle hesaplandı, tasarrufa girer"
    # ayrı sayılır: talep bağı, önceki teklif ya da olası sayılmaz
    assert d["teklif_kesin_kalem"] == 0 and d["onceki_teklif_kalem"] == 0 and d["olasi_bag_kalem"] == 0
    assert d["onceki_durum_kalem"] == 0 and d["diger_teklifli_kalem"] == 1


def test_surec_uyum_ve_icgoru_sinifi(kur):
    """Talep bağı olmayan peş peşe kalem olasıdır; kendi talebinde tek teklifi olan kalem gerçek talep bağıyla teklifli kalır
    (KAPI hükmü: içgörü peş peşe cümlesini yine kurar). İkisi de teklifsiz değildir."""
    from app.database import get_db
    kur("ALTI", "TEK")
    conn = get_db()
    try:
        tq = I._teklifler(conn, 1)
        kod = {r["id"]: r["code"] for r in conn.execute("SELECT id, code FROM products")}
        bugun = {kod[k["product_id"]]: k for k in I._veri(conn).kalemler if k["donem_tarihi"][:10] == SIP.isoformat()}
        assert {a: I.kalem_teklif_durumu(tq, k) for a, k in bugun.items()} == {"ALTI": "olasi", "TEK": "teklifli"}
        assert tq.bag(bugun["ALTI"])[2] == "pes_pese" and tq.bag(bugun["TEK"])[2] == "talep"
        assert tq.bl.bag(tq._kd(bugun["ALTI"]))[2] != "pes_pese"       # normal bağ değişmez: peş peşe ayrı karardır
        # dört kalem: iki bugünkü + iki önceki siparişin kendi talebi (teklifli)
        _, _, kapsama = U.teklif_durumlu_kalemler(conn, None, None)
        assert (kapsama["n"], kapsama["total"], kapsama["teklifsiz"], kapsama["olasi"]) == (3, 4, 0, 1)
        bant = U.uyum(conn)["bantlar"]["toplam"]
        # ALTI siparişi 100 × 2: olası; teklifsiz payına girmez
        assert bant["teklifsiz_try"] == 0 and bant["olasi_try"] == 200.0 and bant["olasi_siparis"] == 1
    finally:
        conn.close()
    assert T.teklif_durumu("window_only") == "olasi" and T.teklif_durumu(None, "pes_pese") == "olasi"


def test_urun_listesi_sinif_sayaclari(kur):
    """Her üründe bir bugünkü + bir önceki sipariş kalemi. OP: önceki teklif yolu açılsa da peş peşe kazanır, "önceki" sayılmaz."""
    cl = kur("ALTI", "OP", "TEK")
    d = cl.get("/api/products/", params={"page_size": 100}).json()
    s = {x["product_id"]: x for x in d["data"]}
    for pid in (100, 101):
        x = s[pid]
        assert (x["teklif_kalem"], x["teklif_onceki_kalem"], x["teklif_olasi_kalem"], x["teklif_teklifsiz_kalem"]) == (1, 0, 1, 0)
        assert x["teklif_alma_orani"] == 50.0
    x = s[102]
    assert (x["teklif_kalem"], x["teklif_onceki_kalem"], x["teklif_olasi_kalem"], x["teklif_teklifsiz_kalem"]) == (2, 0, 0, 0)
    assert x["teklif_alma_orani"] == 100.0


def _icgoru(kod):
    """(kalem satırı, sipariş satırı): teklif anahtarlı içgörü, bugünkü kalemin."""
    from app.database import get_db
    conn = get_db()
    try:
        i, o = conn.execute("SELECT oi.id, oi.order_id FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                            "WHERE po.order_no = ?", (f"S-{kod}-0",)).fetchone()
        teklif = lambda r: next(x for x in r["items"] if x["key"] == "teklif")     # noqa: E731
        return teklif(I.kalem(conn, i)), teklif(I.siparis(conn, o))
    finally:
        conn.close()


@pytest.mark.parametrize("kod,siparis,set_gun,adet", [("ALTI", 35, 35, 6), ("TEK", 40, 40, 3), ("UC", 35, 35, 3)])
def test_icgoru_metni_not_ile_ayni(kur, kod, siparis, set_gun, adet):
    """Kalem ve sipariş içgörüsü Not'un cümlesini kurar; "teklifsiz / 1 teklif / teklif alındı" denmez."""
    kur(kod)
    bek = PES_HESAP.format(_t(siparis), _t(set_gun), adet) + ", tasarrufa girer. "
    kalem, siparis_satiri = _icgoru(kod)
    for x in (kalem, siparis_satiri):
        assert x["status"] == "hesaplandi" and x["sentence"].startswith(bek), x["sentence"]
        for yasak in ("Teklif alınmadı", "teklifsiz", "tasarrufa girmez", "1 teklif içinde", "teklif alındı"):
            assert yasak not in x["sentence"], x["sentence"]
    assert kalem["basis"]["bag"] == "pes_pese" and "(talep bağı değil)" in kalem["basis"]["text"]
    assert f"{adet} teklif kıyaslandı ({adet} tedarikçi)" in siparis_satiri["sentence"]
    if kod == "UC":          # seçilen en ucuz değil: dikkat tonu ve 2. sıra yine peş peşe cümlesiyle başlar
        assert kalem["tone"] == siparis_satiri["tone"] == "dikkat"
        assert "2. sıra seçildi" in kalem["sentence"] and "en ucuz teklif seçilmedi" in siparis_satiri["sentence"]
    else:
        assert f"{adet} teklif içinde en ucuz fiyattan alındı." in kalem["sentence"]


def test_urun_teklif_gecmisi_set_onceki_referans(kur):
    """Peş peşe seti önceki teklif referansıdır. T-PNY: önceki siparişin KENDİ önceki teklif yolu (Tur 42, 5 gün önce);
    T-PNS önceki siparişten sonra ve bugünkü kalemin 30 gününden eski: hiçbir kalemde kullanılmadı, bağlanamadı."""
    from app.database import get_db
    kur("PN")
    conn = get_db()
    try:
        g = T.urun_teklif_gecmisi(conn, 100)
    finally:
        conn.close()
    durum = {}
    for x in g["data"]:
        durum.setdefault(x["talep_no"], set()).add(x["durum"])
    assert durum == {"T-PNE": {"onceki_referans"}, "T-PNY": {"onceki_referans"}, "T-PNS": {"baglanamadi"}}
    assert next(x for x in g["data"] if x["talep_no"] == "T-PNE")["durum_adi"] == "Önceki teklif referansı"
    assert g["basis"]["sayac"]["onceki_referans"] == 4 and g["basis"]["sayac"]["baglanamadi"] == 2


def test_esik_icindeki_fiyat_da_ayni_sayilir(kur):
    u = _u(_oz(kur("ESIK")), "ESIK")
    assert u["diger_fiyat"] == 130.0 and PES_HESAP.format(_t(35), _t(35), 3) in u["neden"]


def test_kendi_talebinde_tek_teklifli_kalem_de_hesaplanir(kur):
    oz = _oz(kur("TEK"))
    u = _u(oz, "TEK")
    assert u["diger_fiyat"] == 130.0 and u["ort_tasarruf_try"] == 60.0
    assert PES_HESAP.format(_t(40), _t(40), 3) in u["neden"] and "Tek teklif" not in u["neden"]
    d = oz["dayanak"]
    assert d["pes_pese_hesapli_kalem"] == 1 and d["teklif_kesin_kalem"] == 1      # kendi talep bağı yerinde kalır


def test_not_teklif_setinin_gercek_tarihini_yazar(kur):
    assert PES_HESAP.format(_t(35), _t(38), 3) in _u(_oz(kur("TF")), "TF")["neden"]


@pytest.mark.parametrize("kod", ["FF", "FT", "FB", "FP", "IP"])
def test_pes_pese_tutmuyorsa_yeni_yol_calismaz(kur, kod):
    """Fiyat %0,5 dışı · tedarikçi farklı · birim farklı · para birimi farklı · önceki sipariş iptal."""
    cl = kur(kod)
    oz = _oz(cl)
    u = _u(oz, kod)
    assert u["diger_fiyat"] is None and u["ort_tasarruf_try"] is None and u["pes_pese_kalem"] == 0
    assert "Peş peşe" not in u["neden"] and "hesaplandı" not in u["neden"]
    assert oz["dayanak"]["pes_pese_hesapli_kalem"] == 0
    b = _savings(cl)["basis"]
    assert b["pes_pese"]["kalem"] == 0 and "pes_pese" not in b["matched_by"]


def test_set_tek_tedarikciliyse_kiyas_bos_not_eski(kur):
    oz = _oz(kur("TS"))
    u = _u(oz, "TS")
    assert u["diger_fiyat"] is None and u["ort_tasarruf_try"] is None and u["pes_pese_kalem"] == 0
    assert f"{PES.format(_t(35))} · önceki teklif {_t(35)}, 1 teklif" in u["neden"] and "hesaplandı" not in u["neden"]
    assert oz["dayanak"]["pes_pese_hesapli_kalem"] == 0


def test_kendi_talep_seti_tek_tedarikciliyse_eski_sete_dusulmez(kur):
    """Kural 3: önceki siparişin talep seti VARSA o kullanılır; pencereye yalnız o talepte uyan teklif yoksa bakılır."""
    u = _u(_oz(kur("TSO")), "TSO")
    assert u["diger_fiyat"] is None and PES.format(_t(35)) in u["neden"] and "hesaplandı" not in u["neden"]


def test_talep_bagiyla_kiyasi_olan_kalem_birebir_ayni(kur):
    oz = _oz(kur("KT", "KT0"))
    a, b = _u(oz, "KT"), _u(oz, "KT0")
    assert a["diger_fiyat"] == 110.0 and a["ort_tasarruf_try"] == 20.0 and a["pes_pese_kalem"] == 0
    farkli = {"product_id", "product_code", "product_name", "neden"}
    assert {k: v for k, v in a.items() if k not in farkli} == {k: v for k, v in b.items() if k not in farkli}
    assert "hesaplandı" not in (a["neden"] or "") and "Peş peşe" not in (a["neden"] or "")
    assert oz["dayanak"]["teklif_kesin_kalem"] == 2 and oz["dayanak"]["pes_pese_hesapli_kalem"] == 0
    kalemler = {k["product_code"]: k for k in _kalemler()}
    assert kalemler["KT"]["link"] == "talep" and kalemler["KT"]["pes_pese"] is None


def test_otuz_gunluk_onceki_teklifle_kiyasi_olan_kalem_degismez(kur):
    cl = kur("KO")
    u = _u(_oz(cl), "KO")
    assert u["diger_fiyat"] == 110.0 and u["pes_pese_kalem"] == 0 and u["onceki_kalem"] == 1
    b = _savings(cl)["basis"]
    assert b["matched_by"] == {"talep": 0, "pencere": 0, "onceki": 1} and b["pes_pese"]["kalem"] == 0


def test_talep_seti_yoksa_siparis_tarihine_kadar_en_yeni_cok_tedarikcili_set(kur):
    u = _u(_oz(kur("PN")), "PN")
    assert u["diger_fiyat"] == 130.0 and PES_HESAP.format(_t(35), _t(50), 3) in u["neden"]


def test_pencere_disindaki_set_kullanilmaz(kur):
    u = _u(_oz(kur("PD")), "PD")
    assert u["diger_fiyat"] is None and u["pes_pese_kalem"] == 0 and PES.format(_t(35)) in u["neden"]


def test_coklu_kalemde_kiyas_ve_not_toplama_kurali_ayni(kur):
    u = _u(_oz(kur("MK")), "MK")
    assert u["teklifli_kalem"] == 1 and u["tasarruf_kalem"] == 1 and u["pes_pese_kalem"] == 1
    assert u["teklifli_birim_fiyat"] == 100.0 and u["diger_fiyat"] == 130.0 and u["ort_tasarruf_try"] == 60.0
    assert PES_HESAP.format(_t(35), _t(35), 3) + " (+1 farklı durum)" in u["neden"]


def test_rapor_donemi_onceki_siparisi_ve_teklifi_disarida_birakiyor(kur):
    """2027 raporunda (yıl ve aralık) önceki sipariş ve set 2026'da kalır, dönemde tek kalem var, hesap yine çıkar. 2026 raporunda
    yalnız önceki sipariş görünür: kendi talebinden hesaplanır, peş peşe olmaz. Dayanak sayısı süzgecin gerçekten kestiğini gösterir."""
    sip = date(2027, 1, 10)
    cl = kur("ALTI", sip=sip)
    for p in ({"year": 2027}, {"bas": _g(2, sip), "bit": sip.isoformat()}):
        oz = cl.get("/api/quotes/donem-ozeti", params={**p, "n": 50}).json()
        assert oz["dayanak"]["kalem"] == 1 and oz["dayanak"]["pes_pese_hesapli_kalem"] == 1, p
        assert _u(oz, "ALTI")["diger_fiyat"] == 130.0 and _u(oz, "ALTI")["pes_pese_kalem"] == 1, p
    y26 =cl.get("/api/quotes/donem-ozeti", params={"year": 2026, "n": 50}).json()
    assert y26["dayanak"]["kalem"] == 1 and y26["dayanak"]["pes_pese_hesapli_kalem"] == 0
    assert y26["dayanak"]["teklif_kesin_kalem"] == 1
    u = _u(y26, "ALTI")
    assert u["pes_pese_kalem"] == 0 and u["diger_fiyat"] == 130.0 and "hesaplandı" not in (u["neden"] or "")


def _hesap_yok(u, *metin):
    assert u["diger_fiyat"] is None and u["ort_tasarruf_try"] is None and u["ort_tasarruf"] is None
    assert u["pes_pese_kalem"] == 0 and u["tasarruf_kalem"] == 0 and "hesaplandı" not in u["neden"]
    for m in metin:
        assert m in u["neden"], u["neden"]


def test_on_kat_sonrasi_tek_tedarikci_kalirsa_hesap_yok_not_eski(kur):
    oz = _oz(kur("X10"))
    _hesap_yok(_u(oz, "X10"), f"{PES.format(_t(35))} · önceki teklif {_t(35)}, 2 teklif")
    assert oz["dayanak"]["pes_pese_hesapli_kalem"] == 0


def test_on_kat_disi_sayilmaz_not_sayisi_kalan_tedarikci(kur):
    u = _u(_oz(kur("X10U")), "X10U")
    assert u["diger_fiyat"] == 120.0 and u["ort_tasarruf_try"] == 40.0          # (120 − 100) × 2; 5000 dışarıda
    assert PES_HESAP.format(_t(35), _t(35), 2) in u["neden"]


@pytest.mark.parametrize("kod", ["YT", "YP"])
def test_kalemin_tedarikcisi_sette_yoksa_hesap_yok(kur, kod):
    """Talep yolu (YT) ve pencere yolu (YP): Bizim fiyatın teklif karşılığı yok, kıyas uydurulmaz."""
    cl = kur(kod)
    oz = _oz(cl)
    _hesap_yok(_u(oz, kod), PES.format(_t(35)))
    assert oz["dayanak"]["pes_pese_hesapli_kalem"] == 0
    assert _savings(cl)["basis"]["pes_pese"]["kalem"] == 0


def test_kazanan_vkn_ile_bulunur(kur):
    """Kalem ve önceki sipariş 7 numaralı kayıtta değil: tedarikçi aynı vergi no ile 1 numarada teklif vermiş."""
    u = _u(_oz(kur("VK")), "VK")
    assert u["teklifli_birim_fiyat"] == 100.0 and u["diger_fiyat"] == 130.0 and u["ort_tasarruf_try"] == 60.0
    assert PES_HESAP.format(_t(35), _t(35), 3) in u["neden"]
    assert _kalemler()[0]["secilen_eslesme"] == "vkn"


def test_vkn_ikizi_diger_sayilmaz(kur):
    """Aynı vergi no'nun ikinci kaydı rakip değil: Diğer 120, Not 2 teklif; kıyas rakipten (Tur 81-B): 120, 90 ve 100 değil."""
    u = _u(_oz(kur("VI")), "VI")
    assert u["diger_fiyat"] == 120.0 and u["ort_tasarruf_try"] == 40.0
    assert PES_HESAP.format(_t(35), _t(35), 2) in u["neden"]
    k = _kalemler()[0]
    assert k["min_quote_price"] == 120.0 and k["saving"] == 0.0 and k["diger_tedarikci"] == 1


def test_onceki_teklif_ve_pes_pese_birlikte_cift_sayim_yok(kur):
    cl = kur("OP")
    oz = _oz(cl)
    u = _u(oz, "OP")
    assert u["diger_fiyat"] == 130.0 and u["pes_pese_kalem"] == 1 and u["onceki_kalem"] == 0 and u["ek_siparis_kalem"] == 0
    assert "Önceki teklif:" not in u["neden"] and PES_HESAP.format(_t(35), _t(35), 3) in u["neden"]
    d = oz["dayanak"]
    assert d["onceki_teklif_kalem"] == 0 and d["ek_siparis_olasi_kalem"] == 0 and d["pes_pese_hesapli_kalem"] == 1
    b = _savings(cl)["basis"]
    assert b["onceki_teklif"]["kalem"] == 0 and b["onceki_teklif"]["hesapli"] == 0
    assert b["matched_by"]["onceki"] == 0 and b["matched_by"]["pes_pese"] == 1 and b["pes_pese"]["kalem"] == 1
    assert b["items_total"] == b["items_matched"] == 1 and sum(b["excluded"].values()) == 0
    k = _kalemler()[0]
    assert k["link"] == "pes_pese" and k["onceki"] is None


def test_dovizli_kalem_kendi_parasinda_tl_kurla(kur):
    oz = _oz(kur("DV"))
    u = _u(oz, "DV")
    assert u["para_birimi"] == "USD" and u["teklifli_birim_fiyat"] == 10.0 and u["diger_fiyat"] == 13.0
    assert u["ort_tasarruf"] == 6.0 and u["ort_tasarruf_try"] == 180.0
    assert oz["tasarruf_tum"]["tl"] == 180.0
    assert oz["tasarruf_tum"]["para_birimleri"] == [{"para_birimi": "USD", "tutar": 6.0, "kalem": 1}]


@pytest.mark.parametrize("kod,gun", [("PS", 200), ("SK", 35)])
def test_set_tarihi_pencere_disinda_ya_da_kalemden_sonra(kur, kod, gun):
    """PS: set 400 gün önce; SK: set kalemden 3 gün sonra. Önceki siparişin talep seti VARSA başka sete düşülmez."""
    cl = kur(kod)
    oz = _oz(cl)
    _hesap_yok(_u(oz, kod), PES.format(_t(gun)))
    assert oz["dayanak"]["pes_pese_hesapli_kalem"] == 0 and _savings(cl)["basis"]["pes_pese"]["kalem"] == 0


def test_es_birim_eslemeyle_hesaplanir(kur, db_path):
    cl = kur("EB")
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO code_dictionary(field, code, label) VALUES (?, 'ADET', 'AD')", (M.BIRIM_ESLEME_ALANI,))
    c.commit()
    c.close()
    I.onbellek_temizle()
    u = _u(_oz(cl), "EB")
    assert u["diger_fiyat"] == 130.0 and u["pes_pese_kalem"] == 1 and PES_HESAP.format(_t(35), _t(35), 3) in u["neden"]


def test_es_birim_eslemesi_yoksa_hesaplanmaz(kur):
    _hesap_yok(_u(_oz(kur("EB")), "EB"), PES.format(_t(35)))


def test_yil_suzgeci_ocak_raporunda_aralik_seti(kur):
    sip = date(2027, 1, 10)
    cl = kur("ALTI", sip=sip)
    r = cl.get("/api/quotes/donem-ozeti", params={"year": 2027, "n": 50})
    assert r.status_code == 200, r.text
    u = _u(r.json(), "ALTI")
    assert u["diger_fiyat"] == 130.0 and PES_HESAP.format(_t(35, sip), _t(35, sip), 6) in u["neden"]
    assert _t(35, sip).endswith("2026")
    s = cl.get("/api/quotes/savings", params={"year": 2027})
    assert s.status_code == 200 and s.json()["basis"]["pes_pese"]["kalem"] == 1


def test_tasarruf_ucu_ile_donem_ozeti_toplami_ayni(kur):
    cl = kur("ALTI", "UC")
    s = _savings(cl)
    assert s["toplam_try"]["tutar"] == 20.0 and s["toplam_try"]["kalem"] == 1
    b = s["basis"]
    assert b["pes_pese"]["kalem"] == 2 and b["items_matched"] == 2 and b["items_total"] == 2
    assert b["matched_by"] == {"talep": 0, "pencere": 0, "onceki": 0, "pes_pese": 2}
    assert sum(b["excluded"].values()) == 0 and T.PES_PESE_KURALI in b["tanim"]
    assert "onceki_durum" not in json.dumps(s, ensure_ascii=False)
    oz = _oz(cl)
    kalemler = _kalemler()
    assert {k["link"] for k in kalemler} == {"pes_pese"} and all(k["pes_pese"]["kaynak"] == "talep" for k in kalemler)
    assert oz["tasarruf_tum"]["tl"] == 90.0 == sum(k["ort_tasarruf_try"] for k in kalemler)      # 60 + 30
    assert oz["tasarruf_tum"]["kalem"] == 2
    assert round(sum(k["saving"] for k in kalemler), 2) == s["toplam_try"]["tutar"]


def test_hazir_rapor_ve_excel_ayni_not_ve_sayi(kur):
    import openpyxl
    cl = kur("ALTI")
    bek = PES_HESAP.format(_t(35), _t(35), 6)
    r = cl.get("/api/raporlar/hazir/donem-ozeti", params=Q)
    assert r.status_code == 200, r.text
    assert bek in r.text and "teklif setiyle hesaplandı, tasarrufa girer" in r.text
    x = cl.get("/api/raporlar/hazir/donem-ozeti.xlsx", params=Q)
    assert x.status_code == 200
    kitap = openpyxl.load_workbook(io.BytesIO(x.content))
    hucre = [h.value for s in kitap.worksheets for sat in s.iter_rows() for h in sat if h.value is not None]
    assert any(bek in str(h) for h in hucre)
    assert any(h == 60 or h == 60.0 for h in hucre)


def test_yetkisiz_firmanin_seti_referans_olmaz(kur):
    cl = kur("YF", "ALTI")
    kisitli = _kul(cl, "u_t81a", VERI, firmalar=[1])
    for kim, baska_gorunur in ((cl, True), (kisitli, False)):
        oz = _oz(kim)
        u = _u(oz, "YF")
        assert u["diger_fiyat"] is None and u["pes_pese_kalem"] == 0 and "hesaplandı" not in u["neden"]
        assert PES.format(_t(35)) in u["neden"]
        # yetkili yönetici başka firmanın teklifini bilgi olarak görür (hesaba girmez); kısıtlı kullanıcıya varlığı bile sızmaz
        assert ("başka firmada" in u["neden"]) is baska_gorunur
        assert _u(oz, "ALTI")["diger_fiyat"] == 130.0              # yetkili firmanın kendi seti referans kalır


def _tesisli(db_path, b_talepleri=("T-A1",)):
    """Her şey Tesis A'da; verilen taleplerin teklifleri Tesis B'de."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO tesisler(id, company_id, tesis_kodu, tesis_anahtari, aciklama) VALUES "
              "(?, 1, '01', '01', 'Tesis A'), (?, 1, '02', '02', 'Tesis B')", (T_A, T_B))
    c.execute("UPDATE purchase_orders SET tesis_id = ?, tesis_durumu = 'tek'", (T_A,))
    c.execute("UPDATE order_items SET tesis_id = ?", (T_A,))
    c.execute("UPDATE quotes SET tesis_id = ?, tesis_kaynak = 'dosya'", (T_A,))
    c.executemany("UPDATE quotes SET tesis_id = ? WHERE internal_req_no = ?", [(T_B, t) for t in b_talepleri])
    c.execute("UPDATE settings SET value = 'acik' WHERE key = 'tesis_boyutu'")
    c.commit()
    c.close()
    I.onbellek_temizle()


def test_yetkisiz_tesisin_seti_referans_olmaz_yetkili_suzgecte_kalir(kur, db_path):
    cl = kur("ALTI", "KT0")      # KT0 Tesis A: kısıtlı kullanıcı teklif verisi görür, dizin kurulur
    _tesisli(db_path)
    assert _u(_oz(cl), "ALTI")["diger_fiyat"] == 130.0
    # ekran süzgeci önceki alımın teklifini gizlemez (Not kuralıyla aynı): süzgeç yetki değildir
    assert _u(_oz(cl, f=f"tesis:{T_A}"), "ALTI")["diger_fiyat"] == 130.0
    kisitli = _kul(cl, "u_t81t", VERI, firmalar=[1])
    uid = next(u["id"] for u in cl.get("/api/auth/users").json() if u["username"] == "u_t81t")
    _tesis_ver(cl, uid, tesisler=[T_A])
    for p in ({}, {"f": f"tesis:{T_A}"}):
        oz = _oz(kisitli, **p)
        u = _u(oz, "ALTI")
        assert u["diger_fiyat"] is None and u["ort_tasarruf_try"] is None and u["pes_pese_kalem"] == 0, p
        assert "hesaplandı" not in u["neden"] and PES.format(_t(35)) in u["neden"], p
        assert f"önceki teklif {_t(35)}" not in u["neden"], p      # yetkisiz tesisin setinin tarihi Not'a da sızmaz


def test_suzgecte_kiyasli_kalem_pes_pese_yoluna_dusmez(kur, db_path):
    """Kendi talebinde iki tedarikçi Tesis B'de, önceki siparişin seti Tesis A'da. Süzgeç kendi setini gizlese de kalem kıyaslıdır:
    karar süzgeçsiz dizinden, yeni yol açılmaz; süzgeçte kıyas yok denir, başka setten tasarruf çıkmaz."""
    cl = kur("KT")
    _tesisli(db_path, ("T-KT",))
    u = _u(_oz(cl), "KT")
    assert u["diger_fiyat"] == 110.0 and u["pes_pese_kalem"] == 0 and "hesaplandı" not in (u["neden"] or "")
    oz = _oz(cl, f=f"tesis:{T_A}")
    u = _u(oz, "KT")
    assert u["diger_fiyat"] is None and u["ort_tasarruf_try"] is None and u["pes_pese_kalem"] == 0
    assert "hesaplandı" not in u["neden"] and oz["dayanak"]["pes_pese_hesapli_kalem"] == 0


def test_dizin_kalem_basina_yeniden_okunmaz(kur, monkeypatch):
    from app.services.analytics import onceki_durum as OD
    cl = kur("ALTI", "ESIK", "TF")
    gercek, sayi = OD._dizin_kur, []
    monkeypatch.setattr(OD, "_dizin_kur", lambda *a: sayi.append(1) or gercek(*a))
    assert _oz(cl)["dayanak"]["pes_pese_hesapli_kalem"] == 3
    assert len(sayi) == 1            # tasarruf hesabı ve dönem özeti aynı dizini paylaşır


# ─── Tur 81 + Tur 81-B birlikte: peş peşe seti de rakip kuralından geçer (beklenen sayılar elle hesaplı) ─────────────────
SENARYO.update({
    # kalemin tedarikçisinin sette iki teklifi (29,5 ve 30,39), rakip 32,3; sipariş 30,39. Diğer 32,3; (32,3 − 30,39) × 2 = 3,82
    "RK": _s("T-RK", 30.39, _set("T-RKE", 35, {1: 29.5, 2: 32.3}) + _set("T-RKE", 35, {1: 30.39}),
             [_o(35, "T-RKE", fiyat=30.39)]),
    # önceki set yalnız kalemin tedarikçisi ile aynı VKN'li kaydından (VO); kendi talebinde aynı durum, peş peşe yok (VN)
    "VO": _s("T-VO", 100.0, _set("T-VOE", 35, {1: 100.0, 7: 90.0}), [_o(35, "T-VOE")]),
    "VN": _s("T-VN", 100.0, _set("T-VN", 3, {1: 100.0, 7: 90.0}), []),
})


def test_pes_pese_setinde_kendi_teklifi_rakip_sayilmaz(kur):
    cl = kur("RK")
    u = _u(_oz(cl), "RK")
    assert u["diger_fiyat"] == 32.3 and u["ort_tasarruf_try"] == 3.82 and u["pes_pese_kalem"] == 1
    assert PES_HESAP.format(_t(35), _t(35), 2) in u["neden"]
    k = _kalemler()[0]
    assert k["link"] == "pes_pese" and k["candidate_quotes"] == 3
    assert k["saving"] == 0.0 and k["min_quote_price"] == 32.3 and k["min_quote_supplier_id"] == 2
    s = _savings(cl)
    assert s["basis"]["rakipsiz_kalem"] == 0 and s["basis"]["pes_pese"]["kalem"] == 1
    assert s["data"][0]["saving"] == 0.0
    kalem, _ = _icgoru("RK")
    assert kalem["tone"] == "iyi" and kalem["sentence"].startswith(PES_HESAP.format(_t(35), _t(35), 2))
    assert "pahalıya alınmadı" in kalem["sentence"]
    assert kalem["basis"]["rakip_en_ucuz"] == 32.3 and kalem["basis"]["en_ucuz_fiyat"] == 29.5    # "en ucuz" gerçek veri kalır


def test_yalniz_ayni_vknli_kayit_rakip_degil_iki_hat_ayni(kur):
    """Set yalnız kalemin tedarikçisi + aynı VKN'li kaydı: peş peşe yolu açılmaz, Not önceki gibi. Kendi talebinde aynı durumda
    Diğer ve tasarruf fırsatı aynı kuraldan: ikisi de "kıyas yok", 90 "diğer" görünmez."""
    cl = kur("VO", "VN")
    oz = _oz(cl)
    vo, vn = _u(oz, "VO"), _u(oz, "VN")
    assert vo["diger_fiyat"] is None and vo["ort_tasarruf_try"] is None and vo["pes_pese_kalem"] == 0
    assert "hesaplandı" not in vo["neden"] and PES.format(_t(35)) in vo["neden"]
    assert oz["dayanak"]["pes_pese_hesapli_kalem"] == 0
    kalemler = {k["product_code"]: k for k in _kalemler()}
    assert "VO" not in kalemler
    k = kalemler["VN"]
    assert k["link"] == "talep" and k["pes_pese"] is None and k["diger_fiyat"] is None and k["diger_tedarikci"] == 0
    assert k["saving"] is None and k["min_quote_price"] is None and vn["diger_fiyat"] is None
    b = _savings(cl)["basis"]
    assert b["rakipsiz_kalem"] == 1 and b["pes_pese"]["kalem"] == 0


def test_ekranlar_ayni_sayi_tasarruf_ucu_donem_ozeti_icgoru(kur):
    """Rakipli iki kalem (UC 20 fazla ödenen, RK 0). Dönem özeti satırında `saving` alanı yok: orada Diğer ve ort. tasarruf
    aynı kalem hesabından; `saving` tasarruf ucu ürün satırı, kalem ayrıntısı ve kalem içgörüsü etkisinde aynı."""
    cl = kur("UC", "RK")
    s = _savings(cl)
    assert {r["product_code"]: r["saving"] for r in s["data"]} == {"UC": 20.0, "RK": 0.0}
    assert s["toplam_try"]["tutar"] == 20.0 and s["toplam_try"]["kalem"] == 1
    assert _savings(cl, product_id=100)["items"][0]["saving"] == 20.0      # UC
    assert _savings(cl, product_id=101)["items"][0]["saving"] == 0.0       # RK
    kalem_uc, _ = _icgoru("UC")
    kalem_rk, _ = _icgoru("RK")
    assert kalem_uc["impact_try"] == 20.0 and kalem_rk.get("impact_try") is None
    oz = _oz(cl)
    for k in _kalemler():
        u = _u(oz, k["product_code"])
        assert u["diger_fiyat"] == k["diger_fiyat"] and u["ort_tasarruf_try"] == k["ort_tasarruf_try"]
    assert _u(oz, "UC")["ort_tasarruf_try"] == 30.0 and _u(oz, "RK")["ort_tasarruf_try"] == 3.82


# ─── Tur 81 denetim paketi ────────────────────────────────────────────────────────────────────────
SENARYO.update({
    # Hüküm 4 zinciri: C ← B (tek teklif, 100,0) ← A (çok tedarikçili set, 100,0): set A'dan aranır
    "ZNC": _s("T-ZNC", 100.0, _set("T-ZNA", 205, {1: 100.0, 2: 90.0}) + _set("T-ZNB", 25, {1: 100.0}),
              [_o(20, "T-ZNB"), _o(200, "T-ZNA")]),
    # geçişli değil: B %0,4 içinde ama A sipariş fiyatına göre %0,8 uzak; zincir B'den A'ya atlamaz
    "ZNG": _s("T-ZNG", 100.0, _set("T-ZGA", 205, {1: 100.8, 2: 90.0}) + _set("T-ZGB", 25, {1: 100.4}),
              [_o(20, "T-ZGB", fiyat=100.4), _o(200, "T-ZGA", fiyat=100.8)]),
    # Hüküm 8: kendi talebi aynı VKN'li iki kayıttan (tek tedarikçi): peş peşe açılır
    "VYK": _s("T-VYK", 100.0, _set("T-VYK", 3, {1: 100.0, 7: 90.0}) + _set("T-VYE", 35, UCLU), [_o(35, "T-VYE")]),
    # Hüküm 8: rakipler aynı VKN'li iki kayıt: diğer 1 tedarikçi, en ucuzu 110; Not iki teklif (tedarikçi) yazar
    "VDG": _s("T-VDG", 100.0, _set("T-VDE", 35, {2: 100.0, 1: 120.0, 7: 110.0}), [_o(35, "T-VDE", ted=2)], ted=2),
})


def test_h4_zincir_tek_teklifli_ara_alimi_atlar(kur):
    """Rakip 90: (100 − 90) birim fark × miktar 2 = 20; Not set siparişini ve set tarihini yazar."""
    cl = kur("ZNC")
    u = _u(_oz(cl), "ZNC")
    assert u["pes_pese_kalem"] == 1 and u["diger_fiyat"] == 90.0
    assert PES_HESAP.format(_t(200), _t(205), 2) in u["neden"]
    k = _kalemler()[0]
    assert k["link"] == "pes_pese" and k["min_quote_price"] == 90.0 and k["saving"] == 20.0


def test_h4_zincir_gecisli_degil(kur):
    u = _u(_oz(kur("ZNG")), "ZNG")
    assert u["diger_fiyat"] is None and u["ort_tasarruf_try"] is None and u["pes_pese_kalem"] == 0


def test_h8_kendi_talebi_ayni_vkn_tek_tedarikci_pes_pese_acilir(kur):
    u = _u(_oz(kur("VYK")), "VYK")
    assert u["pes_pese_kalem"] == 1 and u["diger_fiyat"] == 130.0
    assert PES_HESAP.format(_t(35), _t(35), 3) in u["neden"]


def test_h8_rakiplerde_ayni_vkn_tek_diger_tedarikci(kur):
    u = _u(_oz(kur("VDG")), "VDG")
    assert u["diger_fiyat"] == 110.0
    assert PES_HESAP.format(_t(35), _t(35), 2) in u["neden"]
    assert _kalemler()[0]["diger_tedarikci"] == 1


def test_k2_tedarikcisiz_satir_tedarikci_sayilmaz():
    from app.services.analytics import onceki_durum as OD
    qs = [{"id": 1, "supplier_id": 1, "supplier_vkn": None}, {"id": 2, "supplier_id": None, "supplier_vkn": None}]
    assert OD._tedarikci_sayisi(qs) == 1
