"""Rapor motoru (Tur 5 D3b) — beyaz liste, SQL enjeksiyonu, pivot/ara toplam/para birimi doğruluğu, firma ve sütun
yetkisi, paylaşılan rapor (alıcının yetkisiyle), şema (migrate idempotent + geri dönüşte korunur).
Veriler uydurma; firma/tedarikçi adları gerçek değildir."""
import io
import json
import sqlite3

import openpyxl
import pytest
from fastapi.testclient import TestClient

from test_firma_yetki_detektor import A, B, SUP_B, _giris, _izleyici_ac, _seed, _sizinti


def _run(c, tanim=None, **kw):
    params = dict(kw)
    if tanim is not None:
        params["tanim"] = json.dumps(tanim)
    return c.get("/api/raporlar/calistir", params=params)


# ── Para birimi tohumu: TRY, EUR (kurlu), USD (kur yok), tutarı boş kalem ────────────────────────────────

@pytest.fixture
def para(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'K1', 'Firma Bir'), (2, 'K2', 'Firma Iki');
        INSERT INTO suppliers(id, name, supplier_code) VALUES (1, 'Ted Bir', 'T1'), (2, 'Ted Iki', 'T2');
        INSERT INTO products(id, code, name) VALUES (1, 'U1', 'Urun Bir'), (2, 'U2', 'Urun Iki');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate,
                                    order_type) VALUES
            (1, 'S-1', 1, 1, '2025-01-10', 'TRY', 1.0, 'PO001'),
            (2, 'S-2', 1, 2, '2025-02-10', 'EUR', 30.0, 'PO001'),
            (3, 'S-3', 2, 1, '2025-02-15', 'USD', NULL, 'PO002'),
            (4, 'S-4', 2, 2, '2025-04-05', 'TL', 1.0, 'PO002'),
            (5, 'S-5', 1, 1, '2025-04-20', '', NULL, NULL);
        INSERT INTO order_items(order_id, product_id, quantity, amount_excl_tax, delivery_status) VALUES
            (1, 1, 1, 100, 'OK'), (1, 2, 1, 50, 'Hiç'),
            (2, 1, 1, 10, 'OK'),
            (3, 2, 1, 5, 'OK'),
            (4, 1, 1, 200, NULL), (4, 2, 1, NULL, 'OK'),
            (5, 2, 1, 40, 'OK');
    """)
    c.commit()
    c.close()
    return admin_client


def test_katalog_yalniz_beyaz_liste(para):
    from app.services.rapor_motoru import _BD_MEASURES     # Tur 41 A: motorun beyaz listesi (Keşfet + teklif ölçüleri)
    from app.services.capabilities import KAPILI_DIMS, STANDARD_DIMS
    k = para.get("/api/raporlar/katalog").json()
    assert {d["dim"] for d in k["boyutlar"]} == set(STANDARD_DIMS) - set(KAPILI_DIMS)
    assert "tesis" not in {b["key"] for b in k["tabanlar"]}     # kapı kapalı: tesis tabanı sunulmaz
    from app.services.rapor_motoru import MIKTAR_OLCULER     # Tur 41 B: motorun yerel ek beyaz listesi (miktar ölçüleri)
    assert {o["key"] for o in k["olculer"] if not o["kilitli"]} == set(_BD_MEASURES) | set(MIKTAR_OLCULER)
    assert [t["key"] for t in k["tabanlar"] if not t["kilitli"]] == ["kalem", "siparis", "urun", "tedarikci", "firma",
                                                                     "teklif", "talep"]   # Tur 41: talep EK
    assert all("sonraki tur" in o["kilitli"] for o in k["olculer"] if o["kilitli"])
    # Tur 5 G3: teklif tabanı açık, KENDİ beyaz listesiyle; kural yokken kapsam dışı işareti yok
    from app.services.rapor_motoru import TEKLIF_BOYUTLAR, TEKLIF_OLCULER
    assert {d["dim"] for d in k["teklif"]["boyutlar"]} == set(TEKLIF_BOYUTLAR) - {"tesis"} == {
        "firma", "tedarikci", "urun", "para_birimi", "ay", "talep_no"}
    assert {o["key"] for o in k["teklif"]["olculer"]} == set(TEKLIF_OLCULER)
    assert not set(TEKLIF_OLCULER) & set(_BD_MEASURES)
    assert "kapsam_disi" not in next(t for t in k["tabanlar"] if t["key"] == "teklif")


def test_para_birimi_ayri_kur_yok_haric(para):
    r = _run(para, {"taban": "firma", "olculer": ["harcama", "kalem_sayisi"]})
    assert r.status_code == 200, r.text
    b = r.json()
    # TL: 100+50 (TRY) + 10×30 (EUR) + 200 (TL) + 40 (boş = TRY) = 690; USD kur yok → hariç; tutarı boş kalem hariç
    assert b["toplam"]["degerler"]["harcama"] == pytest.approx(690)
    assert b["dayanak"]["kur_yok"] == 1 and b["dayanak"]["tutar_bos"] == 1 and b["dayanak"]["kalem"] == 7
    pb = {p["para_birimi"]: p for p in b["para_birimleri"]}
    assert pb["TL"]["tutar"] == pytest.approx(390) and pb["TL"]["kur_yok"] == 0
    assert pb["EUR"]["tutar"] == pytest.approx(10) and pb["EUR"]["tl"] == pytest.approx(300)
    assert pb["USD"]["tutar"] == pytest.approx(5) and pb["USD"]["tl"] is None and pb["USD"]["kur_yok"] == 1
    firmalar = {s["hucreler"]["firma"]: s["degerler"]["harcama"] for s in b["satirlar"]}
    assert firmalar == {"Firma Bir": pytest.approx(490), "Firma Iki": pytest.approx(200)}
    assert b["dayanak"]["yetki"].startswith("alıcının veri yetkisiyle")


def test_pivot_toplamlari_duz_liste_toplamina_esit(para):
    duz = _run(para, {"taban": "firma"}).json()
    r = _run(para, {"taban": "firma", "pivot": {"satir": "firma", "sutun": "ay", "deger": "harcama"}}).json()
    p = r["pivot"]
    assert p["toplam"] == pytest.approx(duz["toplam"]["degerler"]["harcama"])
    assert sum(s["toplam"] for s in p["satirlar"]) == pytest.approx(p["toplam"])
    assert sum(c["toplam"] for c in p["sutunlar"] if c["toplam"] is not None) == pytest.approx(p["toplam"])
    for s in p["satirlar"]:
        assert sum(h for h in s["hucreler"] if h is not None) == pytest.approx(s["toplam"])
    # hücre None = o kesişimde veri yok (0 değil)
    assert None in p["satirlar"][0]["hucreler"] or None in p["satirlar"][1]["hucreler"]
    assert {x["para_birimi"] for x in p["para_birimleri"]} == {"TL", "EUR", "USD"}


def test_grup_ara_toplami_satirlarin_toplami_ve_oran_toplanmaz(para):
    b = _run(para, {"taban": "tedarikci", "gruplar": ["firma"], "olculer": ["harcama", "otif"]}).json()
    gruplar = [s for s in b["satirlar"] if s["tur"] == "grup"]
    assert [g["etiket"] for g in gruplar] == ["Firma Bir", "Firma Iki"]          # TL büyükten küçüğe (X3)
    # ara toplam = altındaki satırların toplamı
    blok, son = {}, None
    for s in b["satirlar"]:
        if s["tur"] == "grup":
            son = s["etiket"]
            blok[son] = (s, [])
        else:
            blok[son][1].append(s)
    for g, satirlar in blok.values():
        assert sum(x["degerler"]["harcama"] or 0 for x in satirlar) == pytest.approx(g["degerler"]["harcama"])
    # OTIF grup düzeyinde kalemlerden (ortalamaların ortalaması değil): Firma Bir 4 bilinen kalemin 3'ü OK
    assert blok["Firma Bir"][0]["degerler"]["otif"] == pytest.approx(75.0)
    assert b["dayanak"]["toplanabilir"] == {"harcama": True, "otif": False}


def test_karsilastirma_c1_c2_ve_veri_yoksa_fark_cizilmez(para):
    k = {"c1": {"bas": "2025-01-01", "bit": "2025-02-28"}, "c2": {"bas": "2025-04-01", "bit": "2025-04-30"}}
    b = _run(para, {"taban": "firma", "karsilastirma": k}).json()["karsilastirma"]
    assert b["kilit"] is None
    assert b["toplam"]["c1"] == pytest.approx(450) and b["toplam"]["c2"] == pytest.approx(240)
    assert b["toplam"]["fark"] == pytest.approx(-210)
    satir = {s["etiket"]: s for s in b["satirlar"]}
    assert satir["Firma Iki"]["c1"] is None and satir["Firma Iki"]["fark"] is None   # Ç1'de veri yok → fark yok
    bos = {"c1": {"bas": "2024-01-01", "bit": "2024-12-31"}, "c2": {"bas": "2025-01-01", "bit": "2025-12-31"}}
    b = _run(para, {"taban": "firma", "karsilastirma": bos}).json()["karsilastirma"]
    assert b["kilit"] and "veri yok" in b["kilit"]
    assert b["toplam"]["fark"] is None and all(s["fark"] is None for s in b["satirlar"])


def test_excel_dayanak_sayfasi_ve_toplam(para):
    r = para.get("/api/raporlar/excel", params={"tanim": json.dumps({"taban": "tedarikci", "gruplar": ["firma"]})})
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    wb = openpyxl.load_workbook(io.BytesIO(r.content), data_only=True)   # Toplam formül: hesaplanmış değeri okunur
    assert wb.sheetnames == ["Rapor", "Ara toplamlar", "Dayanak", "Açıklamalar"]      # T63-E: kısa başlık → tam ad → açıklama
    satirlar = list(wb["Rapor"].iter_rows(values_only=True))
    assert satirlar[-1][0] == "Toplam" and satirlar[-1][-2] == pytest.approx(690)
    notlar = " ".join(str(v) for row in wb["Dayanak"].iter_rows(values_only=True) for v in row if v)
    assert "Kur yok 1 kalem" in notlar and "alıcının veri yetkisiyle" in notlar


# ── Beyaz liste dışı = 400 ────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("tanim", [
    {"taban": "teklif", "olculer": ["harcama"]}, {"taban": "users"}, {"olculer": ["onceki_alim_pct"]}, {"olculer": ["yok"]},
    {"gruplar": ["yok"]}, {"gruplar": ["alan:olmayan"]}, {"gruplar": ["firma", "firma"]},
    {"gruplar": ["firma", "ay", "tedarikci", "para_birimi", "siparis_tipi"]}, {"siralama": {"alan": "po.id"}}, {"siralama": {"yon": "yukari"}},
    {"siralama": {"alan": "olcu:kalem_sayisi"}}, {"pivot": {"satir": "firma", "sutun": "firma"}},
    {"pivot": {"satir": "firma", "sutun": "yok"}}, {"suzgec": {"f": ["yok:1"]}}, {"suzgec": {"f": ["tedarikci:abc"]}},
    {"bilinmeyen": 1}, {"limit": 0}, {"limit": 999999}, {"donem": {"bas": "2025-13-01", "bit": "2025-12-31"}},
    {"karsilastirma": {"c1": {"bas": "2025-01-01", "bit": "2025-01-31"}}}, [], "metin",
])
def test_beyaz_liste_disi_400(para, tanim):
    r = _run(para, tanim)
    assert r.status_code == 400, r.text


# ── Grafik seçimi (Tur 5 G2): kayıtlı tanımda saklanır, beyaz liste dışı 400; motor sonucu değişmez ─────

@pytest.mark.parametrize("grafik", ["pasta", "CUBUK", "cubuk ", "", "radar"])
def test_grafik_beyaz_liste_disi_400(para, grafik):
    assert _run(para, {"grafik": grafik}).status_code == 400
    assert para.post("/api/raporlar", json={"name": "g", "tanim": {"grafik": grafik}}).status_code == 400


def test_grafik_kayitli_tanimda_saklanir_ve_sonucu_degistirmez(para, db_path):
    t = {"taban": "firma", "pivot": {"satir": "firma", "sutun": "ay"}}
    duz = _run(para, t).json()
    for g in ("cubuk", "cizgi", "yigilmis", "isi"):
        r = _run(para, {**t, "grafik": g})
        assert r.status_code == 200, r.text
        j = r.json()
        assert j["tanim"]["grafik"] == g
        assert (j["satirlar"], j["toplam"], j["pivot"]) == (duz["satirlar"], duz["toplam"], duz["pivot"])
    assert duz["tanim"]["grafik"] is None
    r = para.post("/api/raporlar", json={"name": "G", "tanim": {**t, "grafik": "isi"}})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert r.json()["tanim"]["grafik"] == "isi"
    ham = json.loads(sqlite3.connect(db_path).execute("SELECT definition FROM saved_reports WHERE id = ?", (rid,)).fetchone()[0])
    assert ham["grafik"] == "isi"
    r = para.put(f"/api/raporlar/{rid}", json={"tanim": {**t, "grafik": None}})
    assert r.status_code == 200 and r.json()["tanim"]["grafik"] is None
    r = para.put(f"/api/raporlar/{rid}", json={"tanim": {**t, "grafik": "cubuk"}})
    assert [x["tanim"]["grafik"] for x in para.get("/api/raporlar").json()] == ["cubuk"]


def test_tanim_json_degil_400(para):
    assert para.get("/api/raporlar/calistir", params={"tanim": "{bozuk"}).status_code == 400


# ── SQL ENJEKSİYONU: her parametrede kötü girdi → 400 ya da etkisiz; kötü metin SQL metnine asla girmez ──

KOTU = ["firma; DROP TABLE users; --", "harcama) FROM users --", "x' OR '1'='1", "1 UNION SELECT password_hash FROM users",
        "c.name, (SELECT password_hash FROM users)", "alan:x\") FROM users --", "(SELECT 1)"]


class _Casus:
    """sqlite bağlantısı vekili: çalıştırılan SQL METİNLERİNİ toplar (parametreler ayrı)."""
    def __init__(self, conn, kayit):
        self._c, self._k = conn, kayit

    def execute(self, sql, *a):
        self._k.append(sql)
        return self._c.execute(sql, *a)

    def __getattr__(self, ad):
        return getattr(self._c, ad)


@pytest.fixture
def casus(monkeypatch):
    from app.routers import raporlar
    kayit = []
    gercek = raporlar.get_db
    monkeypatch.setattr(raporlar, "get_db", lambda: _Casus(gercek(), kayit))
    return kayit


def _yerlestir(yol, deger):
    tanimlar = {
        "taban": {"taban": deger},
        "grup": {"gruplar": [deger]},
        "grup_alan": {"gruplar": ["alan:" + deger]},
        "olcu": {"olculer": [deger]},
        "siralama_alan": {"siralama": {"alan": deger}},
        "siralama_olcu": {"siralama": {"alan": "olcu:" + deger}},
        "siralama_yon": {"siralama": {"yon": deger}},
        "pivot_satir": {"pivot": {"satir": deger, "sutun": "ay"}},
        "pivot_sutun": {"pivot": {"satir": "firma", "sutun": deger}},
        "pivot_deger": {"pivot": {"satir": "firma", "sutun": "ay", "deger": deger}},
        "suzgec_alan": {"suzgec": {"f": [deger + ":1"]}},
        "suzgec_serbest": {"suzgec": {"f": ["alan:" + deger + ":1"]}},
        "suzgec_yil": {"suzgec": {"yil": deger}},
        "suzgec_firma": {"suzgec": {"firma": deger}},
        "tarih": {"donem": {"bas": deger, "bit": "2025-12-31"}},
        "karsilastirma_tarih": {"karsilastirma": {"c1": {"bas": deger, "bit": "2025-01-31"},
                                                  "c2": {"bas": "2025-02-01", "bit": "2025-02-28"}}},
        "karsilastirma_olcu": {"karsilastirma": {"c1": {"bas": "2025-01-01", "bit": "2025-01-31"},
                                                 "c2": {"bas": "2025-02-01", "bit": "2025-02-28"}, "olcu": deger}},
    }
    return tanimlar[yol]


YOLLAR = ["taban", "grup", "grup_alan", "olcu", "siralama_alan", "siralama_olcu", "siralama_yon", "pivot_satir",
          "pivot_sutun", "pivot_deger", "suzgec_alan", "suzgec_serbest", "suzgec_yil", "suzgec_firma", "tarih",
          "karsilastirma_tarih", "karsilastirma_olcu"]


@pytest.mark.parametrize("yol", YOLLAR)
def test_sql_enjeksiyonu_ad_parametreleri_400_ve_sqla_girmez(para, db_path, casus, yol):
    for kotu in KOTU:
        r = _run(para, _yerlestir(yol, kotu))
        assert r.status_code == 400, (yol, kotu, r.status_code, r.text)
        assert not any(kotu in sql for sql in casus), (yol, kotu)
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM users").fetchone()[0] >= 1
    assert c.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0] == 5
    c.close()
    assert para.get("/api/auth/me").status_code == 200


@pytest.mark.parametrize("kotu", KOTU)
def test_sql_enjeksiyonu_suzgec_degeri_etkisiz(para, db_path, casus, kotu):
    """Metin süzgeç DEĞERİ parametredir: kötü değer hiçbir kayda uymaz (0 kalem), SQL metnine girmez."""
    from app.filters import deger_kacir
    for alan in ("evrak_tipi", "talep_eden", "birim"):
        r = _run(para, {"taban": "kalem", "suzgec": {"f": [f"{alan}:{deger_kacir(kotu)}"]}})
        assert r.status_code == 200, r.text
        assert r.json()["dayanak"]["kalem"] == 0
        assert not any(kotu in sql for sql in casus)
    assert sqlite3.connect(db_path).execute("SELECT COUNT(*) FROM users").fetchone()[0] >= 1


def test_sql_enjeksiyonu_rapor_id_ve_kayit_adi(para, db_path):
    assert para.get("/api/raporlar/calistir", params={"rapor_id": "1 OR 1=1"}).status_code == 422
    r = para.post("/api/raporlar", json={"name": "x'); DROP TABLE users; --", "tanim": {"taban": "firma"}})
    assert r.status_code == 200 and r.json()["name"] == "x'); DROP TABLE users; --"
    assert sqlite3.connect(db_path).execute("SELECT COUNT(*) FROM users").fetchone()[0] >= 1


# ── Firma yetkisi + sütun kuralı ──────────────────────────────────────────────────────────────────────

@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    _izleyici_ac(admin_client, "izle_a", [A])
    from app.main import app
    izleyici = TestClient(app)
    _giris(izleyici, "izle_a", "Gecici-1234", "Izleyici-A-2026")
    return admin_client, izleyici


def test_izleyici_b_firmasini_hicbir_tanimla_goremez(ortam):
    from test_firma_yetki_detektor import RAPOR_TANIMLARI
    admin, izleyici = ortam
    for t in RAPOR_TANIMLARI:
        r = _run(izleyici, t)
        assert r.status_code in (200, 400), (t, r.text)
        assert _sizinti(r) == [], (t, _sizinti(r))
    assert _run(izleyici, {"taban": "firma", "suzgec": {"firma": B}}).status_code == 400
    # izleyici toplamı = yalnız A (1000 + 500); yönetici B'yi görür (detektör körleşmemiş)
    assert _run(izleyici, {"taban": "firma"}).json()["toplam"]["degerler"]["harcama"] == pytest.approx(1500)
    assert _run(admin, {"taban": "firma"}).json()["toplam"]["degerler"]["harcama"] > 1_000_000


def test_sutun_kurali_rapor_motorunda_uygulanir(admin_client, db_path):
    from test_firma_yetki_detektor import _sutun_izleyici
    izleyici = _sutun_izleyici(admin_client, db_path, "sutun_r", None, True,
                               [{"field": "talep_eden", "values": ["Ali"]}])
    b = _run(izleyici, {"taban": "siparis", "gruplar": ["firma"]}).json()
    assert {s["hucreler"]["siparis_no"] for s in b["satirlar"] if s["tur"] == "satir"} == {"A-SIPARIS-1", "A-SIPARIS-2"}
    assert b["toplam"]["degerler"]["harcama"] == pytest.approx(1500)


def test_paylasilan_rapor_alicinin_yetkisiyle(ortam):
    admin, izleyici = ortam
    t = {"taban": "tedarikci", "gruplar": ["firma"], "suzgec": {"f": [f"tedarikci:{SUP_B}|2"]}}
    r = admin.post("/api/raporlar", json={"name": "Paylasilan", "tanim": t, "shared": True})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert admin.post("/api/raporlar", json={"name": "Gizli", "tanim": {"taban": "firma"}}).status_code == 200
    ra = _run(admin, rapor_id=rid).json()
    assert ra["toplam"]["degerler"]["harcama"] > 1_000_000                  # sahip B'yi görür
    liste = izleyici.get("/api/raporlar").json()
    assert [x["name"] for x in liste] == ["Paylasilan"]                     # paylaşılmayan görünmez
    assert liste[0]["dropped"] == 1 and _sizinti_json(liste) == []          # B tedarikçisi ayıklandı, adı sızmaz
    ri = _run(izleyici, rapor_id=rid)
    assert ri.status_code == 200 and _sizinti(ri) == []
    assert ri.json()["toplam"]["degerler"]["harcama"] == pytest.approx(500)   # yalnız ortak tedarikçinin A kalemi
    gizli = next(x["id"] for x in admin.get("/api/raporlar").json() if x["name"] == "Gizli")
    assert _run(izleyici, rapor_id=gizli).status_code == 404
    assert izleyici.put(f"/api/raporlar/{rid}", json={"name": "ele gecir"}).status_code == 403
    assert izleyici.delete(f"/api/raporlar/{rid}").status_code == 403
    assert izleyici.delete(f"/api/raporlar/{gizli}").status_code == 404
    assert next(x for x in admin.get("/api/raporlar").json() if x["id"] == rid)["last_run_at"] is not None


def test_paylasilan_rapor_web_yolunda_dusen_suzgec_uyarisi(ortam):
    """Tur 5 B1: web raporu HEP `tanim`+`rapor_id` ile açar (oluşturucu, Excel bağlantısı). Alıcının yetkisi dışında
    kalıp düşen süzgeç uyarısı bu dalda da ekrana ve Excel "Dayanak"ına gelir; sahipte uyarı yok; ad sızmaz."""
    admin, izleyici = ortam
    t = {"taban": "tedarikci", "gruplar": ["firma"], "suzgec": {"f": [f"tedarikci:{SUP_B}|2"]}}
    rid = admin.post("/api/raporlar", json={"name": "Web yolu", "tanim": t, "shared": True}).json()["id"]
    uyari = "Yetkiniz dışındaki ya da bulunamayan 1 süzgeç uygulanmadı"
    x = next(r for r in izleyici.get("/api/raporlar").json() if r["id"] == rid)
    assert x["warnings"] == [uyari]
    ri = _run(izleyici, x["tanim"], rapor_id=rid)                 # web'in gönderdiği biçim
    assert ri.status_code == 200 and _sizinti(ri) == []
    assert ri.json()["uyarilar"] == [uyari]
    assert _run(izleyici, {**x["tanim"], "taban": "kalem"}, rapor_id=rid).json()["uyarilar"] == [uyari]  # düzenlenmiş
    assert _run(izleyici, x["tanim"]).json()["uyarilar"] == []     # rapor kimliği yoksa serbest çalıştırma
    assert _run(admin, t, rapor_id=rid).json()["uyarilar"] == []  # sahipte düşen yok
    e = izleyici.get("/api/raporlar/excel", params={"tanim": json.dumps(x["tanim"]), "rapor_id": rid})
    assert e.status_code == 200
    notlar = " ".join(str(v) for row in openpyxl.load_workbook(io.BytesIO(e.content))["Dayanak"].iter_rows(
        values_only=True) for v in row if v)
    assert uyari in notlar and _sizinti_json(notlar) == []


def _sizinti_json(x):
    s = json.dumps(x, ensure_ascii=False)
    return [m for m in ("GIZLI-B", "9999999999", "777777") if m in s]


def test_rapor_kaydet_guncelle_sil_ve_ayni_ad_409(para):
    r = para.post("/api/raporlar", json={"name": "R1", "tanim": {"taban": "kalem", "gruplar": ["firma"],
                                                                 "suzgec": {"firma": 1, "f": ["tedarikci:2"]}}})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert r.json()["tanim"]["suzgec"] == {"firma": 1, "yil": None, "f": ["tedarikci:2"]}
    assert para.post("/api/raporlar", json={"name": "R1", "tanim": {}}).status_code == 409
    assert para.post("/api/raporlar", json={"name": "R2", "tanim": {"taban": "users"}}).status_code == 400
    r = para.put(f"/api/raporlar/{rid}", json={"tanim": {"taban": "urun"}, "shared": True})
    assert r.json()["taban"] == "urun" and r.json()["shared"] is True
    assert para.delete(f"/api/raporlar/{rid}").status_code == 200
    assert para.get("/api/raporlar").json() == []


# ── Şema ─────────────────────────────────────────────────────────────────────────────────────────────

def test_migrate_idempotent_ve_veriyi_korur(para, db_path):
    from app import database
    assert para.post("/api/raporlar", json={"name": "R", "tanim": {}}).status_code == 200
    c = sqlite3.connect(db_path)
    database._migrate(c); database._migrate(c)
    c.commit()
    cols = [r[1] for r in c.execute("PRAGMA table_info(saved_reports)")]
    assert cols == ["id", "user_id", "name", "base", "definition", "shared", "last_run_at", "created_at", "updated_at"]
    assert c.execute("SELECT COUNT(*) FROM saved_reports").fetchone()[0] == 1
    c.close()
    database.init_db()
    assert len(para.get("/api/raporlar").json()) == 1


def test_rapor_geri_donuste_korunur_ve_kullanici_silinince_duser(para, db_path):
    from app.services.backup import PRESERVED_TABLES
    assert "saved_reports" in PRESERVED_TABLES
    elle = para.post("/api/settings/backups").json()["name"]
    assert para.post("/api/raporlar", json={"name": "yedekten sonra", "tanim": {}}).status_code == 200
    assert para.post(f"/api/settings/backups/{elle}/restore").status_code == 200
    assert [v["name"] for v in para.get("/api/raporlar").json()] == ["yedekten sonra"]
    uid = _izleyici_ac(para, "gecici")
    c = sqlite3.connect(db_path)
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("INSERT INTO saved_reports(user_id, name, base, definition) VALUES (?, 'g', 'firma', '{}')", (uid,))
    c.commit(); c.close()
    assert para.delete(f"/api/auth/users/{uid}").status_code == 200
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM saved_reports WHERE user_id = ?", (uid,)).fetchone()[0] == 0
    c.close()


# ── Düzeltme turu (denetim D3b): tip karışıklığı, büyük sayı, uzun metin → 400 (500 ASLA) ────────────────

TIP_KOTU = [["kalem"], [{"a": 1}], {"a": 1}, True, 10 ** 30, -(10 ** 30), 1.5, "x" * 7000, None]
_K_GECERLI = {"c1": {"bas": "2025-01-01", "bit": "2025-01-31"}, "c2": {"bas": "2025-02-01", "bit": "2025-02-28"}}
TIP_YOLLARI = {
    "tanim": lambda v: v,
    "taban": lambda v: {"taban": v},
    "gruplar": lambda v: {"gruplar": v},
    "grup": lambda v: {"gruplar": [v]},
    "olculer": lambda v: {"olculer": v},
    "olcu": lambda v: {"olculer": [v]},
    "suzgec": lambda v: {"suzgec": v},
    "suzgec_firma": lambda v: {"suzgec": {"firma": v}},
    "suzgec_yil": lambda v: {"suzgec": {"yil": v}},
    "suzgec_f": lambda v: {"suzgec": {"f": v}},
    "suzgec_f_oge": lambda v: {"suzgec": {"f": [v]}},
    "donem": lambda v: {"donem": v},
    "donem_bas": lambda v: {"donem": {"bas": v, "bit": "2025-12-31"}},
    "karsilastirma": lambda v: {"karsilastirma": v},
    "karsilastirma_c1": lambda v: {"karsilastirma": {**_K_GECERLI, "c1": v}},
    "karsilastirma_olcu": lambda v: {"karsilastirma": {**_K_GECERLI, "olcu": v}},
    "siralama": lambda v: {"siralama": v},
    "siralama_alan": lambda v: {"siralama": {"alan": v}},
    "siralama_yon": lambda v: {"siralama": {"yon": v}},
    "pivot": lambda v: {"pivot": v},
    "pivot_satir": lambda v: {"pivot": {"satir": v, "sutun": "ay"}},
    "pivot_sutun": lambda v: {"pivot": {"satir": "firma", "sutun": v}},
    "pivot_deger": lambda v: {"pivot": {"satir": "firma", "sutun": "ay", "deger": v}},
    "limit": lambda v: {"limit": v},
    "grafik": lambda v: {"grafik": v},
}
# null yalnız normal biçimde null taşıyan isteğe bağlı alanlarda "yok" demektir (200); başka her yerde 400
# Tur 51-A: `limit` de — varsayılan satır sınırı yok; normal biçim `limit: null` (= tüm satırlar) saklanır
BOS_OLUR = {"suzgec_firma", "suzgec_yil", "donem", "karsilastirma", "karsilastirma_olcu", "pivot", "pivot_deger",
            "grafik", "limit"}


@pytest.mark.parametrize("yol", list(TIP_YOLLARI))
def test_tip_karisikligi_buyuk_sayi_uzun_metin_400(para, db_path, yol):
    """Her tanım yolunda liste/nesne/bool/null/kesirli/64-bit dışı tamsayı/7000 karakter → hem çalıştırmada hem
    kayıtta 400 (sunucu hatası TestClient'ta istisna olarak düşer, yani 500 testi kırar)."""
    for v in TIP_KOTU:
        if v is None and yol in BOS_OLUR:
            continue
        t = TIP_YOLLARI[yol](v)
        r = _run(para, t) if t is not None else para.get("/api/raporlar/calistir", params={"tanim": "null"})
        assert r.status_code == 400, (yol, repr(v)[:40], r.status_code, r.text[:200])
        if isinstance(t, dict):
            r = para.post("/api/raporlar", json={"name": "tip", "tanim": t})
            assert r.status_code == 400, (yol, repr(v)[:40], "POST", r.status_code, r.text[:200])
    assert para.get("/api/raporlar").json() == []
    assert sqlite3.connect(db_path).execute("SELECT COUNT(*) FROM users").fetchone()[0] >= 1


@pytest.mark.parametrize("yol", sorted(BOS_OLUR))
def test_bos_olur_alanlarda_null_varsayilan(para, yol):
    assert _run(para, TIP_YOLLARI[yol](None)).status_code == 200


def test_denetcinin_bes_yolu_400(para):
    """Denetim D3b B1–B3'ün birebir yolları (hepsi önce 500 veriyordu)."""
    for t in ({"taban": ["kalem"]}, {"taban": {}}, {"siralama": {"yon": ["azalan"]}},
              {"siralama": {"yon": {"a": 1}}}, {"suzgec": {"firma": 10 ** 30}}):
        assert _run(para, t).status_code == 400, t
        assert para.post("/api/raporlar", json={"name": "b", "tanim": t}).status_code == 400, t
    rid = para.post("/api/raporlar", json={"name": "gercek", "tanim": {}}).json()["id"]
    buyuk = 10 ** 30
    assert _run(para, rapor_id=buyuk).status_code == 400
    assert para.get("/api/raporlar/excel", params={"rapor_id": buyuk}).status_code == 400
    assert para.put(f"/api/raporlar/{buyuk}", json={"name": "x"}).status_code == 400
    assert para.delete(f"/api/raporlar/{buyuk}").status_code == 400
    assert para.put(f"/api/raporlar/{2 ** 63}", json={"name": "x"}).status_code == 400
    assert para.delete(f"/api/raporlar/{2 ** 63 - 1}").status_code == 404        # sınırın içi: yok = 404
    assert _run(para, rapor_id=rid).status_code == 200


def test_derin_ic_ice_json_400(para):
    assert para.get("/api/raporlar/calistir", params={"tanim": "[" * 3000 + "]" * 3000}).status_code == 400
    assert para.get("/api/raporlar/calistir", params={"tanim": '{"a":' * 1300 + "1" + "}" * 1300}).status_code == 400


# ── B9: yeşil kalan mutasyonlar için test (parametre sırası · kalemsiz sayacı · pivot sütun tavanı) ──────

def test_serbest_alan_grubu_ve_suzgec_parametre_sirasi(ortam):
    """İç sorgunun (serbest alan JSON yolu) ve süzgecin (yıl, firma, evrak) parametreleri AYRI sırada bağlanır:
    ters sırada JSON yolu yerine yıl değeri gider ve sonuç bozulur (M5)."""
    admin, _ = ortam
    t = {"taban": "kalem", "gruplar": ["alan:serbest"], "suzgec": {"firma": A, "yil": 2025, "f": ["evrak_tipi:PO001"]},
         "pivot": {"satir": "alan:serbest", "sutun": "ay", "deger": "harcama"}}
    b = _run(admin, t)
    assert b.status_code == 200, b.text
    b = b.json()
    gruplar = {s["etiket"]: s["degerler"]["harcama"] for s in b["satirlar"] if s["tur"] == "grup"}
    assert gruplar == {"a-deger": pytest.approx(1000), "(boş)": pytest.approx(500)}
    assert b["toplam"]["degerler"]["harcama"] == pytest.approx(1500)
    p = {s["etiket"]: s["toplam"] for s in b["pivot"]["satirlar"]}
    assert p == {"a-deger": pytest.approx(1000), "(boş)": pytest.approx(500)}
    assert [c["etiket"] for c in b["pivot"]["sutunlar"]] == ["2025-03", "2025-04"]


def test_kalemsiz_siparis_sayaci_suzgece_uyar(para, db_path):
    """Kalemsiz sipariş sayacı raporun süzgecini (firma, yıl, evrak, dönem) izler — süzgeçsiz sayılmaz (M6)."""
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate,
                                    order_type) VALUES
            (6, 'S-6', 1, 1, '2025-03-01', 'TRY', 1.0, 'PO001'),
            (7, 'S-7', 2, 1, '2025-03-01', 'TRY', 1.0, 'PO002'),
            (8, 'S-8', 2, 1, '2024-03-01', 'TRY', 1.0, 'PO002');""")
    c.commit()
    c.close()

    def k(s, **kw):
        return _run(para, {"taban": "firma", "suzgec": s, **kw}).json()["dayanak"]["kalemsiz_siparis"]
    assert k({}) == 3
    assert k({"yil": 2025}) == 2
    assert k({"firma": 1}) == 1
    assert k({"f": ["evrak_tipi:PO002"]}) == 2
    assert k({"firma": 2, "yil": 2025}) == 1
    assert k({}, donem={"bas": "2025-01-01", "bit": "2025-12-31"}) == 2


def test_pivot_sutun_tavani(para, monkeypatch):
    """Pivot sütunu tavanı (M7; Tur 42: ret değil KES): firma × ay üç ay sütunu verir; tavan 2 → ilk 2 sütun +
    kesilen_sutun 1, toplamlar tümünden (genel toplam tavansızla aynı); tavan 3 → 3 sütun, kesilen 0."""
    from app.services import rapor_motoru
    t = {"taban": "firma", "pivot": {"satir": "firma", "sutun": "ay"}}
    monkeypatch.setattr(rapor_motoru, "PIVOT_SUTUN_EN_COK", 3)
    tam = _run(para, t).json()["pivot"]
    assert len(tam["sutunlar"]) == 3 and tam["kesilen_sutun"] == 0
    monkeypatch.setattr(rapor_motoru, "PIVOT_SUTUN_EN_COK", 2)
    r = _run(para, t)
    assert r.status_code == 200, r.text
    p = r.json()["pivot"]
    assert [c["anahtar"] for c in p["sutunlar"]] == [c["anahtar"] for c in tam["sutunlar"]][:2]
    assert p["kesilen_sutun"] == 1 and p["sutun_siniri"] == 2
    assert p["toplam"] == tam["toplam"] and [s["toplam"] for s in p["satirlar"]] == [s["toplam"] for s in tam["satirlar"]]


# ── B7: kayıt motorla AYNI kapıdan geçer ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("tanim", [
    {"pivot": {"satir": "x' OR 1=1--", "sutun": "ay"}}, {"pivot": {"satir": "firma", "sutun": "yok"}},
    {"pivot": {"satir": "firma", "sutun": "alan:olmayan"}}, {"gruplar": ["alan:olmayan"]},
    {"suzgec": {"firma": 999}}, {"suzgec": {"f": ["alan:olmayan:1"]}},
])
def test_kayit_calismayacak_tanimi_reddeder(para, tanim):
    assert _run(para, tanim).status_code == 400
    assert para.post("/api/raporlar", json={"name": "k", "tanim": tanim}).status_code == 400
    rid = para.post("/api/raporlar", json={"name": "iyi", "tanim": {}}).json()["id"]
    assert para.put(f"/api/raporlar/{rid}", json={"tanim": tanim}).status_code == 400
    assert _run(para, rapor_id=rid).status_code == 200


def test_kayit_olmayan_kimlik_suzgecini_reddeder(para):
    """Olmayan tedarikçi kimliği çalıştırmada boş süzgeçtir (0 kalem); kayıtta kodla saklanamayacağı için 400."""
    t = {"suzgec": {"f": ["tedarikci:999"]}}
    assert _run(para, t).json()["dayanak"]["kalem"] == 0
    assert para.post("/api/raporlar", json={"name": "k", "tanim": t}).status_code == 400


# ── B6: paylaşılan raporda alıcının göremediği serbest alan adı listelenmez ─────────────────────────────

def test_paylasilan_raporda_gorunmeyen_boyut_ayiklanir(ortam):
    admin, izleyici = ortam
    t = {"taban": "kalem", "gruplar": ["alan:gizli_b_alan", "firma"],
         "pivot": {"satir": "alan:gizli_b_alan", "sutun": "ay", "deger": "harcama"}}
    r = admin.post("/api/raporlar", json={"name": "Gizli boyut", "tanim": t, "shared": True})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert r.json()["tanim"]["gruplar"] == ["alan:gizli_b_alan", "firma"]         # sahip kendi tanımını görür
    liste = izleyici.get("/api/raporlar").json()
    assert "gizli_b_alan" not in json.dumps(liste) and _sizinti_json(liste) == []
    x = liste[0]
    assert x["tanim"]["gruplar"] == ["firma"] and x["tanim"]["pivot"] is None and x["dropped"] == 2
    assert any("2 boyut" in w for w in x["warnings"])
    ri = _run(izleyici, rapor_id=rid)
    assert ri.status_code == 200 and _sizinti(ri) == [] and "gizli_b_alan" not in ri.text
    assert [g["dim"] for g in ri.json()["gruplar"]] == ["firma"]
    sahip = _run(admin, rapor_id=rid).json()
    assert [g["dim"] for g in sahip["gruplar"]] == ["alan:gizli_b_alan", "firma"] and sahip["pivot"]


# ── B8: son çalıştırma yalnız sahibin (başarılı) çalıştırmasıyla ───────────────────────────────────────

def test_son_calistirma_yalniz_sahipte_ve_basarida(ortam, db_path):
    admin, izleyici = ortam
    rid = admin.post("/api/raporlar", json={"name": "Son", "tanim": {"taban": "firma"}, "shared": True}).json()["id"]

    def son():
        c = sqlite3.connect(db_path)
        try:
            return c.execute("SELECT last_run_at FROM saved_reports WHERE id = ?", (rid,)).fetchone()[0]
        finally:
            c.close()
    assert son() is None
    assert _run(izleyici, rapor_id=rid).status_code == 200
    assert _run(izleyici, {"taban": "kalem"}, rapor_id=rid).status_code == 200
    assert izleyici.get("/api/raporlar/excel", params={"rapor_id": rid}).status_code == 200
    assert son() is None                                                      # alıcı sahibin kaydını değiştirmez
    assert _run(admin, {"taban": "users"}, rapor_id=rid).status_code == 400           # biçimde düşer
    assert _run(admin, {"gruplar": ["alan:olmayan"]}, rapor_id=rid).status_code == 400  # motorda düşer
    assert son() is None                                                      # başarısız çalıştırma işlenmez
    r = _run(admin, {"taban": "kalem"}, rapor_id=rid)                         # oluşturucu: güncel tanım + rapor
    assert r.status_code == 200 and r.json()["ad"] == "Son" and r.json()["taban"]["key"] == "kalem"
    assert son() is not None
    assert next(x for x in izleyici.get("/api/raporlar").json() if x["id"] == rid)["last_run_at"] == son()


# ── Şüpheler: Ç1/Ç2 dönem başına kur yok; harcamanın kayıt sayısı kur yoku ayrı sayar ────────────────────

def test_karsilastirma_donem_basina_kur_yok_ve_n(para):
    k = {"c1": {"bas": "2025-01-01", "bit": "2025-02-28"}, "c2": {"bas": "2025-04-01", "bit": "2025-04-30"}}
    tp = _run(para, {"taban": "firma", "karsilastirma": k}).json()["karsilastirma"]["toplam"]
    # Ç1: 4 kalem (USD kur yok 1 → TL toplamına 3 kalem); Ç2: 3 kalem (tutarı boş 1 → 2)
    assert (tp["kalem_c1"], tp["n_c1"], tp["kur_yok_c1"]) == (4, 3, 1)
    assert (tp["kalem_c2"], tp["n_c2"], tp["kur_yok_c2"]) == (3, 2, 0)


def test_harcama_kayit_sayisi_kur_yoku_ayri_sayar(para):
    b = _run(para, {"taban": "firma", "gruplar": ["firma"], "pivot": {"satir": "firma", "sutun": "ay"}}).json()
    # 7 kalem: USD kur yok 1 + tutarı boş 1 → TL toplamına giren 5
    assert b["toplam"]["n"]["harcama"] == 5 and b["toplam"]["kur_yok"] == 1 and b["dayanak"]["kur_yok"] == 1
    grup = {s["etiket"]: s for s in b["satirlar"] if s["tur"] == "grup"}
    assert (grup["Firma Iki"]["kalem"], grup["Firma Iki"]["n"]["harcama"], grup["Firma Iki"]["kur_yok"]) == (3, 1, 1)
    assert b["pivot"]["n"] == 5


# ══ Tur 5 G3: TEKLİF TABANI ═════════════════════════════════════════════════════════════════════════════
# Tohum (uydurma): T-1 iki TL teklif; T-2 iki EUR teklif, teklifin KENDİ kuru 30 → çevrilir; T-3 EUR teklif, kendi kuru
# yok; S-6/S-7 EUR siparişlerinin KALEMİ yok → sipariş kuru dizininde (M.teklif_kurlari, kalem kuru) yer almaz → kur yok;
# T-9 USD teklif, kuru yok → kur yok; talep no'suz, tedarikçisiz, fiyatı boş teklif → tutar boş (0 sayılmaz).
# Tur 91-B sipariş kuru yedeği (kalemli sipariş, ±7 gün): test_rapor_duzeltme (Ted Uc 4400).
# Rapor düzeltme madde 4: teklif TL'si teklifin kendi kuruyla (T30A, sipariş çekmecesi karşılaştırmasıyla aynı);
# eskiden bağlı siparişin kuru (kopya SQL). Sayılar aynı kalsın diye T-2 tekliflerine kendi kuru (30) yazıldı.

@pytest.fixture
def teklif(para, db_path):
    c = sqlite3.connect(db_path)
    c.executescript("""
        UPDATE purchase_orders SET internal_req_no = 'T-2' WHERE id = 2;
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate,
                                    internal_req_no) VALUES
            (6, 'S-6', 1, 1, '2025-05-01', 'EUR', 31.0, 'T-3'), (7, 'S-7', 1, 2, '2025-05-02', 'EUR', 32.0, 'T-3');
        INSERT INTO quotes(internal_req_no, supplier_id, company_id, product_id, price, quantity, currency, quote_date)
        VALUES ('T-1', 1, 1, 1, 10, 2, 'TRY', '2025-01-05'), ('T-1', 2, 1, 1, 12, 2, 'TL', '2025-01-06'),
               ('T-2', 1, 1, 2, 1, 5, 'EUR', '2025-02-01'), ('T-2', 2, 1, 2, 2, 5, 'eur ', '2025-02-02'),
               ('T-3', 1, 1, 2, 1, 1, 'EUR', '2025-05-03'),
               ('T-9', 2, 2, 2, 3, 1, 'USD', '2025-02-03'), ('  ', NULL, 2, 1, NULL, 1, 'TRY', '2026-03-01');
        UPDATE quotes SET exchange_rate = 30.0 WHERE internal_req_no = 'T-2';
    """)
    c.commit()
    c.close()
    return para


TEKLIF_TUM = ["teklif_sayisi", "teklif_tedarikci_sayisi", "teklif_tutari"]


def test_teklif_tabani_olculer_kur_ve_para_birimi(teklif):
    r = _run(teklif, {"taban": "teklif", "olculer": TEKLIF_TUM})
    assert r.status_code == 200, r.text
    b = r.json()
    t = b["toplam"]
    assert t["degerler"]["teklif_sayisi"] == 7 and t["degerler"]["teklif_tedarikci_sayisi"] == 2
    # TL: 20 + 24 (TL) + 5×30 + 10×30 (T-2 EUR, teklif kuru) = 494; T-3 ve T-9 (teklif kuru yok) kur yok
    assert t["degerler"]["teklif_tutari"] == pytest.approx(494)
    assert t["n"]["teklif_tutari"] == 4 and t["n"]["teklif_tedarikci_sayisi"] == 6 and t["kur_yok"] == 2
    assert t["siparis"] is None and b["kayit_birimi"] == "teklif"
    d = b["dayanak"]
    assert (d["teklif"], d["kur_yok"], d["tutar_bos"], d["tedarikcisiz"], d["talep_nosuz"], d["doviz_teklif"]) == \
        (7, 2, 1, 1, 1, 4)
    assert d["kur_kurali"].startswith("kur: kıyas günündeki sipariş kuru")  # Tur 91-D: önce sipariş günü kuru
    assert d["siparis"] is None and d["supheli_teklif"] == 0 and d["supheli_tutar"] == {}
    pb = {p["para_birimi"]: p for p in b["para_birimleri"]}
    assert pb["TL"]["tutar"] == pytest.approx(44) and pb["TL"]["kalem"] == 3 and pb["TL"]["tutar_bos"] == 1
    assert pb["EUR"]["tutar"] == pytest.approx(16) and pb["EUR"]["tl"] == pytest.approx(450) and pb["EUR"]["kur_yok"] == 1
    assert pb["USD"]["tutar"] == pytest.approx(3) and pb["USD"]["tl"] is None and pb["USD"]["kur_yok"] == 1
    assert len([s for s in b["satirlar"] if s["tur"] == "satir"]) == 7


def test_teklif_gruplari_firma_talep_ay_ve_veri_yok_sifir_degil(teklif):
    b = _run(teklif, {"taban": "teklif", "gruplar": ["firma", "talep_no"], "olculer": ["teklif_tutari", "teklif_sayisi"],
                      "siralama": {"alan": "etiket", "yon": "artan"}}).json()
    g0 = {s["etiket"]: s for s in b["satirlar"] if s["tur"] == "grup" and s["seviye"] == 0}
    assert g0["Firma Bir"]["degerler"] == {"teklif_tutari": pytest.approx(494), "teklif_sayisi": 5}
    # Firma İki'nin hiçbir teklifi TL'ye çevrilemiyor: tutar "veri yok" (None), 0 DEĞİL; kur yok sayılır
    assert g0["Firma Iki"]["degerler"] == {"teklif_tutari": None, "teklif_sayisi": 2} and g0["Firma Iki"]["kur_yok"] == 1
    g1 = {s["etiket"] for s in b["satirlar"] if s["tur"] == "grup" and s["seviye"] == 1}
    assert g1 == {"K1 · T-1", "K1 · T-2", "K1 · T-3", "K2 · T-9", "(boş)"}
    ay = _run(teklif, {"taban": "teklif", "gruplar": ["ay"], "suzgec": {"yil": 2025}}).json()
    assert {s["etiket"]: s["degerler"]["teklif_sayisi"] for s in ay["satirlar"] if s["tur"] == "grup"} == \
        {"2025-01": 2, "2025-02": 3, "2025-05": 1}
    don = _run(teklif, {"taban": "teklif", "donem": {"bas": "2025-02-01", "bit": "2025-02-28"},
                        "suzgec": {"firma": 1}}).json()
    assert don["toplam"]["degerler"]["teklif_sayisi"] == 2


def test_teklif_10x_suphe_tutardan_haric_sayida_var(teklif, db_path):
    """KAPI takip kararı 1: icgoru 10× kuralı (ürün + para birimi medyanı, görünür kapsam). Şüpheli teklif teklif sayısına
    girer; TRY, para birimi tutarı ve ara toplamlara GİRMEZ; dayanakta "10× şüphe N teklif · X" (para birimi başına)."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO quotes(internal_req_no, supplier_id, company_id, product_id, price, quantity, currency, quote_date) "
              "VALUES ('T-1', 1, 1, 1, 1000, 1, 'TRY', '2025-01-07')")    # U1 TL medyanı 12 → 1000/12 > 10
    c.commit()
    c.close()
    b = _run(teklif, {"taban": "teklif", "gruplar": ["firma"], "olculer": TEKLIF_TUM}).json()
    t, d = b["toplam"], b["dayanak"]
    assert t["degerler"]["teklif_sayisi"] == 8 and t["degerler"]["teklif_tutari"] == pytest.approx(494)
    assert t["supheli"] == 1 and t["kur_yok"] == 2 and t["n"]["teklif_tutari"] == 4
    assert (d["supheli_teklif"], d["supheli_tutar"], d["tutar_bos"], d["kur_yok"]) == (1, {"TL": 1000}, 1, 2)
    assert "10×" in d["suphe_kurali"] and "medyan" in d["suphe_kurali"]
    pb = {p["para_birimi"]: p for p in b["para_birimleri"]}
    assert pb["TL"]["tutar"] == pytest.approx(44) and pb["TL"]["kalem"] == 4 and pb["TL"]["supheli"] == 1
    assert pb["TL"]["supheli_tutar"] == pytest.approx(1000) and pb["TL"]["tutar_bos"] == 1
    g = {s["etiket"]: s for s in b["satirlar"] if s["tur"] == "grup"}
    assert g["Firma Bir"]["degerler"]["teklif_tutari"] == pytest.approx(494) and g["Firma Bir"]["supheli"] == 1
    sat = [s for s in b["satirlar"] if s["tur"] == "satir" and s["hucreler"]["fiyat"] == 1000]
    assert len(sat) == 1 and sat[0]["degerler"]["teklif_tutari"] is None and sat[0]["hucreler"]["tutar"] == 1000
    # şüphe görünür kapsamın medyanından: dar dönem süzgeci teklifi "temiz" yapmaz
    dar = _run(teklif, {"taban": "teklif", "donem": {"bas": "2025-01-07", "bit": "2025-01-07"},
                        "olculer": ["teklif_tutari"]}).json()
    assert dar["toplam"]["degerler"]["teklif_tutari"] is None and dar["dayanak"]["supheli_teklif"] == 1
    e = teklif.get("/api/raporlar/excel", params={"tanim": json.dumps({"taban": "teklif"})})
    notlar = " ".join(str(v) for row in openpyxl.load_workbook(io.BytesIO(e.content))["Dayanak"].iter_rows(
        values_only=True) for v in row if v)
    assert "10× şüphe 1 teklif · TL 1000" in notlar



