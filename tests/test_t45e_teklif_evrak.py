"""Tur 45-E — teklif analizi yalnız Ayarlar'daki evrak tiplerinde (karar 2026-10-08: "sadece PO001 evrakları için teklif
analizi yap, diğer evrak tiplerinde olmaz"). Ayar `teklif_analizi_evrak_tipleri` (JSON kod listesi): anahtar yoksa varsayılan
PO001 · `[]` = tüm tipler (eski davranış) · Süzgeç'teki evrak tipi ayarla KESİŞİR · dışarıda kalan kalem sayılır · kapsamda
kalem yoksa "veri yok" (0 değil) · ayarı yalnız yönetici yazar. Fikstür tests/test_t41a_donem_ozeti.py ile aynı (uydurma):
S-7 tek PO002 sipariş (X-1, talep T1, birim 100; talepte en ucuz teklif 90 → tasarruf fırsatı 10 × 100 = 1000)."""
import sqlite3

import pytest

from app.services.analytics import icgoru as I
from tests.test_hazir_raporlar import _kul
from tests.test_t41a_donem_ozeti import TOHUM

pytestmark = pytest.mark.teklif_evrak_varsayilan        # conftest kısıtsız varsayılanı KAPALI: üretim varsayılanı PO001

DONEM = {"bas": "2025-07-01", "bit": "2025-09-30"}
VERI_YOK = "veri yok — teklif analizi yalnız PO001 evraklarında (Ayarlar)"
KURAL = "teklif analizi yalnız PO001 evrak tipinde (Ayarlar)"
S7 = 7


def _sql(db_path, sql, p=()):
    k = sqlite3.connect(db_path)
    k.execute(sql, p)
    k.commit()
    k.close()
    I.onbellek_temizle()


@pytest.fixture
def c(admin_client, db_path):
    k = sqlite3.connect(db_path)
    k.executescript(TOHUM)
    k.execute("INSERT INTO settings(key, value) VALUES ('onceki_teklif_gun', '0')")
    k.commit()
    k.close()
    I.onbellek_temizle()
    return admin_client


def _ayar(db_path, deger):
    _sql(db_path, "INSERT OR REPLACE INTO settings(key, value) VALUES ('teklif_analizi_evrak_tipleri', ?)", (deger,))


def _savings(c, **p):
    r = c.get("/api/quotes/savings", params={**DONEM, "product_id": 1, **p})     # X-1: kalem listesi (items) döner
    assert r.status_code == 200, r.text
    return r.json()


def _oz(c, **p):
    r = c.get("/api/quotes/donem-ozeti", params={**DONEM, **p})
    assert r.status_code == 200, r.text
    return r.json()


def _siparisler(b):
    return {it["order_id"] for it in b["items"]}


# ─── Varsayılan PO001: PO006/PO002 kalemi tasarrufa girmez, SAYILIR ────────────────────────────────────────────────

def test_varsayilan_po001_disi_kalem_tasarrufa_girmez_sayilir(c):
    b = _savings(c)
    assert S7 not in _siparisler(b)
    ek = b["basis"]["evrak_kapsami"]
    assert ek["evrak_tipleri"] == ["PO001"] and ek["kapsam_disi_kalem"] == 1
    assert ek["not"] == "kapsam dışı evrak tipi: 1 kalem" and ek["veri_yok"] is None
    assert KURAL in b["basis"]["tanim"] and "kapsam dışı evrak tipi: 1 kalem" in b["basis"]["tanim"]
    assert KURAL in b["toplam_try"]["kural"]


def test_varsayilan_po006_kalemi_de_disarida(c, db_path):
    _sql(db_path, "UPDATE purchase_orders SET order_type = 'PO006' WHERE id = 7")
    b = _savings(c)
    assert S7 not in _siparisler(b) and b["basis"]["evrak_kapsami"]["kapsam_disi_kalem"] == 1


def test_bos_liste_eski_davranis_tum_tipler(c, db_path):
    _ayar(db_path, "[]")
    b = _savings(c)
    assert S7 in _siparisler(b)
    s7 = next(it for it in b["items"] if it["order_id"] == S7)
    assert s7["saving"] == 1000.0
    assert b["basis"]["evrak_kapsami"] is None and KURAL not in b["basis"]["tanim"]


