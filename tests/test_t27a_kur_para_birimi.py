"""Tur 27-A — kur / para birimi doğruluğu (uydurma fixture; ölçüm iç kayıt).

1. Para birimi TANIMA tek yardımcıda: TL varyantları (TL/TRY/TRL/YTL/₺/T.L./Türk Lirası) ve döviz yazımları ($/€/£/
   DOLAR/EURO…) aynı koda iner; bilinmeyen kod olduğu gibi DÖVİZ sayılır (sessiz TL kabul yok). Python ↔ SQL birebir.
2. Varyant × kur durumu matrisi: TL tutar olduğu gibi; döviz × geçerli kur; kur boş/≤0/1,0 → toplama GİRMEZ.
3. Özet dayanağı `kur_yok_tutar[{para_birimi, tutar, kalem}]` — hariç kalan tutar para birimi kırılımıyla.
4. İçe aktarma sağlaması `kur` bloğu (TL'de kur≠1, dövizde kur yok/1,0, ters kur, tanınmayan para birimi).
5. Talep başlığı: aynı yüklemede boş/yer tutucu değer dolu değeri ezmez, satır sırasından bağımsız.
"""
import itertools
import sqlite3

import pytest

from app.services.analytics import metrikler as M

TL_VARYANT = ["TL", "TRY", "try", " Tl ", "TRL", "YTL", "₺", "T.L.", "t.l.", "Türk Lirası", "TÜRK LİRASI",
              "türk lirası", "TURK LIRASI"]
USD_VARYANT = ["USD", "usd", "$", "US$", "Dolar", "DOLAR", "ABD Doları"]
EUR_VARYANT = ["EUR", "€", "Euro", "EURO", "Avro"]
GBP_VARYANT = ["GBP", "£", "Sterlin"]
MATRIS = ([(v, "TL") for v in TL_VARYANT] + [(v, "USD") for v in USD_VARYANT] + [(v, "EUR") for v in EUR_VARYANT]
          + [(v, "GBP") for v in GBP_VARYANT]
          + [(None, "TL"), ("", "TL"), ("   ", "TL"), ("AED", "AED"), ("aed", "AED"), ("XYZ", "XYZ")])


@pytest.mark.parametrize("ham,kod", MATRIS)
def test_varyant_tek_koda_iner(ham, kod):
    assert M.para_birimi(ham) == kod
    assert M.yerel_mi(ham) is (kod == "TL")


def test_varyant_sql_python_birebir():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE po(currency TEXT)")
    vals = [h for h, _ in MATRIS]
    c.executemany("INSERT INTO po VALUES(?)", [(v,) for v in vals])
    sql = [r[0] for r in c.execute(f"SELECT {M.para_birimi_sql('po', None)} FROM po ORDER BY rowid")]
    assert sql == [M.para_birimi(v) for v in vals]
    yerel = [r[0] for r in c.execute(f"SELECT {M.yerel_degil_sql('po', None)} FROM po ORDER BY rowid")]
    assert yerel == [0 if M.yerel_mi(v) else 1 for v in vals]


def test_bilinmeyen_kod_tl_sayilmaz_ve_taninir_ayrimi():
    assert M.para_birimi_taninir("AED") and M.para_birimi_taninir("$") and M.para_birimi_taninir("TL")
    assert not M.para_birimi_taninir("Dolar ABD 2")          # ISO 3 harf değil, listede yok → uyarı konusu
    assert not M.yerel_mi("Dolar ABD 2")                     # ama sessiz TL DEĞİL: döviz sayılır


KUR_DURUMLARI = [None, 0.0, -2.0, 1.0, 40.0]


def _matris_db():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE po(id INTEGER PRIMARY KEY, currency TEXT, exchange_rate REAL)")
    c.execute("CREATE TABLE oi(id INTEGER PRIMARY KEY, order_id INT, currency TEXT, exchange_rate REAL, "
              "amount_excl_tax REAL, line_status TEXT)")
    beklenen = []
    i = 0
    for ham, kod in MATRIS:
        for kur in KUR_DURUMLARI:
            i += 1
            c.execute("INSERT INTO po VALUES(?,?,?)", (i, ham, kur))
            c.execute("INSERT INTO oi VALUES(?,?,?,?,?,NULL)", (i, i, ham, kur, 10.0))
            if kod == "TL":
                beklenen.append((10.0, 0))
            elif kur is not None and kur > 0 and kur != 1.0:
                beklenen.append((10.0 * kur, 0))
            else:
                beklenen.append((None, 1))
    return c, beklenen


def test_varyant_kur_matrisi_spend_ve_kur_yok():
    c, beklenen = _matris_db()
    got = [(r[0], r[1]) for r in c.execute(
        f"SELECT {M.spend_sql('oi.amount_excl_tax')}, {M.rate_missing_sql()} FROM oi JOIN po ON po.id=oi.order_id "
        f"ORDER BY oi.id")]
    assert got == beklenen