def test_teklif_iki_teklifli_10x_grup_belirsiz_tutardan_haric(teklif, db_path):
    """KAPI şüphe kuralı kararı: 2 teklifli grupta (ürün 2, TL) 5 ve 500 → medyan (252,5) kuralı 500'ü "temiz" sayıp
    TRY'ye katıyordu. Yeni: ikisi de "10× belirsiz (az örnek)" — teklif sayısında VAR, TRY / para birimi tutarı /
    ara toplam DIŞINDA, dayanakta ayrı sayaç + tutar; şüpheli sayacına KARIŞMAZ. <10× iki teklif (T-1 TL 10/12,
    T-2 EUR 1/2) etkilenmez."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO quotes(internal_req_no, supplier_id, company_id, product_id, price, quantity, currency, quote_date) "
              "VALUES ('T-5', 1, 1, 2, 5, 1, 'TRY', '2025-03-01'), ('T-5', 2, 1, 2, 500, 1, 'TL', '2025-03-02')")
    c.commit()
    c.close()
    b = _run(teklif, {"taban": "teklif", "gruplar": ["firma"], "olculer": TEKLIF_TUM}).json()
    t, d = b["toplam"], b["dayanak"]
    assert t["degerler"]["teklif_sayisi"] == 9 and t["degerler"]["teklif_tutari"] == pytest.approx(494)
    assert (t["supheli"], t["belirsiz"], t["kur_yok"], t["n"]["teklif_tutari"]) == (0, 2, 2, 4)
    assert (d["supheli_teklif"], d["supheli_tutar"]) == (0, {})
    assert (d["belirsiz_teklif"], d["belirsiz_tutar"]) == (2, {"TL": 505})
    assert "10× belirsiz (az örnek)" in d["suphe_kurali"]
    pb = {p["para_birimi"]: p for p in b["para_birimleri"]}
    assert pb["TL"]["tutar"] == pytest.approx(44) and pb["TL"]["kalem"] == 5
    assert (pb["TL"]["belirsiz"], pb["TL"]["belirsiz_tutar"], pb["TL"]["supheli"]) == (2, 505, 0)
    assert pb["EUR"]["belirsiz"] == 0 and pb["EUR"]["tutar"] == pytest.approx(16)
    g = {s["etiket"]: s for s in b["satirlar"] if s["tur"] == "grup"}
    assert g["Firma Bir"]["degerler"]["teklif_tutari"] == pytest.approx(494) and g["Firma Bir"]["belirsiz"] == 2
    sat = [s for s in b["satirlar"] if s["tur"] == "satir" and s["hucreler"]["fiyat"] in (5, 500)]
    assert len(sat) == 2 and all(s["degerler"]["teklif_tutari"] is None and s["belirsiz"] == 1 for s in sat)
    assert sorted(s["hucreler"]["tutar"] for s in sat) == [5, 500]
    e = teklif.get("/api/raporlar/excel", params={"tanim": json.dumps({"taban": "teklif"})})
    notlar = " ".join(str(v) for row in openpyxl.load_workbook(io.BytesIO(e.content))["Dayanak"].iter_rows(
        values_only=True) for v in row if v)
    assert "10× şüphe 0 teklif · 10× belirsiz (az örnek) 2 kayıt · TL 505" in notlar


def test_teklif_uc_teklifli_grup_medyan_kurali_aynen(teklif, db_path):
    """Üçüncü teklif (6 TL) gelince grup ≥3: medyan 6 → 500 şüpheli, 5 ve 6 temiz (belirsiz yok)."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO quotes(internal_req_no, supplier_id, company_id, product_id, price, quantity, currency, quote_date) "
              "VALUES ('T-5', 1, 1, 2, 5, 1, 'TRY', '2025-03-01'), ('T-5', 2, 1, 2, 500, 1, 'TL', '2025-03-02'), "
              "('T-5', 1, 1, 2, 6, 1, 'TL', '2025-03-03')")
    c.commit()
    c.close()
    d = _run(teklif, {"taban": "teklif", "olculer": ["teklif_tutari"]}).json()
    assert d["toplam"]["degerler"]["teklif_tutari"] == pytest.approx(494 + 11)
    assert (d["dayanak"]["supheli_teklif"], d["dayanak"]["supheli_tutar"]) == (1, {"TL": 500})
    assert (d["dayanak"]["belirsiz_teklif"], d["dayanak"]["belirsiz_tutar"]) == (0, {})