def test_suzgec_ayarla_kesisir(c, db_path):
    # varsayılan PO001 ∩ süzgeç PO002 = boş → veri yok (0 değil)
    b = _savings(c, f="evrak_tipi:PO002")
    assert b["items"] == [] and b["veri_yok"] == VERI_YOK
    assert b["basis"]["evrak_kapsami"]["veri_yok"] == VERI_YOK and b["toplam_try"]["tutar"] is None
    assert b["toplam_try"]["veri_yok"] == VERI_YOK
    # süzgeç PO001 ∩ ayar PO001: S-7 yine yok, kapsam dışı sayılmaz (süzgeç onu zaten seçmedi)
    b = _savings(c, f="evrak_tipi:PO001")
    assert S7 not in _siparisler(b) and b["basis"]["evrak_kapsami"]["kapsam_disi_kalem"] == 0
    # ayar PO002: süzgeç PO001 → kesişim boş; süzgeç PO002 → S-7 girer
    _ayar(db_path, '["PO002"]')
    assert _savings(c, f="evrak_tipi:PO001")["items"] == []
    b = _savings(c, f="evrak_tipi:PO002")
    assert _siparisler(b) == {S7}


def test_donem_ozeti_veri_yok_metni_ve_dayanak(c):
    b = _oz(c)
    assert b["dayanak"]["evrak_kapsam_disi_kalem"] == 1 and KURAL in b["dayanak"]["kural"]
    assert b["teklif_veri_yok"] is None and b["tasarruf_tum"] is not None
    b = _oz(c, f="evrak_tipi:PO002")
    assert b["teklif_veri_yok"] == VERI_YOK
    assert b["tasarruf_tum"] is None and b["tasarruf_ilk_n"] is None        # 0 değil: veri yok
    # Tur 46 (KAPI): rapor teklif raporu — kapsam dışı evrakın ürünü tabloya (İlk N) hiç girmez, yalnız sayılır
    assert b["urunler"] == [] and b["dayanak"]["evrak_kapsam_disi_kalem"] >= 1


def test_uyum_teklifsiz_bandi_veri_yok_ve_kapsam_sayaci(c):
    r = c.get("/api/analytics/uyum", params={"year": 2025})
    assert r.status_code == 200, r.text
    bant = r.json()["bantlar"]
    assert bant["basis"]["evrak_kapsami"]["kapsam_disi_kalem"] == 1 and KURAL in bant["basis"]["text"]
    assert bant["basis"]["evrak_disi_siparis"] == 1
    r = c.get("/api/analytics/uyum", params={"year": 2025, "f": "evrak_tipi:PO002"})
    bant = r.json()["bantlar"]
    assert bant["status"] == "kilitli" and bant["reason"] == VERI_YOK and bant["column"] is None
    assert bant["toplam"]["teklifsiz_try"] is None and bant["toplam"]["teklifsiz_pct"] is None


def test_siparis_teklif_karsilastirmasi_kapsam_disi_veri_yok(c):
    r = c.get(f"/api/orders/{S7}/teklif-karsilastirma")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["neden"] == VERI_YOK and d["sutunlar"] == [] and d["analiz"]["en_buyuk_fark"] == []
    assert d["basis"]["evrak_kapsami"]["kapsam_disi_kalem"] == 1
    d1 = c.get("/api/orders/1/teklif-karsilastirma").json()          # PO001 siparişi: matris kurulur
    assert d1["sutunlar"] and d1["neden"] != VERI_YOK


