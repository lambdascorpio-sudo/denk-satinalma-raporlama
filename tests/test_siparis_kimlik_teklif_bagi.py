"""Sipariş kimliği / teklif bağı düzeltmesi (denetim iç kayıt, KAPI hükmü 2026-10-04).
Tüm veri UYDURMA.

1 Teklif No (sipariş rfq_key) ↔ teklif RFQ no: Canias'ta iki FARKLI numara uzayı (eşleşmeler yanlış çıkar).
  Dahili talep bağı (kalem düzeyi, firma) BİRİNCİL ve tek başına yeter; Teklif No yolu yalnız siparişin hiçbir kaleminde
  talep bağı yoksa VE teklif kümesi aynı firma + aynı tedarikçi + kalem ürünlerinden birini taşıyorsa.
2 Pencere (365 gün) eşleşmesi "teklifli" değildir — ayrı durum "olası teklif" (uyum, tasarruf, içgörü aynı tanım).
3 Pareto / Kraljic `order_count` = DISTINCT sipariş; kalem sayısı `kalem_sayisi`.
4 Sipariş kimliği firma + tip + no: arama / bulgu kanıtı / teklif sipariş listesi firma kodu + sipariş tipi taşır;
  SQL'de order_no / order_key karşılaştırması firma koşulsuz olamaz (detektör).
5 Sipariş Tipi eşlenmemiş yüklemede aynı firma+no farklı tedarikçi/tarih taşıyorsa birleştirme YAPILMAZ (engelleyici).
"""
import ast
import pathlib
import re
import sqlite3

import pytest

A, B = 11, 12

SEED = f"""
INSERT INTO companies(id, code, name) VALUES (1, 'U1', 'Uyd Firma'), (2, 'U2', 'Uyd Diger');
INSERT INTO suppliers(id, name, supplier_code) VALUES ({A}, 'Uyd Ted A', 'TA'), ({B}, 'Uyd Ted B', 'TB');
INSERT INTO products(id, code, name, unit) VALUES (1, 'P1', 'Uyd Urun 1', 'AD'), (2, 'P2', 'Uyd Urun 2', 'AD');
INSERT INTO purchase_orders(id, order_no, order_type, company_id, supplier_id, approval_date, order_date, currency,
    exchange_rate, rfq_no, rfq_key, internal_req_no, internal_req_key, source) VALUES
    (1, '24', 'PO006', 1, {A}, '2025-03-01', '2025-03-01', 'TRY', 1.0, 'R1', 'R1', 'D1', 'D1', 'SA'),
    (2, '25', 'PO006', 1, {A}, '2025-03-01', '2025-03-01', 'TRY', 1.0, 'R2', 'R2', NULL, NULL, 'SA'),
    (3, '26', 'PO006', 1, {A}, '2025-03-01', '2025-03-01', 'TRY', 1.0, 'R3', 'R3', NULL, NULL, 'SA'),
    (4, '27', 'PO006', 1, {A}, '2025-03-01', '2025-03-01', 'TRY', 1.0, 'R4', 'R4', NULL, NULL, 'SA'),
    (5, '24', 'PO008', 1, {B}, '2025-03-02', '2025-03-02', 'TRY', 1.0, NULL, NULL, NULL, NULL, 'SA');
INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax,
    internal_req_no, internal_req_key) VALUES
    (1, 1, 1, 1, 'AD', 10, 10, 'D1', 'D1'), (2, 2, 1, 1, 'AD', 10, 10, NULL, NULL),
    (3, 3, 1, 1, 'AD', 10, 10, NULL, NULL), (4, 4, 1, 1, 'AD', 10, 10, NULL, NULL),
    (5, 5, 1, 1, 'AD', 10, 10, NULL, NULL), (6, 5, 1, 2, 'AD', 10, 20, NULL, NULL),
    (7, 5, 1, 3, 'AD', 10, 30, NULL, NULL);
INSERT INTO quotes(id, rfq_no, rfq_key, internal_req_no, internal_req_key, supplier_id, company_id, product_id, price,
    quantity, unit, currency, quote_date) VALUES
    -- sipariş 1: doğru teklif dahili no D1 (RFQ no başka); R1 RFQ no'lu teklif BAŞKA dahili talebin (tesadüf)
    (101, 'X9', 'X9', 'D1', 'D1', {B}, 1, 1, 9, 1, 'AD', 'TRY', '2025-02-01'),
    (102, 'R1', 'R1', 'D7', 'D7', {A}, 1, 1, 8, 1, 'AD', 'TRY', '2025-02-01'),
    -- sipariş 2: talep bağı yok; R2 kümesinde siparişin tedarikçisi YOK → doğrulanmaz
    (103, 'R2', 'R2', 'D8', 'D8', {B}, 1, 1, 7, 1, 'AD', 'TRY', '2020-01-01'),
    -- sipariş 3: talep bağı yok; R3 kümesi aynı tedarikçi + kalem ürünü taşıyor → doğrulanır
    (104, 'R3', 'R3', 'D9', 'D9', {A}, 1, 1, 9, 1, 'AD', 'TRY', '2020-01-01'),
    (105, 'R3', 'R3', 'D9', 'D9', {B}, 1, 1, 8, 1, 'AD', 'TRY', '2020-01-01'),
    -- sipariş 4: talep bağı yok; R4 kümesinde aynı tedarikçi var ama kalem ürünü yok → doğrulanmaz
    (106, 'R4', 'R4', 'D10', 'D10', {A}, 1, 2, 9, 1, 'AD', 'TRY', '2020-01-01');
"""