def test_teklif_dokumu_yoksa_sayilar_veri_yok(para):
    b = _run(para, {"taban": "teklif", "olculer": TEKLIF_TUM}).json()
    assert b["toplam"]["degerler"] == {k: None for k in TEKLIF_TUM} and "teklif dökümü" in b["veri_yok"]


def test_teklif_excel_ekranla_ayni(teklif):
    t = {"taban": "teklif", "gruplar": ["para_birimi"], "olculer": ["teklif_tutari", "teklif_sayisi"]}
    ekran = _run(teklif, t).json()
    r = teklif.get("/api/raporlar/excel", params={"tanim": json.dumps(t)})
    assert r.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(r.content), data_only=True)   # Toplam formül: hesaplanmış değeri okunur
    rows = list(wb["Rapor"].iter_rows(values_only=True))
    # B5 (rapor düzeltme): kayıt sütunu "Kayıt sayısı" (T63-E EK-2: "(n)" Açıklamalar'da) — ölçü "Teklif sayısı" ile
    # aynı başlık iki kez olmaz
    assert rows[0][-1] == "Kayıt sayısı" and "Teklif sayısı" in rows[0] and rows[-1][0] == "Toplam"
    assert rows[-1][-2:] == (ekran["toplam"]["degerler"]["teklif_sayisi"], ekran["toplam"]["kalem"])
    assert rows[-1][-3] == pytest.approx(ekran["toplam"]["degerler"]["teklif_tutari"])
    notlar = " ".join(str(v) for row in wb["Dayanak"].iter_rows(values_only=True) for v in row if v)
    assert "Kur yok 2 teklif" in notlar and "tutar boş 1 teklif" in notlar and "TL/TRY teklif tutarı" in notlar


