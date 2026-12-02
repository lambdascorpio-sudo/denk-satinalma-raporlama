"""Tur 37-L — Yönetici Göstergeleri: tasarımda olup uçta olmayan alanlar (yalnız veriden hesaplananlar).

1 önceki yıla fark + 12 ay eğilim (üç davranış kartı) · 2 kişi bağlantısı (onaylayan / alıcı → ekip kişi kimliği, yalnız
ekip.kisi izniyle) · 3 pazarlık ekleri (teslim süresi, açık gecikmiş, son sipariş, kardeş firmada birim fiyat + tedarikçi,
vade yalnız veri varsa) · 4 kategori ekleri (kaçan tasarruf, tedarikçi başına tek kaynak + OTIF, 24 ay) · 5 Ctrl K
(yalnız ekranı açık kullanıcıda) · 6 /api/auth/profiller ekran sayısı gizliyi saymaz · firma kapsamı dışından SAYI ve
AD sızmaz (yeni alanlar dahil). Veriler uydurma.
"""
import json
import sqlite3

from app.services.ekip.kisi import kisi_kimligi
from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _yerlesik
from tests.test_t36e_yonetici import (A, B, GIZLI, KAT_ALT, KAT_KOK, P1, P2, PB, S1, S2, S3, SB, _onay, _seed, _sizmaz,
                                      _yonetici_profili)

C = 3


def _sql(db_path, *komutlar):
    c = sqlite3.connect(db_path)
    for k in komutlar:
        if isinstance(k, tuple):
            c.execute(*k)
        else:
            c.execute(k)
    c.commit()
    c.close()


def _yil_seed(db_path):
    """2025: 5 aynı dakika onayı (seri + 1 birleştirme grubu) + 2 sipariş aynı hafta (2. grup) + teklifli 1 sipariş.
    2024: 2 sipariş aynı hafta (1 grup), seri yok."""
    sip = [(10 + i, A, S1, "2025-03-12", _onay("Hizli Onayci", f"12.03.2025 14:05:{i * 10:02d}"), None,
            [(P1, 1, 100)]) for i in range(5)]
    sip += [(20, A, S2, "2025-05-05", _onay("Ayse Yilmaz", "05.05.2025 10:00:00"), None, [(P1, 1, 50)]),
            (21, A, S2, "2025-05-06", _onay("Ayse Yilmaz", "06.05.2025 11:00:00"), None, [(P1, 1, 50)]),
            (22, A, S3, "2025-06-10", _onay("Ayse Yilmaz", "10.06.2025 09:00:00"), "T-Q", [(P2, 1, 10)]),
            (30, A, S1, "2024-03-04", _onay("Ayse Yilmaz", "04.03.2024 10:00:00"), None, [(P1, 1, 70)]),
            (31, A, S1, "2024-03-05", _onay("Ayse Yilmaz", "05.03.2024 15:00:00"), None, [(P1, 1, 70)]),
            (32, A, S3, "2024-06-10", _onay("Ayse Yilmaz", "10.06.2024 09:00:00"), "T-Q24", [(P2, 1, 10)]),
            (33, A, S3, "2024-07-10", _onay("Ayse Yilmaz", "10.07.2024 09:00:00"), "T-YOK", [(P2, 1, 30)])]
    _seed(db_path, sip + _b_alicili(), teklifler=[("T-Q", S3, A, P2, 10, "2025-06-01"),
                                                  ("T-Q24", S3, A, P2, 10, "2024-01-01")])
    _sql(db_path, "UPDATE purchase_orders SET buyer = 'Ali  Veli' WHERE id IN (10, 11, 12, 13, 14, 20, 21, 22)")


def _b_alicili():
    return [(900 + i, B, SB, "2025-03-04", _onay(f"{GIZLI}-ONAYCI", f"04.03.2025 11:00:0{i}"), None,
             [(PB, 1, 777777.77)]) for i in range(6)]


# ═══ 1. Önceki yıla fark + 12 ay eğilim ═════════════════════════════════════════════════════════════════════════════