@pytest.fixture
def ac(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript(SEED)
    c.commit()
    c.close()
    return admin_client


def _ana(ac, oid):
    p = ac.get(f"/api/orders/{oid}/process").json()
    k = ac.get(f"/api/orders/{oid}/teklif-karsilastirma").json()
    popup = {h["teklif_id"] for s in k["satirlar"] for h in s["hucreler"].values()}
    return ({q["id"] for q in p["actual_quotes"]}, {q["id"] for q in p["diger_quotes"]}, popup)


# ─── 1. Teklif No yolu yalnız doğrulanmış ve talep bağı yokken ───────────────────────────────────────────────────

def test_talep_bagi_birincil_teklif_no_tesadufu_kazanmaz(ac):
    ana, diger, popup = _ana(ac, 1)
    assert ana == {101} and diger == set()
    assert popup == {101}


def test_teklif_no_kumesinde_siparis_tedarikcisi_yoksa_kullanilmaz(ac):
    assert _ana(ac, 2) == (set(), set(), set())


def test_teklif_no_kumesi_ayni_tedarikci_ve_urun_tasiyorsa_kullanilir(ac):
    ana, diger, popup = _ana(ac, 3)
    assert ana == {104, 105} and diger == set() and popup == {104, 105}


def test_teklif_no_kumesinde_kalem_urunu_yoksa_kullanilmaz(ac):
    assert _ana(ac, 4) == (set(), set(), set())


def test_teklif_no_yolu_tek_yardimci():
    """Kopya kural yok: q.rfq_key ile teklif arayan tek yer teklif_karsilastirma._siparis_teklifleri."""
    kok = pathlib.Path(__file__).resolve().parents[1] / "app"
    yerler = [str(p.relative_to(kok)) for p in kok.rglob("*.py") if re.search(r"\bq\.rfq_key\b", p.read_text("utf-8"))]
    assert yerler == [str(pathlib.Path("services/analytics/teklif_karsilastirma.py"))], yerler


# ─── 2. Pencere eşleşmesi "olası teklif" ─────────────────────────────────────────────────────────────────────────

PENCERE = f"""
INSERT INTO companies(id, code, name) VALUES (1, 'U1', 'Uyd Firma');
INSERT INTO suppliers(id, name) VALUES ({A}, 'Uyd Ted A'), ({B}, 'Uyd Ted B');
INSERT INTO products(id, code, name, unit) VALUES (1, 'P1', 'Uyd Urun 1', 'AD');
INSERT INTO purchase_orders(id, order_no, order_type, company_id, supplier_id, approval_date, order_date, currency,
    exchange_rate, internal_req_no, internal_req_key, source) VALUES
    (1, '30', 'PO006', 1, {A}, '2025-03-01', '2025-03-01', 'TRY', 1.0, 'D1', 'D1', 'SA'),
    (2, '31', 'PO006', 1, {A}, '2025-03-01', '2025-03-01', 'TRY', 1.0, NULL, NULL, 'SA');
INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, internal_req_no,
    internal_req_key) VALUES (1, 1, 1, 1, 'AD', 10, 10, 'D1', 'D1'), (2, 2, 1, 1, 'AD', 10, 10, NULL, NULL);
INSERT INTO quotes(id, internal_req_no, internal_req_key, supplier_id, company_id, product_id, price, quantity, unit,
    currency, quote_date) VALUES
    (1, 'D1', 'D1', {B}, 1, 1, 8, 1, 'AD', 'TRY', '2025-02-01'),
    (2, NULL, NULL, {B}, 1, 1, 7, 1, 'AD', 'TRY', '2025-02-15');
"""


@pytest.fixture
def pc(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript(PENCERE)
    c.commit()
    c.close()
    return admin_client


def test_uyum_pencere_teklifli_sayilmaz_olasi_ayri(pc):
    u = pc.get("/api/analytics/uyum").json()
    b = u["bantlar"]
    kp = b["basis"]["kapsama"]
    assert (kp["n"], kp["olasi"], kp["teklifsiz"]) == (1, 1, 0), kp
    assert b["toplam"]["teklifli_siparis"] == 1
    assert b["toplam"]["olasi_siparis"] == 1
    assert "olası teklif" in b["basis"]["not"]


def _onceki_gun(pc, gun):
    """Tur 42 L1: önceki teklif referansı penceresi (Ayarlar). Fikstürün talepsiz kalemi (sipariş 31) 14 gün önceki
    talepsiz teklife önceki teklif olarak bağlanır; pencere (olası) yolu bu kural DIŞINDA kalan kalem içindir."""
    assert pc.put("/api/settings/onceki_teklif_gun", json={"value": str(gun)}).status_code == 200


def test_tasarruf_talepsiz_kalem_onceki_teklife_baglanir(pc):
    bs = pc.get("/api/quotes/savings").json()["basis"]
    assert bs["matched_by"] == {"talep": 1, "pencere": 0, "onceki": 1}
    assert bs["excluded"]["window_only"] == 0 and bs["onceki_teklif"]["kalem"] == 1


def test_tasarruf_pencere_kalemi_hesaba_girmez(pc):
    _onceki_gun(pc, 13)                      # 14 ve 28 gün önceki teklifler önceki teklif penceresi dışında
    s = pc.get("/api/quotes/savings").json()
    bs = s["basis"]
    assert bs["items_matched"] == 1 and bs["matched_by"]["talep"] == 1
    assert bs["excluded"]["window_only"] == 1
    assert {k["order_id"] for k in s.get("items", [])} <= {1}


def test_teklif_durumu_olasi():
    from app.services.analytics.tasarruf import teklif_durumu
    assert teklif_durumu("window_only") == "olasi"
    assert teklif_durumu(None) == "teklifli"


# ─── 3. Pareto / Kraljic sipariş sayısı ──────────────────────────────────────────────────────────────────────────

def test_pareto_kraljic_order_count_distinct(ac):
    for uc in ("pareto", "kraljic"):
        d = ac.get(f"/api/analytics/{uc}").json()
        rows = d if isinstance(d, list) else (d.get("data") or d.get("rows"))
        r = next(x for x in rows if x["product_id"] == 1)
        assert r["order_count"] == 5, (uc, r)          # 5 sipariş
        assert r["kalem_sayisi"] == 7, (uc, r)         # 7 kalem


# ─── 4. Sipariş kimliği firma + tip + no ─────────────────────────────────────────────────────────────────────────

def test_arama_siparis_firma_ve_tip_tasir(ac):
    d = ac.get("/api/ara", params={"q": "24", "tur": "siparis"}).json()
    sonuc = [s for g in d["gruplar"] for s in g["sonuclar"] if s["hedef"].get("cekmece", {}).get("kind") == "siparis"]
    assert {(s["kimlik"], s["firma_kodu"], s["siparis_tipi"]) for s in sonuc} >= {(1, "U1", "PO006"), (5, "U1", "PO008")}
    assert all("U1" in (s["alt"] or "") for s in sonuc)


def test_bulgu_kanit_siparis_satiri_firma_ve_tip(db_path, admin_client):
    c = sqlite3.connect(db_path)
    c.executescript(SEED)
    c.commit()
    from app.services import bulgular as BG
    c.row_factory = sqlite3.Row
    items = [{"kanit": {"satirlar": [], "_tum": [BG._satir("24", None, None, 1, {"kind": "siparis", "id": 5}),
                                                 BG._satir("x", None, None, 1, {"kind": "urun", "id": 1})]}}]
    BG._siparis_kimligi_ekle(c, items)
    s, u = items[0]["kanit"]["_tum"]
    assert (s["firma_kodu"], s["siparis_tipi"]) == ("U1", "PO008")
    assert "firma_kodu" not in u
    c.close()


def test_teklif_siparis_listesi_firma_ve_tip(admin_client, db_path):
    import tests.test_teklif_liste_kumesi as T
    T._yukle(admin_client)
    gs = admin_client.get("/api/quotes/comparisons").json()
    gs = gs["groups"] if isinstance(gs, dict) and "groups" in gs else gs.get("data", gs)
    w = [g["winner"] for g in gs if g.get("winner")]
    assert w, "kazanan yok"
    for x in w:
        assert [s["id"] for s in x["siparisler"]] == x["order_ids"]
        assert all(s["firma_kodu"] == "01" and "siparis_tipi" in s and s["order_no"] for s in x["siparisler"])


SQL_KARSILASTIRMA = re.compile(r"\border_(no|key)\s*(=|IN\b|LIKE\b|<>|!=)", re.I)


def _atamasiz(metin):
    """UPDATE … SET order_key=? (atama) karşılaştırma değildir: SET bölümü WHERE'e kadar atılır."""
    return re.sub(r"\bSET\b.*?(?=\bWHERE\b|$)", " ", metin, flags=re.I | re.S)


def test_detektor_order_no_karsilastirmasi_firma_kosulsuz_olamaz():
    """SQL metninde order_no / order_key karşılaştırması aynı ifadede company_id koşulu taşımalı (firma + tip + no)."""
    kok = pathlib.Path(__file__).resolve().parents[1] / "app"
    ihlal = []
    for p in kok.rglob("*.py"):
        agac = ast.parse(p.read_text("utf-8"))
        for n in ast.walk(agac):
            if isinstance(n, ast.JoinedStr):
                metin = "".join(v.value for v in n.values if isinstance(v, ast.Constant) and isinstance(v.value, str))
            elif isinstance(n, ast.Constant) and isinstance(n.value, str):
                metin = n.value
            else:
                continue
            if not re.search(r"\b(SELECT|UPDATE|DELETE|WHERE)\b", metin):
                continue
            if SQL_KARSILASTIRMA.search(_atamasiz(metin)) and "company_id" not in metin:
                ihlal.append(f"{p.relative_to(kok)}:{n.lineno}")
    assert not ihlal, ihlal


def test_detektor_kendini_yakalar():
    assert SQL_KARSILASTIRMA.search("SELECT id FROM purchase_orders WHERE order_no=? AND source=?")
    assert not SQL_KARSILASTIRMA.search("SELECT order_no, order_key FROM purchase_orders")
    assert not SQL_KARSILASTIRMA.search(_atamasiz("UPDATE purchase_orders SET order_key=NULL WHERE id=?"))
    assert SQL_KARSILASTIRMA.search(_atamasiz("UPDATE purchase_orders SET x=1 WHERE order_no=?"))


# ─── 5. Tipsiz yüklemede sessiz birleşme yok ─────────────────────────────────────────────────────────────────────

def test_tipsiz_yukleme_celiskili_numara_engellenir(admin_client, db_path):
    from tests.test_t29a_siparis_kimligi import SATIRLAR, TIPSIZ, _yapistir, _sorgu
    for dry in (True, False):
        r = _yapistir(admin_client, SATIRLAR, TIPSIZ, dry_run=dry, beklenen=400)
        assert "Sipariş Tipi sütununu eşleyin: aynı numara 3 farklı siparişte" in str(r), r
    assert _sorgu(db_path, "SELECT COUNT(*) FROM purchase_orders")[0][0] == 0


def test_tipsiz_yukleme_celiskisiz_kabul(admin_client, db_path):
    from tests.test_t29a_siparis_kimligi import SATIRLAR, TIPSIZ, _yapistir, _sorgu
    tek = [SATIRLAR[0], SATIRLAR[1], SATIRLAR[4]]
    _yapistir(admin_client, tek, TIPSIZ)
    assert _sorgu(db_path, "SELECT COUNT(*) FROM purchase_orders")[0][0] == 2


# ─── 6. Taze göz denetimi düzeltmeleri (DENETIM-DUZELTME, KAPI 2026-10-04) ───────────────────────────────────────

ONAY_2 = "UPDATE purchase_orders SET approval_info='1 - Uyd Onayci / 01.03.2025 10:00:00' WHERE id=2"


@pytest.fixture
def pco(pc, db_path):
    """PENCERE + sipariş 2 (yalnız pencere = olası teklif) gerçek onay adımı taşır; sipariş 1 teklifli, onaysız."""
    c = sqlite3.connect(db_path)
    c.execute(ONAY_2)
    c.commit()
    c.close()
    return pc


def test_kontrol_parcasi_olasi_ayri_uyum_ile_ayni(pco):
    """B2/ORTA: olası teklif kalemi kontrol parçasında teklifsiz (yalniz_onayli / ikisi_yok) SAYILMAZ; ayrı 'olasi'
    parçası Uyum olasi_try ile aynı tutar (aynı kapsam)."""
    k = pco.get("/api/analiz/ozet-ek").json()["kontrol"]
    p = k["parcalar"]
    assert p["olasi"] == {"tutar_try": 10.0, "kalem": 1}, p
    assert p["yalniz_onayli"]["tutar_try"] == 0 and p["ikisi_yok"]["tutar_try"] == 0, p
    assert p["yalniz_teklifli"]["tutar_try"] == 10.0
    u = pco.get("/api/analytics/uyum").json()["bantlar"]["toplam"]
    assert u["olasi_try"] == p["olasi"]["tutar_try"]
    assert u["teklifsiz_try"] == p["yalniz_onayli"]["tutar_try"] + p["ikisi_yok"]["tutar_try"]


def test_kural_disi_olasi_teklifi_teklifsiz_saymaz(pco):
    r = pco.get("/api/yonetici/kural-disi").json()
    assert r["status"] == "hesaplandi", r
    assert r["teklifsiz"]["tutar_try"] == 0 and r["ikisi_yok"]["tutar_try"] == 0
    assert r["olasi"] == {"tutar_try": 10.0, "kalem": 1}
    assert [x["order_id"] for x in r["rows"]] == [1]          # yalnız teklifli-onaysız; olası (2) kural dışı değil


def test_firma_icgoru_yalniz_olasi_teklifte_kilitlemez(admin_client, db_path):
    """B2/DÜŞÜK: firmada teklifli kalem yok, yalnız olası teklif var → Uyum hesaplar; içgörü de 'hiçbir satır
    bağlanamadı' demez (aynı kilit koşulu)."""
    c = sqlite3.connect(db_path)
    c.executescript(PENCERE)
    c.execute("DELETE FROM order_items WHERE id = 1")
    c.execute("DELETE FROM purchase_orders WHERE id = 1")
    c.commit()
    c.close()
    u = admin_client.get("/api/analytics/uyum").json()["bantlar"]
    assert u["status"] == "hesaplandi", u["reason"]
    f = next(i for i in admin_client.get("/api/icgoru/firma/1").json()["items"] if i["key"] == "teklifsiz_pay")
    assert f["status"] != "hesaplanamaz" and "hiçbir satır" not in str(f.get("reason")), f
    assert f.get("value") == 0, f                              # olası teklif teklifsiz değil
    assert "olası" in str(f.get("basis")), f


def test_tasarruf_matched_by_eslesme_yolu_olasi_ayri(pc):
    """matched_by eşleşme yollarıdır (toplamı items_matched); olası teklif kalemi ayrı alanda (olasi_teklif.kalem)."""
    _onceki_gun(pc, 13)
    bs = pc.get("/api/quotes/savings").json()["basis"]
    assert bs["matched_by"] == {"talep": 1, "pencere": 0, "onceki": 0}
    assert sum(bs["matched_by"].values()) == bs["items_matched"]
    assert bs["olasi_teklif"]["kalem"] == 1 == bs["excluded"]["window_only"]


# B6: çelişki karşılaştırması normalleştirilmiş değerle (ham metin değil)

class _Kimlik:
    def firma_bak(self, kod):
        return None


B6_ESLEME = {"order_no": 0, "company_code": 1, "supplier_name": 2, "order_date": 3}


def _b6(*satirlar):
    from app.services.importer import tipsiz_siparis_cakisma_kontrol
    tipsiz_siparis_cakisma_kontrol(_Kimlik(), [list(s) for s in satirlar], B6_ESLEME)


def test_b6_yalniz_tarih_farki_engellenir():
    """Tarih ölçütünü kilitler: aynı tedarikçi, farklı gün → ayrı belge (ölçüt silinirse bu test KIRMIZI)."""
    from app.services.importer import TipsizSiparisCakismasi
    with pytest.raises(TipsizSiparisCakismasi):
        _b6(("100", "U1", "Uyd Ted A", "05.01.2026"), ("100", "U1", "Uyd Ted A", "06.01.2026"))


def test_b6_yalniz_tedarikci_farki_engellenir():
    from app.services.importer import TipsizSiparisCakismasi
    with pytest.raises(TipsizSiparisCakismasi):
        _b6(("100", "U1", "Uyd Ted A", "05.01.2026"), ("100", "U1", "Uyd Ted B", "05.01.2026"))


@pytest.mark.parametrize("a, b", [
    (("Uyd Ted A", "05.01.2026"), ("Uyd Ted A", "5.01.2026")),            # gün başı sıfır
    (("Uyd Ted A", "05.01.2026"), ("Uyd Ted A", "2026-01-05")),           # biçim farkı, aynı gün
    (("Uyd Ted A", "05.01.2026"), ("Uyd Ted A", "__dt__")),               # tarih hücresi ↔ metin
    (("çamkıya uyd", "05.01.2026"), ("ÇAMKIYA UYD", "05.01.2026")),       # Türkçe i/ı büyük-küçük
    (("Uyd İlker Ted", "05.01.2026"), ("uyd ilker ted", "05.01.2026")),   # i ↔ İ
    (("Uyd  Ted   A", "05.01.2026"), ("Uyd Ted A", "05.01.2026")),        # iç boşluk
])
def test_b6_normallestirilmis_esitlik_yanlis_pozitif_degil(a, b):
    import datetime
    t = lambda v: datetime.datetime(2026, 1, 5) if v == "__dt__" else v
    _b6(("100", "U1", a[0], t(a[1])), ("100", "U1", b[0], t(b[1])))