@pytest.mark.parametrize("tanim", [
    {"taban": "teklif", "olculer": ["harcama"]}, {"taban": "teklif", "olculer": ["teklif_sayisi", "otif"]},
    {"taban": "kalem", "olculer": ["teklif_sayisi"]}, {"taban": "firma", "olculer": ["teklif_tutari"]},
    {"taban": "teklif", "gruplar": ["kategori"]}, {"taban": "teklif", "gruplar": ["alan:serbest"]},
    {"taban": "teklif", "gruplar": ["siparis_tipi"]}, {"taban": "kalem", "gruplar": ["talep_no"]},
    {"taban": "teklif", "siralama": {"alan": "olcu:harcama"}},
    {"taban": "teklif", "pivot": {"satir": "firma", "sutun": "ay"}},
    {"taban": "teklif", "karsilastirma": _K_GECERLI},
    {"taban": "teklif", "suzgec": {"f": ["evrak_tipi:PO001"]}},
    {"taban": "teklif", "gruplar": ["firma", "firma"]}, {"taban": "teklif", "suzgec": {"firma": 999}},
])
def test_teklif_tip_karisikligi_ve_beyaz_liste_disi_400(teklif, tanim):
    assert _run(teklif, tanim).status_code == 400, tanim
    assert teklif.post("/api/raporlar", json={"name": "k", "tanim": tanim}).status_code == 400, tanim