def test_birlestirme_onceki_yil_farki_ve_12_ay(admin_client, db_path):
    _yil_seed(db_path)
    r = admin_client.get("/api/yonetici/birlestirme", params={"year": 2025}).json()
    assert r["grup"] == 3                                                         # A: 2 grup + B: 1 grup (admin)
    assert r["onceki_yil"]["year"] == 2024 and r["onceki_yil"]["deger"] == 1
    assert r["fark"]["deger"] == 2 and r["fark"]["yon"] == "kotulesti" and r["fark_olcut"] == "grup"
    e = r["egilim_12ay"]
    assert [x["ay"] for x in e] == [f"2025-{m:02d}" for m in range(1, 13)]
    ay = {x["ay"]: x["deger"] for x in e}
    assert ay["2025-03"] == 2 and ay["2025-05"] == 1 and ay["2025-06"] == 0     # sipariş var, grup yok → 0
    assert ay["2025-01"] is None and ay["2025-12"] is None                         # kapsamda sipariş yok → veri yok
    # önceki yıl verisi yok → null (0 değil)
    r24 = admin_client.get("/api/yonetici/birlestirme", params={"year": 2024}).json()
    assert r24["onceki_yil"] is None and r24["fark"] is None
    # yıl seçili değil → karşılaştırma yok
    assert admin_client.get("/api/yonetici/birlestirme").json()["onceki_yil"] is None


def test_seri_onay_onceki_yil_farki(admin_client, db_path):
    _yil_seed(db_path)
    r = admin_client.get("/api/yonetici/seri-onay", params={"year": 2025}).json()
    assert r["seri"] == 2 and r["onceki_yil"] == {**r["onceki_yil"], "year": 2024, "deger": 0}
    assert r["fark"] == {**r["fark"], "deger": 2, "yon": "kotulesti"}
    ay = {x["ay"]: x["deger"] for x in r["egilim_12ay"]}
    assert len(ay) == 12 and ay["2025-03"] == 2 and ay["2025-05"] == 0 and ay["2025-02"] is None


def test_kural_disi_onceki_yil_farki_tutarli(admin_client, db_path):
    _yil_seed(db_path)
    r = admin_client.get("/api/yonetici/kural-disi", params={"year": 2025}).json()
    assert "onceki_yil" in r and "fark" in r and len(r["egilim_12ay"]) == 12
    p = admin_client.get("/api/yonetici/kural-disi", params={"year": 2024}).json()
    assert r["status"] == p["status"] == "hesaplandi"
    assert r["onceki_yil"]["deger"] == p["pay_pct"] and r["fark_olcut"] == "pay_pct"
    assert r["fark"]["deger"] == round(r["pay_pct"] - p["pay_pct"], 2) and r["fark"]["yon"] == "iyilesti"


# ═══ 2. Kişi bağlantıları ═══════════════════════════════════════════════════════════════════════════════════════════

def _seri(c):
    return next(x for x in c.get("/api/yonetici/seri-onay", params={"year": 2025}).json()["rows"]
                if x["onaylayan"] == "Hizli Onayci")


def test_kisi_baglantisi_yalniz_kisi_izniyle(admin_client, db_path):
    _yil_seed(db_path)
    s = _seri(admin_client)
    assert s["onaylayan_kisi_id"] == kisi_kimligi("Hizli Onayci") and s["kisi_rol"] == "onayci"
    b = admin_client.get("/api/yonetici/birlestirme", params={"year": 2025}).json()
    g = next(x for x in b["rows"] if x["supplier_id"] == S2)
    assert g["alicilar"] == [{"ad": "Ali Veli", "kisi_id": kisi_kimligi("Ali Veli"), "kisi_rol": "satinalmaci"}]
    assert {x["alici"] for x in g["siparisler"]} == {"Ali Veli"}
    k = admin_client.get("/api/yonetici/kural-disi", params={"year": 2025}).json()
    if k["status"] == "hesaplandi":
        a = [x for x in k["rows"] if x["company_id"] == A]
        assert a and all(x["alici"] == "Ali Veli" and x["alici_kisi_id"] == kisi_kimligi("Ali Veli") for x in a)
    # Ekip açık ama ekip.kisi kapalı: ad görünür, bağlantı (kisi_id) YOK
    m = _yonetici_profili(admin_client, "Mudur1", ekranlar=("yonetici", "ekip", "kisi.satinalmaci_adi"))   # 53-P5: ad açık
    s1 = _seri(m)
    assert s1["onaylayan"] == "Hizli Onayci" and s1["onaylayan_kisi_id"] is None
    g1 = next(x for x in m.get("/api/yonetici/birlestirme", params={"year": 2025}).json()["rows"]
              if x["supplier_id"] == S2)
    assert g1["alicilar"] == [{"ad": "Ali Veli", "kisi_id": None, "kisi_rol": "satinalmaci"}]
    assert kisi_kimligi("Ali Veli") not in json.dumps(g1)
    # ekip.kisi açık: bağlantı var
    m2 = _yonetici_profili(admin_client, "Mudur2", ekranlar=("yonetici", "ekip", "ekip.kisi", "kisi.satinalmaci_adi"))
    s2 = _seri(m2)
    assert s2["onaylayan_kisi_id"] == kisi_kimligi("Hizli Onayci")