def test_eski_veri_birebir_ayni():
    """Regresyon: eski yerel tanım (TRY/TL/boş) ve ASCII döviz kodlarında sonuç DEĞİŞMEZ."""
    eski = {None: "TL", "": "TL", "TRY": "TL", "TL": "TL", " tl ": "TL", "USD": "USD", "eur": "EUR", "GBP": "GBP",
            "AED": "AED", "CHF": "CHF"}
    for v, k in eski.items():
        assert M.para_birimi(v) == k


# ─── 3. Özet dayanağı: hariç kalan tutar ───────────────────────────────────────────────────────────────────────

def _siparis(c, i, cur, kur, tutarlar):
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
              "exchange_rate, source) VALUES(?,?,1,1,'2025-01-10',?,?,'SA')", (i, f"P{i}", cur, kur))
    for t in tutarlar:
        c.execute("INSERT INTO order_items(order_id, amount_excl_tax, currency, exchange_rate) VALUES(?,?,?,?)",
                  (i, t, cur, kur))


def test_ozet_dayanagi_haric_kalan_tutar(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'A','A')")
    c.execute("INSERT INTO suppliers(id, name) VALUES(1,'X')")
    _siparis(c, 1, "TL", 0.5, [100.0])                     # TL satırında kur≠1: tutar olduğu gibi
    _siparis(c, 2, "USD", 1.0, [2013.33, 47.89])           # kur 1,0 → kur yok, toplama GİRMEZ
    _siparis(c, 3, "$", 40.0, [10.0])                      # '$' = USD, geçerli kur
    _siparis(c, 4, "€", None, [5.0])                       # kur boş → kur yok
    _siparis(c, 5, "YTL", None, [7.0])                     # TL varyantı: kur istemez
    c.commit(); c.close()
    k = admin_client.get("/api/analytics/kpis").json()
    assert k["total_spend"] == pytest.approx(100 + 400 + 7)
    sp = k["basis"]["total_spend"]
    assert sp["missing_rate"] == 3
    assert sp["kur_yok_tutar"] == [{"para_birimi": "EUR", "tutar": 5.0, "kalem": 1},
                                   {"para_birimi": "USD", "tutar": 2061.22, "kalem": 2}]
    assert sp["non_try_items"] == 4                       # USD×2, $×1, €×1 (YTL yerel)


def test_kur_yok_tutar_yardimcisi_bos_kume_bos_liste(admin_client, db_path):
    from app.database import get_db
    conn = get_db()
    try:
        assert M.kur_yok_tutar(conn, "FROM purchase_orders po JOIN order_items oi ON oi.order_id=po.id WHERE 1=1",
                               []) == []
    finally:
        conn.close()


# ─── 4. İçe aktarma sağlaması: kur bloğu ─────────────────────────────────────────────────────────────────────

def _kur_blogu(satirlar):
    from app.routers import import_ as I
    kolonlar = I._kolonlar(satirlar, 3)
    return I._kur_saglamasi(kolonlar, set(), {"currency": 0, "exchange_rate": 1, "amount_excl_tax": 2})


def test_kur_saglamasi_uyarilar_ve_tl_karsiligi():
    satirlar = [["TL", 1, 100], ["TL", 0.5, 50],                     # TL'de kur≠1 (1 satır)
                ["USD", 40, 10], ["USD", 41, 10], ["USD", 42, 10],
                ["USD", 1, 2013.33], ["USD", 1.0, 47.89],            # kur=1 → hariç (2 satır, 2.061,22 USD)
                ["USD", None, 5],                                    # kur boş → hariç
                ["USD", 0.87, 3],                                    # ters/şüpheli kur (medyanın 1/5'inden küçük)
                ["€", 50, 2],                                        # varyant EUR olarak tanınır
                ["Dolar ABD 2", 30, 1]]                              # tanınmayan değer
    k = _kur_blogu(satirlar)
    assert k["durum"] == "hesaplandi"
    pb = {p["para_birimi"]: p for p in k["para_birimleri"]}
    assert pb["TL"]["satir"] == 2 and pb["TL"]["tutar"] == 150 and pb["TL"]["tl_karsiligi"] == 150
    assert pb["USD"]["satir"] == 7
    # T30A (karar 3): döviz kuru ≤1,0 (0,87) artık toplama GİRMEZ — 'kur yok' ile aynı dayanak
    assert pb["USD"]["cevrilemeyen_tutar"] == pytest.approx(2013.33 + 47.89 + 5 + 3)
    assert pb["USD"]["tl_karsiligi"] == pytest.approx(400 + 410 + 420)
    assert pb["USD"]["kur"]["medyan"] == pytest.approx(41)
    assert pb["EUR"]["tl_karsiligi"] == 100
    assert k["tl_karsiligi"] == pytest.approx(150 + 400 + 410 + 420 + 100 + 30)
    u = {x["tur"]: x for x in k["uyarilar"]}
    assert u["tl_kur_bir_degil"]["satir"] == 1 and u["tl_kur_bir_degil"]["ornekler"][0]["sira"] == 2
    assert u["doviz_kur_yok"]["satir"] == 3
    assert u["doviz_kur_yok"]["haric"] == [{"para_birimi": "USD", "tutar": pytest.approx(2066.22)}]
    assert u["doviz_kur_supheli"]["satir"] == 1 and u["doviz_kur_supheli"]["ornekler"][0]["kur"] == 0.87
    assert "ters_kur" not in u                                   # kalan geçerli kurlar medyana yakın
    assert u["taninmayan_para_birimi"]["satir"] == 1