TEKLIF_YOLLARI = [y for y in YOLLAR if y != "taban"]


@pytest.mark.parametrize("yol", TEKLIF_YOLLARI)
def test_teklif_sql_enjeksiyonu_her_parametre_400_ve_sqla_girmez(teklif, db_path, casus, yol):
    for kotu in KOTU:
        t = {**_yerlestir(yol, kotu), "taban": "teklif"}
        r = _run(teklif, t)
        assert r.status_code == 400, (yol, kotu, r.status_code, r.text)
        assert not any(kotu in sql for sql in casus), (yol, kotu)
    assert _run(teklif, {"taban": "teklif"}).status_code == 200 and casus     # casus SQL'i gerçekten görüyor
    assert sqlite3.connect(db_path).execute("SELECT COUNT(*) FROM quotes").fetchone()[0] == 7


@pytest.mark.parametrize("yol", [y for y in TIP_YOLLARI if y not in ("tanim", "taban")])
def test_teklif_tip_karisikligi_buyuk_sayi_uzun_metin_400(teklif, yol):
    for v in TIP_KOTU:
        if v is None and yol in BOS_OLUR:
            continue
        t = {**TIP_YOLLARI[yol](v), "taban": "teklif"}
        assert _run(teklif, t).status_code == 400, (yol, repr(v)[:40])
        assert teklif.post("/api/raporlar", json={"name": "tip", "tanim": t}).status_code == 400, (yol, repr(v)[:40])