def test_teklif_gruplari_yalniz_kapsam_disi_siparise_bagli_grup_duser(c, db_path):
    # T1 talebi hem S-1 (PO001) hem S-7 (PO002) siparişine bağlı → grup kalır; S-7 kalemi kazanan bağına girmez
    b = c.get("/api/quotes/comparisons").json()
    ek = b["basis"]["evrak_kapsami"] if "basis" in b else None
    assert ek is not None and ek["kapsam_disi_kalem"] == 1 and ek["dusen_grup"] == 0
    # S-1 de PO002 olursa T1 yalnız kapsam dışı siparişe bağlı → grup düşer ve sayılır
    _sql(db_path, "UPDATE purchase_orders SET order_type = 'PO002' WHERE id = 1")
    b = c.get("/api/quotes/comparisons").json()
    assert b["basis"]["evrak_kapsami"]["dusen_grup"] >= 1


# ─── Ayar: yalnız yönetici yazar; liste biçimi sunucuda normalleşir ────────────────────────────────────────────────

def test_ayar_yalniz_yonetici_yazar_ve_normallesir(c, db_path):
    izleyici = _kul(c, "izleyici45e", ["teklifler"])
    r = izleyici.put("/api/settings/teklif_analizi_evrak_tipleri", json={"value": "PO006"})
    assert r.status_code in (401, 403)
    r = c.put("/api/settings/teklif_analizi_evrak_tipleri", json={"value": " po001, PO006 ,po001"})
    assert r.status_code == 200, r.text
    assert c.get("/api/settings/").json()["teklif_analizi_evrak_tipleri"] == '["PO001", "PO006"]'
    assert c.put("/api/settings/teklif_analizi_evrak_tipleri", json={"value": ["PO002"]}).status_code == 200
    assert c.get("/api/settings/").json()["teklif_analizi_evrak_tipleri"] == '["PO002"]'
    assert c.put("/api/settings/teklif_analizi_evrak_tipleri", json={"value": 5}).status_code == 400
    I.onbellek_temizle()
    assert _siparisler(_savings(c)) == {S7}                              # ayar PO002 geçerli


def test_urun_teklif_alma_orani_kapsam_disi_paydaya_girmez(c):
    r = c.get("/api/products/", params={"year": 2025, "limit": 50})
    assert r.status_code == 200, r.text
    b = r.json()
    x = next(u for u in b["data"] if u["code"] == "X-1")
    assert x["teklif_evrak_disi_kalem"] == 1            # S-7 (PO002) sayıldı, oranın paydasında değil
    assert KURAL in b["basis"]["teklif_alma_kurali"]


def test_siparis_icgorusu_kapsam_disi_teklif_satiri_veri_yok(c):
    r = c.get(f"/api/icgoru/siparis/{S7}")
    assert r.status_code == 200, r.text
    t = next(i for i in r.json()["items"] if i["key"] == "teklif")
    assert t["status"] == "hesaplanamaz" and t["reason"] == VERI_YOK


# ═══ Tur 45-E2 — taze göz denetim bulguları (DOGRULAMA-E B1–B6, S2/S4–S7) ve mutasyonla yeşil kalan açıklar (M5–M10) ═══

from app.services.analytics import tasarruf as T45                       # noqa: E402
from tests.test_t43t2_teklif_fiyat import TOHUM as TOHUM43                # noqa: E402

SUTUN_YOK = "Sipariş tipi sütunu yüklenmemiş — teklif analizi için gerekli"


@pytest.fixture
def c43(admin_client, db_path):
    """Tur 43 T2 fikstürü (uydurma): sipariş tipi yazılmamış → hepsi PO001 yapılır, testler tek tek değiştirir."""
    k = sqlite3.connect(db_path)
    k.executescript(TOHUM43)
    k.execute("UPDATE purchase_orders SET order_type = 'PO001'")
    k.commit()
    k.close()
    I.onbellek_temizle()
    return admin_client


# ─── M5 · M6 · M7 · M9: oran / pay paydaları (değer ölçülür) ───────────────────────────────────────────────────────

def test_m5_urun_teklif_alma_orani_paydasi(c):
    x = next(u for u in c.get("/api/products/", params={"year": 2025, "limit": 50}).json()["data"] if u["code"] == "X-1")
    # X-1: S-1 (teklifli) + S-8 (teklifsiz) kapsamda; S-7 (PO002) paydada OLSAYDI 1/3 = 33,33
    assert x["teklif_alma_orani"] == 50.0 and x["teklif_kalem"] == 1 and x["teklif_teklifsiz_kalem"] == 1