def test_kur_saglamasi_temiz_dosya_sessiz():
    k = _kur_blogu([["TL", 1, 100], ["USD", 40, 10], ["USD", 41, 10]])
    assert k["uyarilar"] == []


def test_kur_saglamasi_sutun_yoksa_yapilamadi():
    from app.routers import import_ as I
    kolonlar = I._kolonlar([["a", 1]], 2)
    k = I._kur_saglamasi(kolonlar, set(), {"amount_excl_tax": 1})
    assert k["durum"] == "yapilamadi"


# ─── 5. Talep başlığı: boş/yer tutucu dolu değeri ezmez, sıra bağımsız ─────────────────────────────────────────

T_BASLIK = ["Talep No", "Firma Kodu", "Malzeme Adı", "Tarih", "Oluşturan", "Departman"]
T_ESLEME = {"req_no": 0, "company_code": 1, "product_name": 2, "request_date": 3, "requestor": 4, "dept": 5}
T_SATIR = [["T1", "01", "Urun 1", "05.03.2026", "Ali", ""],
           ["T1", "01", "Urun 2", "01.01.1975", "", "Bakım"],
           ["T1", "01", "Urun 3", "02.03.2026", "Veli", ""]]


def _talep_yukle(c, satirlar):
    metin = "".join("\t".join(r) + "\r\n" for r in [T_BASLIK] + satirlar)
    r = c.post("/api/import/paste/apply", json={
        "metin": metin, "ilk_satir_baslik": True, "data_type": "requisitions", "mapping": T_ESLEME,
        "mode": "merge", "match_key": "order_no", "dry_run": False, "binlik_nokta": False, "gerekce": "",
        "replace_onay": False})
    assert r.status_code == 200, r.text[:600]


def test_talep_basligi_bos_dolu_ezmez_sira_bagimsiz(admin_client, db_path):
    for p in itertools.permutations(T_SATIR):
        _talep_yukle(admin_client, list(p))
        c = sqlite3.connect(db_path)
        r = c.execute("SELECT request_date, requestor, dept FROM requisitions WHERE req_no='T1'").fetchone()
        n = c.execute("SELECT COUNT(*) FROM requisition_items").fetchone()[0]
        c.close()
        assert r[0] == "2026-03-02", p                 # en erken dolu tarih; 1975 ezmez
        assert r[2] == "Bakım", p                      # boş departman dolu olanı ezmez
        assert r[1] == "Ali", p                        # eşit sıklık: sözlük sırası (K2, sıra bağımsız)
        assert n == 3


# ─── Tur 29-B: sipariş detayı TL testini sunucudan taşır (istemcide sabit /^(TL|TRY)$/ kalmaz) ──────────────────

def test_t29b_siparis_detayi_yerel_ve_kalem_kuru(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(91, 'Y1', 'Uyd Firma Y')")
    c.execute("INSERT INTO suppliers(id, name) VALUES(91, 'Uyd Ted Y')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) "
              "VALUES(910, 'Y-1', 91, 91, '2026-01-02', 'Türk Lirası', NULL)")
    c.execute("INSERT INTO order_items(id, order_id, amount_excl_tax, currency, exchange_rate) VALUES"
              "(9101, 910, 10, NULL, NULL), (9102, 910, 20, '€', 35.5), (9103, 910, 30, '₺', NULL)")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) "
              "VALUES(911, 'Y-2', 91, 91, '2026-01-03', 'Dolar', 32.0)")
    c.execute("INSERT INTO order_items(id, order_id, amount_excl_tax) VALUES(9111, 911, 5)")
    c.commit()
    c.close()
    j = admin_client.get("/api/orders/910").json()
    assert j["order"]["yerel"] is True                                    # 'Türk Lirası' — eş anlamlı listesinden
    k = {i["id"]: i for i in j["items"]}
    assert (k[9101]["yerel"], k[9101]["kalem_para_birimi"], k[9101]["kalem_kur"]) == (True, "Türk Lirası", None)
    assert (k[9102]["yerel"], k[9102]["kalem_para_birimi"], k[9102]["kalem_kur"]) == (False, "€", 35.5)   # kendi kuru
    assert k[9103]["yerel"] is True
    j2 = admin_client.get("/api/orders/911").json()
    assert j2["order"]["yerel"] is False and j2["items"][0]["yerel"] is False and j2["items"][0]["kalem_kur"] == 32.0