def test_teklif_sayisi_quotes_ucuyla_ayni_ve_izleyici_yalniz_a(ortam):
    """Teklif sayısı = /api/quotes dayanağındaki teklif sayısı (yönetici ve firma kısıtlı izleyici); izleyici B
    teklifini hiçbir teklif tanımıyla göremez, B firması süzgeci 400."""
    from test_firma_yetki_detektor import RAPOR_TANIMLARI
    admin, izleyici = ortam
    for c, beklenen in ((admin, 5), (izleyici, 2)):    # Tur 43 S43: tohuma ortak üründe B teklifi (+1, yalnız yönetici görür)
        q = c.get("/api/quotes/comparisons").json()["basis"]["quotes_total"]
        r = _run(c, {"taban": "teklif"}).json()
        assert r["toplam"]["degerler"]["teklif_sayisi"] == q == beklenen
    teklif_tanimlari = [x for x in RAPOR_TANIMLARI if x.get("taban") == "teklif"]
    assert len(teklif_tanimlari) >= 3                                          # detektör teklif tabanını geziyor
    for t in teklif_tanimlari:
        r = _run(izleyici, t)
        assert r.status_code in (200, 400) and _sizinti(r) == [], (t, _sizinti(r))
    assert _run(izleyici, {"taban": "teklif", "suzgec": {"firma": B}}).status_code == 400
    assert _run(admin, {"taban": "teklif", "olculer": ["teklif_tutari"]}).json()["toplam"]["degerler"][
        "teklif_tutari"] > 1_000_000                                               # detektör körleşmemiş