def test_m6_kontrol_altindaki_harcama_paydasi(c):
    k = c.get("/api/analiz/ozet-ek", params={"year": 2025}).json()["kontrol"]
    assert k["durum"] == "hesaplandi" and k["toplam_try"] == 1810.0           # S-7 (10.000 TL) paydada değil
    assert k["evrak_disi"] == {"tutar_try": 10000.0, "kalem": 1} and KURAL in k["kural"]


def test_m7_uyum_teklifsiz_bantlari_yalniz_kapsamdaki_siparisler(c):
    t = c.get("/api/analytics/uyum", params={"year": 2025}).json()["bantlar"]["toplam"]
    assert t["siparis"] == 7 and t["harcama_try"] == 1810.0
    assert t["teklifsiz_try"] == 200.0 and t["teklifsiz_pct"] == 11.0


def test_m9_icgoru_firma_teklifsiz_payi_paydasi(c):
    f = c.get("/api/icgoru/firma/1", params={"year": 2025}).json()
    t = next(i for i in f["items"] if i["key"] == "teklifsiz_pay")
    assert t["status"] == "hesaplandi" and t["value"] == pytest.approx(200 / 1810 * 100, abs=1e-3)
    assert KURAL in t["basis"]["text"]


# ─── M10: ayar yazma kapısı require_admin (ekran kapısı değil) ────────────────────────────────────────────────────

def test_m10_ayar_yazma_admin_kapisi(c, monkeypatch):
    from app import yetki_profili as YP
    monkeypatch.setattr(YP, "YALNIZ_YONETICI", frozenset())        # ekran kapısı açılır: Ayarlar ekranı izinli
    k = _kul(c, "ayarci45e2", ["ayarlar", "teklifler"])
    r = k.put("/api/settings/teklif_analizi_evrak_tipleri", json={"value": "PO006"})
    assert r.status_code == 403 and r.json()["detail"] == "Bu işlem için yönetici yetkisi gerekli"   # require_admin


# ─── B1: ürün fiyat geçmişi teklif katmanı ────────────────────────────────────────────────────────────────────────

def test_b1_fiyat_gecmisi_teklif_katmani_kapsam_disi_kalem_nokta_degil(c, db_path):
    s = c.get("/api/products/1/fiyat-gecmisi").json()["seriler"][0]["teklif"]
    assert s["durum"] == "var" and [n["kalem_id"] for n in s["noktalar"]] == [1]        # S-7 kalemi (9) nokta değil
    assert s["evrak_kapsami"]["kapsam_disi_kalem"] == 1
    _sql(db_path, "UPDATE purchase_orders SET order_type = 'PO006'")
    s = c.get("/api/products/1/fiyat-gecmisi").json()["seriler"][0]["teklif"]
    assert s["durum"] == "veri_yok" and s["neden"] == VERI_YOK and s["noktalar"] == []


# ─── B2: Ekip "Teklif kapsamı %" paydası ──────────────────────────────────────────────────────────────────────────

def test_b2_ekip_teklif_kapsami_kapsam_disi_paydada_degil(c):
    e = c.get("/api/ekip/ozet", params={"rol": "satinalmaci", "year": 2025}).json()
    k = next(x for x in e["kisiler"] if x["ad"] == "Alici Bir")
    assert k["kpi"]["teklif_kapsam_pct"] == 76.92 and k["kpi_n"]["teklif_kapsam_pct"] == 4   # 1000 / 1300 (S-7 yok)
    t = next(x for x in e["kpi_tanimlari"] if x["anahtar"] == "teklif_kapsam_pct")["tanim"]
    assert KURAL in t and "kapsam dışı evrak tipi: 1 sipariş, 10.000,00 TL paydaya girmez" in t


# ─── B3: hazır rapor "Alım − en düşük teklif" alım ortalaması ─────────────────────────────────────────────────────

def _hazir_p(c, rid):
    r = c.get(f"/api/raporlar/hazir/{rid}", params={"year": 2025, "company_id": 1})
    assert r.status_code == 200, r.text
    return next(s for s in r.json()["tablo"]["satirlar"] if s["urun"] == "Urun P")