# ═══ 3. Pazarlık kartı ekleri ═══════════════════════════════════════════════════════════════════════════════════════

def _pazarlik_seed(db_path):
    _seed(db_path, [(1, A, S1, "2025-03-10", _onay("O", "10.03.2025 10:00:00"), None, [(P1, 2, 100)]),
                    (2, A, S1, "2025-04-10", _onay("O", "10.04.2025 10:00:00"), None, [(P1, 1, 110)]),
                    (3, C, S2, "2025-02-10", None, None, [(P1, 1, 80)]),            # kardeş firma, başka tedarikçi
                    (4, C, S3, "2025-03-15", None, None, [(P1, 1, 95)]),
                    (5, B, SB, "2025-03-20", None, None, [(P1, 1, 60)])]             # gizli firma daha da ucuz
          + [(900, B, SB, "2025-03-04", None, None, [(PB, 1, 777777.77)])])
    _sql(db_path, f"INSERT INTO companies(id, code, name) VALUES ({C}, 'C03', 'Firma C')")


def test_pazarlik_ekleri(admin_client, db_path):
    _pazarlik_seed(db_path)
    _sql(db_path, "UPDATE purchase_orders SET payment_terms = NULL")
    r = admin_client.get(f"/api/yonetici/pazarlik/{S1}").json()
    e = r["ekler"]
    det = admin_client.get(f"/api/suppliers/{S1}").json()
    assert e["teslim_suresi_gun"] == det["lead_times"]["avg_order_to_stock"]
    liste = admin_client.get("/api/suppliers/", params={"page_size": 100}).json()
    satir = next(x for x in liste["data"] if x["id"] == S1)
    assert e["acik_gecikmis_siparis"] == satir["risk"]["delayed_orders"] and e["segment"] == satir["segment"]
    assert e["son_siparis"] == {"order_id": 2, "order_no": "S-2", "tarih": "2025-04-10"}
    assert e["vade"] is None                                                     # veri yok → alan yok, uydurma yok
    k = e["kardes"]
    row = next(x for x in k["rows"] if x["product_id"] == P1 and x["firma_id"] == A)
    assert row["son_fiyat"] == 110.0                                             # S1'in A'ya son fiyatı
    assert (row["kardes_birim_fiyat"], row["kardes_firma_id"], row["kardes_tedarikci_id"]) == (60.0, B, SB)
    assert row["kardes_tedarikci"] == f"{GIZLI}-TED" and row["daha_ucuz"] is True
    _sql(db_path, "UPDATE purchase_orders SET payment_terms = '60 gun' WHERE id IN (1, 2)")
    v = admin_client.get(f"/api/yonetici/pazarlik/{S1}").json()["ekler"]["vade"]
    assert v["en_sik"] == "60 gun" and v["siparis"] == 2 and v["siparis_toplam"] == 2


def test_pazarlik_ekleri_firma_kapsami_sizmaz(admin_client, db_path):
    _pazarlik_seed(db_path)
    _sql(db_path, f"UPDATE purchase_orders SET payment_terms = '{GIZLI}-VADE', buyer = '{GIZLI}-ALICI' WHERE company_id = {B}")
    m = _yonetici_profili(admin_client, "MudurAC", firmalar=[A, C])
    r = m.get(f"/api/yonetici/pazarlik/{S1}")
    assert r.status_code == 200
    _sizmaz(r)
    row = next(x for x in r.json()["ekler"]["kardes"]["rows"] if x["product_id"] == P1)
    assert (row["kardes_birim_fiyat"], row["kardes_firma_id"], row["kardes_tedarikci_id"]) == (80.0, C, S2)
    assert "60.0" not in json.dumps(r.json()["ekler"])


# ═══ 4. Kategori paneli ekleri ══════════════════════════════════════════════════════════════════════════════════════