def test_teklif_sutun_kurali_kapsam_disi_sifir_degil(kapali_tablolar, admin_client, db_path):
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    from test_firma_yetki_detektor import _sutun_izleyici
    izleyici = _sutun_izleyici(admin_client, db_path, "sutun_t", [A], False, [{"field": "evrak_tipi", "values": ["PO001"]}])
    t = {"taban": "teklif", "gruplar": ["firma"], "olculer": TEKLIF_TUM}
    b = _run(izleyici, t).json()
    assert b["kapsam_disi"]["tur"] == "teklif" and "kapsamıyor" in b["kapsam_disi"]["neden"]
    assert b["toplam"]["degerler"] == {k: None for k in TEKLIF_TUM} and b["toplam"]["kalem"] is None
    assert b["satirlar"] == [] and b["para_birimleri"] is None and b["dayanak"]["kapsam_disi"] == b["kapsam_disi"]
    k = izleyici.get("/api/raporlar/katalog").json()
    assert next(x for x in k["tabanlar"] if x["key"] == "teklif")["kapsam_disi"]["tur"] == "teklif"
    e = izleyici.get("/api/raporlar/excel", params={"tanim": json.dumps(t)})
    notlar = " ".join(str(v) for row in openpyxl.load_workbook(io.BytesIO(e.content))["Dayanak"].iter_rows(
        values_only=True) for v in row if v)
    assert "kapsamıyor" in notlar and "teklif yok" in notlar and "0 değil" in notlar
    assert "kapsam dışı: teklif, talep, cari" in notlar                             # veri yetkisi satırı
    # kural taşımayan yönetici aynı tanımda sayı görür (kapsam dışı yok)
    a = _run(admin_client, t).json()
    assert "kapsam_disi" not in a and a["toplam"]["degerler"]["teklif_sayisi"] == 5   # Tur 43 S43 tohum +1


def test_teklif_paylasilan_rapor_alicinin_yetkisiyle(kapali_tablolar, ortam, db_path):
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    admin, izleyici = ortam
    t = {"taban": "teklif", "gruplar": ["talep_no", "tedarikci"], "olculer": ["teklif_sayisi", "teklif_tutari"],
         "suzgec": {"firma": B}}
    r = admin.post("/api/raporlar", json={"name": "Teklif B", "tanim": t, "shared": True})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    sahip = _run(admin, rapor_id=rid).json()
    assert sahip["toplam"]["degerler"]["teklif_sayisi"] == 3                     # sahip B tekliflerini görür (S43 tohum +1)
    x = next(y for y in izleyici.get("/api/raporlar").json() if y["id"] == rid)
    assert x["dropped"] == 1 and x["tanim"]["gruplar"] == ["talep_no", "tedarikci"] and _sizinti_json(x) == []
    ri = _run(izleyici, x["tanim"], rapor_id=rid)
    assert ri.status_code == 200 and _sizinti(ri) == []
    assert ri.json()["toplam"]["degerler"]["teklif_sayisi"] == 2 and ri.json()["uyarilar"]   # yalnız A + uyarı
    from test_firma_yetki_detektor import _kural_ver
    from app.main import app
    uid = _izleyici_ac(admin, "sutun_p", None, tum=True)
    _kural_ver(admin, uid, [{"field": "evrak_tipi", "values": ["PO001"]}])
    kural = TestClient(app)
    _giris(kural, "sutun_p", "Gecici-1234", "Sutun-Izleyici-26")
    rk = _run(kural, rapor_id=rid).json()
    assert rk["kapsam_disi"]["tur"] == "teklif" and rk["toplam"]["degerler"]["teklif_sayisi"] is None