def test_b3_hazir_rapor_alim_ortalamasi_yalniz_teklif_evraki(c43, db_path):
    _sql(db_path, "UPDATE purchase_orders SET order_type = 'PO006' WHERE id = 2")        # 5 × 120 kapsam dışı
    for rid in ("fiyat-artis", "farkli-fiyat"):
        p = _hazir_p(c43, rid)
        # Tur 90-C: "alım − en düşük teklif" BİRİM FİYAT farkıdır (aynı para birimi/birim başına fiyat) → birim fiyat
        # yuvarlaması (metrikler.fiyat_yuvarla, ≥6 ondalık) doğru; eski 4 ondalık beklenti o kurala güncellendi.
        assert p["alim_teklif_farki"] == pytest.approx(round(1210 / 12 - 90, 6)), rid    # (10×100 + 2×105) / 12
    _sql(db_path, "UPDATE purchase_orders SET order_type = 'PO006'")
    p = _hazir_p(c43, "farkli-fiyat")
    assert p["alim_teklif_farki"] == VERI_YOK and p["alim_fiyat"] is None


# ─── B4: karma talepte yalnız kapsam dışı siparişe bağlı grup "siparişe bağlanamadı" değil ───────────────────────

def test_b4_evrak_disi_grup_ayri_durum_ve_sayac(c, db_path):
    # talep T1: X-1 → S-1 (PO001); Y-1 yalnız S-7 (PO002) kaleminde → Y-1 grubu evrak dışı (no_order DEĞİL)
    _sql(db_path, "INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit,"
                  " currency, quote_date) VALUES ('R1', 'T1', 1, 1, 2, 20.0, 1, 'AD', 'TRY', '2025-07-01'),"
                  " ('R1', 'T1', 2, 1, 2, 19.0, 1, 'AD', 'TRY', '2025-07-01')")
    _sql(db_path, "INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax)"
                  " VALUES (7, 2, 5, 'AD', 20.0, 100.0)")
    g = {x["key"]: x for x in c.get("/api/quotes/comparisons").json()["data"]}
    assert g["1_T1_2"]["link_status"] == "evrak_disi" and g["1_T1_2"]["overpaid_status"] == "evrak_disi"
    s = c.get("/api/quotes/summary").json()
    assert s["groups_no_order"] == 1 and s["groups_evrak_disi"] == 1                     # TY grubu yalnız no_order
    assert s["basis"]["evrak_kapsami"]["evrak_disi_grup"] == 1


# ─── B5: quotes.xlsx notunda evrak kuralı + düşen grup ────────────────────────────────────────────────────────────

def test_b5_teklif_excel_notunda_evrak_kurali(c, db_path):
    import io
    import openpyxl
    _sql(db_path, "UPDATE purchase_orders SET order_type = 'PO002' WHERE id = 1")       # T1 grubu düşer
    r = c.get("/api/export/quotes.xlsx")
    assert r.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    metin = " ".join(str(v) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for v in row if v)
    assert KURAL in metin and "yalnız kapsam dışı siparişe bağlı düşen grup: 1" in metin


# ─── B6: ayar girdisi doğrulaması ─────────────────────────────────────────────────────────────────────────────────

def test_b6_bozuk_ve_yalniz_ayirici_reddedilir_tumu_acik_kabul(c):
    u = "/api/settings/teklif_analizi_evrak_tipleri"
    for kotu in ("[PO001", ",", " , ", '["[PO001"]', '["", " "]'):
        assert c.put(u, json={"value": kotu}).status_code == 400, kotu
    for tumu in ("[]", "Tüm tipler", []):
        assert c.put(u, json={"value": tumu}).status_code == 200, tumu
        assert c.get("/api/settings/").json()["teklif_analizi_evrak_tipleri"] == "[]"


# ─── S2: gerçekleşen tasarruf veri yok gerekçesi ──────────────────────────────────────────────────────────────────