def test_kategori_ekleri(admin_client, db_path):
    _seed(db_path, [(1, A, S1, "2025-03-10", None, "T-Z", [(P1, 1, 300)]),          # T-Z talep bağı (B2: pencere = olası)
                    (2, A, S2, "2025-03-11", None, None, [(P2, 1, 100)]),
                    (3, A, S2, "2025-04-11", None, None, [(P2, 1, 100)])],
          teklifler=[("T-Z", S3, A, P1, 200, "2025-03-01")])
    _sql(db_path, "UPDATE order_items SET delivery_status = 'OK' WHERE order_id = 2",
         "UPDATE order_items SET delivery_status = 'EKSIK' WHERE order_id = 3")
    r = admin_client.get(f"/api/yonetici/kategori/{KAT_KOK}", params={"year": 2025}).json()
    t = {x["supplier_id"]: x for x in r["tedarikci"]["liste"]}
    assert t[S2]["otif_pct"] == 50.0 and t[S2]["otif_kalem"] == 2
    assert t[S1]["otif_pct"] is None and t[S1]["otif_kalem"] == 0                # durum bilinmiyor → veri yok
    liste = admin_client.get("/api/suppliers/", params={"page_size": 100, "year": 2025}).json()
    for x in liste["data"]:
        if x["id"] in t:
            assert t[x["id"]]["tek_kaynak_urun"] == x["risk"]["single_source_products"], x["id"]
    a = r["aylik_24"]
    assert len(a["aylar"]) == 24 and a["aylar"][-1]["ay"] == "2025-12" and a["aylar"][0]["ay"] == "2024-01"
    ay = {x["ay"]: x["tutar_try"] for x in a["aylar"]}
    assert ay["2025-03"] == 400.0 and ay["2025-04"] == 100.0
    assert ay["2025-02"] is None and ay["2025-05"] is None                       # veri aralığı dışı → veri yok
    kt = r["kacan_tasarruf"]
    assert kt["durum"] == "hesaplandi"
    if kt["durum"] == "hesaplandi":
        assert kt["tutar_try"] == 100.0 and kt["urun"] == 1
    alt = admin_client.get(f"/api/yonetici/kategori/{KAT_ALT}", params={"year": 2025}).json()
    assert alt["kacan_tasarruf"]["tutar_try"] in (0.0, None)


def test_kategori_ekleri_firma_kapsami_sizmaz(admin_client, db_path):
    _seed(db_path, [(1, A, S1, "2025-03-10", None, None, [(P1, 1, 300)]),
                    (2, B, SB, "2025-03-11", None, None, [(P1, 1, 777777.77)])])
    _sql(db_path, "UPDATE order_items SET delivery_status = 'OK'")
    m = _yonetici_profili(admin_client, "MudurK", firmalar=[A])
    r = m.get(f"/api/yonetici/kategori/{KAT_KOK}", params={"year": 2025})
    assert r.status_code == 200
    _sizmaz(r)
    assert [x["supplier_id"] for x in r.json()["tedarikci"]["liste"]] == [S1]
    assert sum(x["tutar_try"] or 0 for x in r.json()["aylik_24"]["aylar"]) == 300.0


# ═══ 5. Ctrl K ══════════════════════════════════════════════════════════════════════════════════════════════════════

def test_ctrl_k_yalniz_ekrani_acik_kullanicida(admin_client, db_path):
    _seed(db_path, [])
    j = admin_client.get("/api/ara", params={"q": "Yönetici Göstergeleri"}).json()
    assert "/yonetici" in json.dumps(j["gruplar"], ensure_ascii=False)
    m = _yonetici_profili(admin_client, "MudurAra")
    assert "/yonetici" in json.dumps(m.get("/api/ara", params={"q": "gösterge"}).json()["gruplar"], ensure_ascii=False)
    _kullanici(admin_client, "izl", _yerlesik(admin_client, "izleyici"))
    izl = _istemci("izl")
    for q in ("yönetici", "gösterge", "Yönetici Göstergeleri", "pazarlık kartı"):
        j = izl.get("/api/ara", params={"q": q}).json()
        assert "/yonetici" not in json.dumps(j["gruplar"], ensure_ascii=False), q
        assert "Göstergeleri" not in json.dumps([j["gruplar"], j.get("oneriler")], ensure_ascii=False), q


# ═══ 6. Profil listesi ekran sayısı gizliyi saymaz ══════════════════════════════════════════════════════════════════

def test_profiller_ekran_sayisi_gizliyi_saymaz(admin_client, db_path):
    from app import yetki_profili as YP
    j = admin_client.get("/api/auth/profiller").json()
    gorunur = len([k for k in YP.EKRAN_ANAHTARLARI if k not in YP.GIZLI_EKRANLAR])
    assert j["ekran_toplam"] == gorunur == 15   # Tur 47-L: + Açık siparişler · 47-O: + Talepler · 53-P6: + Tanımlar
    yon = next(p for p in j["profiller"] if p["yerlesik"] == "yonetici")
    assert "yonetici" in yon["ekranlar"] and yon["ekran_sayisi"] == 15 and yon["ekran_toplam"] == 15   # 53-P6: + Tanımlar
    for p in j["profiller"]:
        assert p["ekran_sayisi"] == len([k for k in p["ekranlar"] if k not in YP.GIZLI_EKRANLAR]), p["ad"]