def test_teklif_dovizli_belirsiz_kur_yoktan_ayri_sayilir(teklif, db_path):
    """G4 (4): dövizli ve bağlı siparişi olmayan (kursuz) iki teklif aynı ürün + USD grubunda 10×'u aşar → ikisi de
    "10× belirsiz". Hariç nedenleri AYRIK: belirsiz teklif "kur yok" sayacına GİRMEZ (kur yok yalnız T-3 ve T-9 kalır);
    TRY toplamı ve teklif sayısı buna göre."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO quotes(internal_req_no, supplier_id, company_id, product_id, price, quantity, currency, quote_date) "
              "VALUES ('T-8', 1, 2, 1, 1, 1, 'USD', '2025-06-01'), ('T-8', 2, 2, 1, 50, 1, 'USD', '2025-06-02')")
    c.commit()
    c.close()
    b = _run(teklif, {"taban": "teklif", "gruplar": ["para_birimi"], "olculer": TEKLIF_TUM}).json()
    t, d = b["toplam"], b["dayanak"]
    assert t["degerler"]["teklif_sayisi"] == 9 and t["degerler"]["teklif_tutari"] == pytest.approx(494)
    assert (t["kur_yok"], t["belirsiz"], t["supheli"]) == (2, 2, 0)
    assert (d["kur_yok"], d["belirsiz_teklif"], d["belirsiz_tutar"]) == (2, 2, {"USD": 51})
    pb = {p["para_birimi"]: p for p in b["para_birimleri"]}
    assert (pb["USD"]["kalem"], pb["USD"]["kur_yok"], pb["USD"]["belirsiz"], pb["USD"]["belirsiz_tutar"]) == (3, 1, 2, 51)
    assert pb["USD"]["tutar"] == pytest.approx(3)             # yalnız T-9 (kursuz ama belirsiz değil)
    g = {s["etiket"]: s for s in b["satirlar"] if s["tur"] == "grup"}
    assert (g["USD"]["kur_yok"], g["USD"]["belirsiz"]) == (1, 2)


# ══ Tur 5 g5: hariç sayaçları AYRIK (B1) + şüphe referans kümesi rolden bağımsız (k4) ══════════════════════════

def _haric_toplami(d) -> int:
    return d["tutar_bos"] + d["supheli_teklif"] + d["belirsiz_teklif"] + d["kur_yok"]


def test_teklif_hariç_sayaclari_ayrik_toplami_haric_tutulana_esit(teklif, db_path):
    """KAPI g5 B1: tutarı BOŞ dövizli teklif (fiyat 0 / fiyat NULL, bağlı siparişi yok) yalnız "tutar boş" sayılır,
    "kur yok"a GİRMEZ. Eskiden iki kez sayılıyordu (gerçek kopyada dayanak 802 ≠ hariç 800). Değişmez: tüm hariç
    sayaçlarının toplamı = teklif − dahil (TL toplamına giren); para birimi satırları ve Excel notu aynı sayıyı söyler."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO quotes(internal_req_no, supplier_id, company_id, product_id, price, quantity, currency, quote_date) "
              "VALUES ('T-7', 1, 1, 2, 0, 3, 'EUR', '2025-06-01'), ('T-7', 2, 1, 2, NULL, 3, 'EUR', '2025-06-02'), "
              "('T-7', 2, 1, 1, 5, 0, 'USD', '2025-06-03')")
    c.commit()
    c.close()
    b = _run(teklif, {"taban": "teklif", "gruplar": ["para_birimi"], "olculer": TEKLIF_TUM}).json()
    d, t = b["dayanak"], b["toplam"]
    assert (d["teklif"], d["tutar_bos"], d["kur_yok"], d["supheli_teklif"], d["belirsiz_teklif"]) == (10, 4, 2, 0, 0)
    assert t["kur_yok"] == 2 and t["n"]["teklif_tutari"] == 4
    assert _haric_toplami(d) == d["teklif"] - t["n"]["teklif_tutari"]                     # 6 = 10 − 4
    pb = {p["para_birimi"]: p for p in b["para_birimleri"]}
    assert (pb["EUR"]["kur_yok"], pb["EUR"]["tutar_bos"], pb["USD"]["kur_yok"], pb["USD"]["tutar_bos"]) == (1, 2, 1, 1)
    assert sum(p["kur_yok"] for p in b["para_birimleri"]) == d["kur_yok"]
    g = {s["etiket"]: s for s in b["satirlar"] if s["tur"] == "grup"}
    assert (g["EUR"]["kur_yok"], g["USD"]["kur_yok"]) == (1, 1)
    e = teklif.get("/api/raporlar/excel", params={"tanim": json.dumps({"taban": "teklif"})})
    notlar = " ".join(str(v) for row in openpyxl.load_workbook(io.BytesIO(e.content))["Dayanak"].iter_rows(
        values_only=True) for v in row if v)
    assert f"Kur yok {d['kur_yok']} teklif, tutar boş {d['tutar_bos']} teklif" in notlar
    assert "EUR 16.0 (5 teklif, kur yok 1)" in notlar and "USD 3.0 (2 teklif, kur yok 1)" in notlar


def test_teklif_hariç_toplami_supheli_ve_belirsizle_de_tutar(teklif, db_path):
    """Değişmez tüm hariç nedenleri birlikteyken de tutar: şüpheli (TL 1000), belirsiz dövizli kursuz (USD 1 ↔ 50),
    tutarı boş dövizli (EUR 0) aynı raporda — sayaçlar birbirini kesmez."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO quotes(internal_req_no, supplier_id, company_id, product_id, price, quantity, currency, quote_date) "
              "VALUES ('T-1', 1, 1, 1, 1000, 1, 'TRY', '2025-01-07'), ('T-8', 1, 2, 1, 1, 1, 'USD', '2025-06-01'), "
              "('T-8', 2, 2, 1, 50, 1, 'USD', '2025-06-02'), ('T-7', 1, 1, 2, 0, 1, 'EUR', '2025-06-03')")
    c.commit()
    c.close()
    b = _run(teklif, {"taban": "teklif", "olculer": TEKLIF_TUM}).json()
    d, n = b["dayanak"], b["toplam"]["n"]["teklif_tutari"]
    assert (d["teklif"], d["tutar_bos"], d["supheli_teklif"], d["belirsiz_teklif"], d["kur_yok"], n) == (11, 2, 1, 2, 2, 4)
    assert _haric_toplami(d) == d["teklif"] - n


def test_teklif_suphe_referansi_rolden_bagimsiz(teklif, db_path):
    """KAPI g5 k4: referans küme = görünen küme (yetki + firma süzgeci). Yönetici + firma 1 süzgeci ile yalnız firma
    1'e yetkili kullanıcı AYNI şüphe sınıflamasını yapar → aynı TRY ve şüpheli sayısı. Eskiden yönetici tüm firmaların
    medyanını kullanıyordu: firma 2'nin 150'lik U1 teklifleri firma 1'in 10/12'lik tekliflerini "şüpheli" yapıyordu."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO quotes(internal_req_no, supplier_id, company_id, product_id, price, quantity, currency, quote_date) "
              "VALUES ('T-6', 1, 2, 1, 150, 1, 'TRY', '2025-07-01'), ('T-6', 2, 2, 1, 150, 1, 'TRY', '2025-07-02'), "
              "('T-6', 1, 2, 1, 160, 1, 'TRY', '2025-07-03'), ('T-6', 2, 2, 1, 170, 1, 'TRY', '2025-07-04')")
    c.commit()
    c.close()
    _izleyici_ac(teklif, "firma_bir", [1])
    from app.main import app
    kisitli = TestClient(app)
    _giris(kisitli, "firma_bir", "Gecici-1234", "Firma-Bir-2026")
    tanim = {"taban": "teklif", "olculer": TEKLIF_TUM}
    yon = _run(teklif, {**tanim, "suzgec": {"firma": 1}}).json()
    kis = _run(kisitli, tanim).json()
    for x in (yon, kis):
        assert x["toplam"]["degerler"]["teklif_tutari"] == pytest.approx(494)          # 10/12 TL temiz, TRY'de
        assert (x["dayanak"]["supheli_teklif"], x["dayanak"]["belirsiz_teklif"], x["dayanak"]["teklif"]) == (0, 0, 5)
    assert kis["dayanak"]["kur_yok"] == yon["dayanak"]["kur_yok"]
    # tüm firmalar (süzgeçsiz yönetici): U1 TL grubu 10,12,150,150,160,170 → medyan 150; 10 ve 12 medyanın 1/10'undan az
    tum = _run(teklif, tanim).json()
    assert tum["dayanak"]["supheli_teklif"] == 2 and tum["dayanak"]["supheli_tutar"] == {"TL": 44}