def test_s2_gerceklesen_tasarruf_veri_yok_evrak_gerekcesi(c, db_path):
    t = c.get("/api/analiz/ozet-ek", params={"year": 2025}).json()["tasarruf"]
    assert t["durum"] == "hesaplandi" and KURAL in t["kural"]
    _sql(db_path, "UPDATE purchase_orders SET order_type = 'PO002'")
    t = c.get("/api/analiz/ozet-ek", params={"year": 2025}).json()["tasarruf"]
    assert t["durum"] == "veri_yok" and t["neden"] == VERI_YOK


# ─── S4: Python ve SQL aynı boşluk kümesi (sekme / NBSP / BOM) ────────────────────────────────────────────────────

def test_s4_bosluk_kumesi_python_sql_ayni(c, db_path):
    _sql(db_path, "UPDATE purchase_orders SET order_type = ? WHERE id = 7", ("﻿ po001\t",))
    b = _savings(c)
    assert S7 in _siparisler(b) and b["basis"]["evrak_kapsami"]["kapsam_disi_kalem"] == 0      # SQL yolu
    bant = c.get("/api/analytics/uyum", params={"year": 2025}).json()["bantlar"]                # Python yolu
    assert bant["basis"]["evrak_disi_siparis"] == 0
    assert T45._evrak_kodu("﻿ po001\t") == "PO001"


# ─── S5: sipariş tipi sütunu hiç yüklenmemiş ──────────────────────────────────────────────────────────────────────

def test_s5_siparis_tipi_sutunu_yoksa_sutun_mesaji(c, db_path):
    _sql(db_path, "UPDATE purchase_orders SET order_type = NULL")
    b = _savings(c)
    assert b["items"] == [] and b["veri_yok"] == SUTUN_YOK
    t = next(i for i in c.get(f"/api/icgoru/siparis/{S7}").json()["items"] if i["key"] == "teklif")
    assert t["reason"] == SUTUN_YOK
    _sql(db_path, "UPDATE purchase_orders SET order_type = 'PO006' WHERE id = 8")          # sütun var: kural metni
    assert _savings(c)["veri_yok"] == VERI_YOK


# ─── S6: rapor motoru kalem teklif fiyatı ölçüleri ────────────────────────────────────────────────────────────────

def test_s6_motor_kalem_teklif_olculeri_evrak_kurali(c43, db_path):
    import json
    from tests.test_t43t2_teklif_fiyat import A25, KF

    def satir():
        t = {"taban": "urun", "gruplar": [], "olculer": KF, "suzgec": A25, "limit": 100}
        r = c43.get("/api/raporlar/calistir", params={"tanim": json.dumps(t)})
        assert r.status_code == 200, r.text
        return {s["hucreler"]["urun_kodu"]: s for s in r.json()["satirlar"] if s["tur"] == "satir"}
    assert satir()["P-1"]["degerler"]["kalem_teklif_en_dusuk"] == 90
    _sql(db_path, "UPDATE purchase_orders SET order_type = 'PO006' WHERE id IN (1, 2, 6)")   # Firma A'nın P alımları
    p = satir()["P-1"]
    assert p["degerler"]["kalem_teklif_en_dusuk"] is None
    assert p["olcu_birimleri"]["kalem_teklif_en_dusuk"]["neden"] == "evrak_disi"


# ─── S7: Karşılaştır teklif ucu — evrakla düşen grup notu ─────────────────────────────────────────────────────────

def test_s7_karsilastir_evrakla_dusen_grup_notu(c, db_path):
    _sql(db_path, "UPDATE purchase_orders SET order_type = 'PO002' WHERE id = 1")       # T1 yalnız kapsam dışı sipariş
    r = c.get("/api/karsilastir/teklif", params=[("key", "1_T1_1"), ("key", "1_T3_3")])
    assert r.status_code == 200, r.text
    hucre = next(s for s in r.json()["satirlar"] if s.get("anahtar") == "teklif_sayisi")["degerler"]
    assert hucre[0]["not"] == VERI_YOK and "teklif analizi yalnız PO001 evraklarında" in hucre[0]["not"]
    assert hucre[1]["deger"] is not None
