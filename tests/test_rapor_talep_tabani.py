"""Tur 41 (Mesaj 31 karar 3) — rapor motorunda "Talepler" türü: her satır bir talep kalemi.

Kaynak talep listesiyle AYNI (`app.routers.talepler.talep_kaynagi`): firma yetkisi (gölge görünüm + izinli küme), sütun
kuralı varken hiçbir talep görünmez → `kapsam_disi` (sayılar None, 0 değil). Talepte fiyat yok: para sayısı yok.
Siparişe dönüş = aynı firmada talep no bağı olan sipariş kalemi (liste kuralı). Dökümde iptal bilgisi yok → iptal kuralı
uygulanmaz (liste kuralıyla aynı). Veriler uydurma."""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from test_firma_yetki_detektor import A, B, _giris, _izleyici_ac, _seed


def _run(c, tanim):
    return c.get("/api/raporlar/calistir", params={"tanim": json.dumps(tanim)})


def _talep_tohum(db_path):
    """A firmasında 2 talep (3 kalem; biri siparişe döndü), B firmasında 1 talep (GIZLI). Tarihler 2026."""
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO requisitions(id, req_no, req_key, company_id, request_date, requestor, dept, req_type) VALUES
            (901, 'T-A-1', 'T-A-1', {A}, '2026-01-05', 'Ali', 'Bakim', 'Normal'),
            (902, 'T-A-2', 'T-A-2', {A}, '2026-03-10', 'Veli', 'Uretim', 'Acil'),
            (903, 'GIZLI-B-TALEP', 'GIZLI-B-TALEP', {B}, '2026-02-01', 'Gizli', 'Gizli', 'Normal');
        INSERT INTO requisition_items(id, requisition_id, line_no, product_name, quantity, unit) VALUES
            (9101, 901, 1, 'Rulman', 4, 'ad'), (9102, 901, 2, 'Eldiven', 10, 'ad'),
            (9201, 902, 1, 'Kraft', 50, 'kg'),
            (9301, 903, 1, 'GIZLI-B-URUN', 999999, 'ad');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate)
            VALUES (9901, 'S-TALEP-1', {A}, NULL, '2026-01-20', 'TRY', 1.0);
        INSERT INTO order_items(order_id, product_id, quantity, amount_excl_tax, req_no, req_key) VALUES
            (9901, NULL, 4, 100, 'T-A-1', 'T-A-1');
    """)
    c.commit()
    c.close()


@pytest.fixture
def talep(admin_client, db_path):
    _seed(db_path)
    _talep_tohum(db_path)
    return admin_client


TUM = ["talep_kalem_sayisi", "talep_sayisi", "siparise_donen", "donusum_orani"]


def test_katalog_talep_turu_kendi_listesiyle(talep):
    k = talep.get("/api/raporlar/katalog").json()
    assert "talep" in [t["key"] for t in k["tabanlar"]]
    assert {o["key"] for o in k["talep"]["olculer"]} >= set(TUM) | {"bekleme_gun"}
    assert {d["dim"] for d in k["talep"]["boyutlar"]} >= {"firma", "durum", "ay", "talep_tipi", "departman"}
    # sipariş ve teklif listeleri değişmedi (EK, mevcut tabanlara dokunulmadı)
    assert [t["key"] for t in k["tabanlar"]][:6] == ["kalem", "siparis", "urun", "tedarikci", "firma", "teklif"]


def test_talep_tabani_satir_talep_kalemi_ve_sayilar(talep):
    r = _run(talep, {"taban": "talep", "olculer": TUM, "siralama": {"alan": "etiket", "yon": "artan"}})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["kayit_birimi"] == "talep"
    # kaynak = talep listesi (aynı yardımcı): satır sayısı, talep sayısı ve siparişe dönen birebir
    liste = talep.get("/api/talepler/", params={"page_size": 500}).json()["data"]
    donen = [x for x in liste if x["durum"] == "siparise_dondu"]
    satir = [s for s in b["satirlar"] if s["tur"] == "satir"]
    assert len(satir) == len(liste) == b["toplam"]["satir"] == 6   # tohum (2 başlık) + bu test (4 kalem)
    d = b["toplam"]["degerler"]
    assert d["talep_kalem_sayisi"] == 6 and d["talep_sayisi"] == len({x["id"] for x in liste}) == 5
    assert d["siparise_donen"] == len(donen) and len(donen) >= 2
    assert d["donusum_orani"] == pytest.approx(100.0 * len(donen) / 6)
    assert b["toplam"]["siparis"] is None                          # talepte sipariş sayılmaz (0 değil)
    assert b["para_birimleri"] == []                               # talepte fiyat yok: para yok
    assert b["dayanak"]["talep_kalem"] == 6 and b["dayanak"]["talep"] == 5
    t1 = [s for s in satir if s["hucreler"]["talep_no"] == "T-A-1"]
    assert {s["hucreler"]["durum"] for s in t1} == {"Siparişe döndü"} and len(t1) == 2
    # bekleme: bilinen kalemlerden ortalama; tarih yoksa veri yok (0 değil)
    g = _run(talep, {"taban": "talep", "olculer": ["bekleme_gun"]}).json()
    assert g["toplam"]["n"]["bekleme_gun"] == sum(1 for x in liste if x["bekleme_gun"] is not None)


def test_talep_firma_yetkisi_b_sizmaz(talep, db_path):
    _izleyici_ac(talep, "izle_talep", [A])
    from app.main import app
    iz = TestClient(app)
    _giris(iz, "izle_talep", "Gecici-1234", "Izleyici-Talep-2026")
    r = _run(iz, {"taban": "talep", "gruplar": ["firma"], "olculer": TUM})
    assert r.status_code == 200, r.text
    assert "GIZLI" not in r.text and "999999" not in r.text
    assert r.json()["toplam"]["degerler"]["talep_kalem_sayisi"] == 4        # A: tohum başlığı + 3 kalem
    assert _run(iz, {"taban": "talep", "suzgec": {"firma": B}}).status_code == 400


def test_talep_sutun_kurali_kapsam_disi_sifir_degil(kapali_tablolar, admin_client, db_path):
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    from test_firma_yetki_detektor import _sutun_izleyici
    iz = _sutun_izleyici(admin_client, db_path, "sutun_talep", [A], False, [{"field": "evrak_tipi", "values": ["PO001"]}])
    _talep_tohum(db_path)
    b =_run(iz, {"taban": "talep", "olculer": TUM}).json()
    assert b["kapsam_disi"]["tur"] == "talep"
    assert b["toplam"]["degerler"] == {k: None for k in TUM} and b["satirlar"] == []
    k = iz.get("/api/raporlar/katalog").json()
    assert next(x for x in k["tabanlar"] if x["key"] == "talep")["kapsam_disi"]["tur"] == "talep"



def test_talep_kaynagi_sutun_kurali_satir_vermez(kapali_tablolar, admin_client, db_path):
    """M17 (Tur 41 kapsam dışı notu): sütun kuralı varken talep KAYNAĞI (liste, tablo, motor tabanı) hiçbir satır
    vermez — motorun kapsam_disi kısa yolu kaynaktaki kuralı örtmesin; kaynak tek başına da kapalı olmalı."""
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    from test_firma_yetki_detektor import _sutun_izleyici
    iz = _sutun_izleyici(admin_client, db_path, "sutun_talep2", [A], False, [{"field": "evrak_tipi", "values": ["PO001"]}])
    _talep_tohum(db_path)
    r = iz.get("/api/talepler/", params={"page_size": 500})
    assert r.status_code == 200, r.text
    assert "T-A-1" not in r.text and "T-A-2" not in r.text and "GIZLI" not in r.text
    import app.database as D
    from app.routers.talepler import talep_kaynagi
    conn = D.get_db()
    try:
        with D.gecici_kapsam(None, [("evrak_tipi", ["PO001"])]):
            src, prm = talep_kaynagi(conn)
            n = conn.execute(f"SELECT COUNT(*) FROM ({src}) x", prm).fetchone()[0]
        src, prm = talep_kaynagi(conn)
        assert conn.execute(f"SELECT COUNT(*) FROM ({src}) x", prm).fetchone()[0] > 0     # kuralsız: satır var
    finally:
        conn.close()
    assert n == 0


def test_talep_donem_ve_gruplar(talep):
    b = _run(talep, {"taban": "talep", "gruplar": ["durum"], "olculer": ["talep_kalem_sayisi"],
                     "donem": {"bas": "2026-01-01", "bit": "2026-03-31"}}).json()
    assert b["toplam"]["degerler"]["talep_kalem_sayisi"] == 4      # 2026 Ocak–Mart: 4 kalem (2025 tohumu dışarıda)
    gruplar = {s["etiket"]: s["degerler"]["talep_kalem_sayisi"] for s in b["satirlar"] if s["tur"] == "grup"}
    assert gruplar == {"Siparişe döndü": 2, "Bekliyor": 2}


@pytest.mark.parametrize("tanim", [
    {"taban": "talep", "olculer": ["harcama"]},                                        # sipariş sayısı talepte yok
    {"taban": "talep", "olculer": ["teklif_sayisi"]},
    {"taban": "talep", "gruplar": ["tedarikci"]},                                      # sipariş boyutu talepte yok
    {"taban": "talep", "pivot": {"satir": "firma", "sutun": "ay"}},
    {"taban": "talep", "karsilastirma": {"c1": {"bas": "2025-01-01", "bit": "2025-12-31"},
                                         "c2": {"bas": "2026-01-01", "bit": "2026-12-31"}}},
    {"taban": "talep", "suzgec": {"f": ["evrak_tipi:PO001"]}},
    {"taban": "siparis", "olculer": ["talep_kalem_sayisi"]},                           # talep sayısı siparişte yok
    {"taban": "talep", "olculer": ["talep_sayisi'; DROP TABLE requisitions; --"]},
])
def test_talep_beyaz_liste_disi_400(talep, tanim):
    assert _run(talep, tanim).status_code == 400


def test_talep_excel_ve_tablo_filtresi(talep):
    t = {"taban": "talep", "olculer": ["talep_kalem_sayisi"]}
    e = talep.get("/api/raporlar/excel", params={"tanim": json.dumps(t)})
    assert e.status_code == 200, e.text
    r = talep.get("/api/raporlar/calistir", params={"tanim": json.dumps(t), "tf": "s_talep_no:esit:T-A-1"})
    assert r.status_code == 200, r.text
    assert r.json()["toplam"]["degerler"]["talep_kalem_sayisi"] == 2


def test_karsilastirma_donemden_bagimsiz_her_donem_kendi_araligi(talep):
    """Mesaj 31 karar 8: sihirbaz 'Bu dönem'i rapor dönemi yapar; önceki dönem o aralığın DIŞINDADIR — karşılaştırma
    her dönemi kendi aralığıyla sayar (rapor dönemiyle kesişmez, yoksa önceki dönem hep boş çıkardı)."""
    t = {"taban": "firma", "donem": {"bas": "2026-01-01", "bit": "2026-12-31"},
         "karsilastirma": {"c1": {"bas": "2025-01-01", "bit": "2025-12-31"}, "c2": {"bas": "2026-01-01", "bit": "2026-12-31"}}}
    k = _run(talep, t).json()["karsilastirma"]
    tum = _run(talep, {"taban": "firma", "donem": {"bas": "2025-01-01", "bit": "2025-12-31"}}).json()
    assert k["toplam"]["kalem_c1"] == tum["toplam"]["kalem"]


def test_excel_birimli_sayi_yaninda_birim_sutunu():
    """KAPI notu (B'nin miktar ölçüleri): miktar ve ortalama birim fiyat Excel'de birimsiz yazılmaz — yanında birim sütunu;
    birim karışıksa (motor `neden`) değer yok + neden. Diğer sayılar değişmez."""
    from app.routers.raporlar import _excel_satirlari
    olc = [{"key": "harcama", "title": "Harcama", "bicim": "para"}, {"key": "miktar", "title": "Miktar", "bicim": "miktar"},
           {"key": "ort_birim_fiyat", "title": "Ort. birim fiyat", "bicim": "birim_fiyat"}]
    sat = lambda d, b: {"tur": "satir", "hucreler": {"ad": "U1"}, "degerler": d, "kalem": 2, "olcu_birimleri": b}  # noqa: E731
    out = {"olculer": olc, "gruplar": [], "sutunlar": [{"key": "ad", "title": "Ürün", "tur": "text"}],
           "satirlar": [sat({"harcama": 10, "miktar": 2.5, "ort_birim_fiyat": 4.0},
                            {"miktar": {"birim": "kg"}, "ort_birim_fiyat": {"birim": "kg", "para_birimi": "EUR"}})],
           "toplam": {"degerler": {"harcama": 10, "miktar": None, "ort_birim_fiyat": None}, "kalem": 2,
                      "olcu_birimleri": {"miktar": {"neden": "birim_karisik"}, "ort_birim_fiyat": {"neden": "yeni_neden"}}}}
    cols, rows = _excel_satirlari(out)
    # T63-E EK-2: başlık ≤ 15 — "<kısa> · birimi" sığmazsa "Birim"; kayıt sütunu "Kayıt sayısı" ("(n)" Açıklamalar'da)
    assert [c[0] for c in cols] == ["Ürün", "Harcama", "Miktar", "Miktar · birimi", "Ort. birim fiyat",
                                    "Birim", "Kayıt sayısı"]
    assert rows[0] == ["U1", 10, 2.5, "kg", 4.0, "EUR / kg", 2]
    # motor ANAHTARI Türkçe metne çevrilir (ekranla aynı sözlük); bilinmeyen anahtar "veri yok" — ham anahtar yazılmaz
    # Tur 63-E: neden birim sütununda DEĞİL, değer hücresinin NOTUNDA (hücre "veri yok"); birim sütunu boş
    from app.routers.export import Notlu
    assert rows[1] == ["Toplam", 10, Notlu(None, "birden çok birim — toplanmaz"), None, Notlu(None, "veri yok"), None, 2]
    # birimsiz sayı içeren eski rapor: sütunlar aynen (birim sütunu eklenmez)
    cols2, _ = _excel_satirlari({**out, "olculer": olc[:1], "satirlar": [], "toplam": {"degerler": {"harcama": 1}, "kalem": 1}})
    assert [c[0] for c in cols2] == ["Ürün", "Harcama", "Kayıt sayısı"]


# ─── Denetim T41 bulgu 2: talep tabanı yetki kapıları (M6 kişi izni, M7 ekran kapısı) ──────────────────────────────

def _talep_kullanicisi(admin, ad, ekranlar, firmalar=None):
    from test_hazir_raporlar import _kul
    return _kul(admin, ad, ekranlar, firmalar=firmalar)


def test_talep_eden_boyutu_kisi_izni_ister(talep):
    """Kişi adı taşıyan "Talep eden" boyutu yalnız `ekip.kisi` ile (Ş1): izinsiz 403 + metin, hiçbir ad sızmaz;
    kişisiz talep raporu aynı kullanıcıya açık (kapı boyuttadır, tabanda değil)."""
    from test_hazir_raporlar import VERI
    from app.services.rapor_motoru import KISI_IZNI_YOK
    adm = _run(talep, {"taban": "talep", "gruplar": ["talep_eden"], "olculer": ["talep_kalem_sayisi"]})
    assert adm.status_code == 200 and "Ali" in adm.text          # tohum: admin kişi adını görür
    u = _talep_kullanicisi(talep, "u_talep_kisisiz", VERI, firmalar=[A])
    r = _run(u, {"taban": "talep", "gruplar": ["talep_eden"], "olculer": ["talep_kalem_sayisi"]})
    assert r.status_code == 403 and KISI_IZNI_YOK in r.text
    assert "Ali" not in r.text and "Veli" not in r.text
    assert _run(u, {"taban": "talep", "olculer": ["talep_kalem_sayisi"]}).status_code == 200


def test_talep_tabani_siparisler_ekrani_kapaliysa_403(talep):
    """Talep listesi Siparişler ekranının sekmesidir: Siparişler kapalı profil talep tabanını ÇALIŞTIRAMAZ (403) ve
    katalogda göremez — Özet açık olsa bile (TABAN_EKRANI["talep"] = siparisler)."""
    from test_hazir_raporlar import VERI
    assert "ozet" in VERI and "siparisler" in VERI
    u = _talep_kullanicisi(talep, "u_talep_sipsiz", [e for e in VERI if e != "siparisler"], firmalar=[A])
    r = _run(u, {"taban": "talep", "olculer": ["talep_kalem_sayisi"]})
    assert r.status_code == 403, r.text
    assert "Rulman" not in r.text and "T-A-1" not in r.text
    kat = u.get("/api/raporlar/katalog")
    assert kat.status_code == 200 and "talep" not in {t.get("key") for t in kat.json().get("tabanlar", [])}
    # karşı örnek: Özet kapalı, Siparişler açık → talep tabanı çalışır
    u2 = _talep_kullanicisi(talep, "u_talep_ozetsiz", [e for e in VERI if e != "ozet"], firmalar=[A])
    assert _run(u2, {"taban": "talep", "olculer": ["talep_kalem_sayisi"]}).status_code == 200
