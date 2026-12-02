"""Tur 31-A — Ekip / kişi KPI sunucu katmanı (satınalmacı · talepçi · onaycı). Tüm veri UYDURMA.

Zincir     approval_info metni → [(kademe, kişi, zaman|None)]; yer tutucu (2100/1975, boş ad) onay sayılmaz; bozuk parça
           sessiz atlanmaz (sayaç); kademe süresi = bu − önceki kademe, 1. kademe − sipariş tarihi; negatif atlanır + sayılır.
Göç        purchase_orders.buyer (ALTER ADD COLUMN, idempotent, mevcut satır NULL, satır varsa yedek).
İçe akt.   "Satınalmacı" başlığı → buyer; çok kalemli siparişte en sık dolu değer (T29A K2).
Kişi       Türkçe-doğru normalize anahtar; öneri (baş harf+soyad / küçük mesafe); birleştir + geri al KAYDI DEĞİŞTİRMEZ.
KPI        elle hesaplı küçük veri; az veri / ekip eşiği; kapsam uyarısı; portföy farkı.
Yetki      kişi izni yok → kişi listesi boş + kilit, kişi ucu 403; başka firma 403; girişsiz 401; A izleyicisi B'yi görmez.
"""
import io
import json
import os
import re
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

KOK = Path(__file__).resolve().parents[1]


# ─── Ortak tohum ───────────────────────────────────────────────────────────────────────────────────────────────────

from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _q(db_path, sql, params=()):
    c = sqlite3.connect(db_path)
    try:
        return c.execute(sql, params).fetchall()
    finally:
        c.close()


def _tohum(db_path):
    """Firma 1 (A) elle hesaplı; firma 2 (B) GIZLI işaretli (yetki testi)."""
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Uyd Firma A'), (2, 'B02', 'GIZLI-B-FIRMA');
        INSERT INTO suppliers(id, name, vkn) VALUES (1, 'Uyd Ted 1', '1001'), (2, 'Uyd Ted 2', '1002'),
                                                    (3, 'GIZLI-B-TED', '9999');
        INSERT INTO product_categories(id, name) VALUES (1, 'Uyd Grup X'), (2, 'Uyd Grup Y');
        INSERT INTO products(id, code, name, category_id) VALUES (1, 'UX1', 'Uyd Urun X', 1),
                                                                (2, 'UY1', 'Uyd Urun Y', 2),
                                                                (3, 'GB1', 'GIZLI-B-URUN', 2);
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, currency,
                                    exchange_rate, approval_info, buyer) VALUES
          (1, 'S1', 1, 1, '2026-01-10', '2026-01-13', 'TRY', 1,
           '1 - UYD ONAYCI BIR / 11.01.2026 10:00:00 || 2 - UYD ONAYCI IKI / 13.01.2026 10:00:00', 'Uyd Ayşe Demir'),
          (2, 'S2', 1, 1, '2026-02-01', NULL, 'TRY', 1,
           '1 - UYD ONAYCI BIR / 02.02.2026 00:00:00 || 2 -  / 01.01.2100 00:00:00', 'UYD  AYŞE DEMİR.'),
          (3, 'S3', 1, 2, '2026-02-05', '2026-02-04', 'TRY', 1,
           '1 - UYD ONAYCI BIR / 04.02.2026 00:00:00', 'Uyd Mehmet Kaya'),
          (4, 'S4', 1, 2, '2026-03-01', NULL, 'TRY', 1, 'bozuk onay metni', NULL),
          (5, 'B-SIP-9', 2, 3, '2026-02-01', '2026-02-03', 'TRY', 1,
           '1 - GIZLI-B-ONAYCI / 03.02.2026 00:00:00', 'GIZLI-B-ALICI');
        INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status, req_no)
        VALUES (1, 1, 1, 100, 100, 'OK', 'T1'),
               (2, 1, 1, 200, 200, 'Hiç', NULL),
               (3, 2, 1, 300, 300, 'OK', NULL),
               (4, 2, 1, 400, 400, 'OK', NULL),
               (5, 3, 1, 777777.77, 777777.77, 'OK', 'B-T9');
        INSERT INTO requisitions(id, req_no, company_id, request_date, requestor) VALUES
          (1, 'T1', 1, '2026-01-02', 'Uyd Ali Veli'),
          (2, 'T2', 1, '2026-01-05', 'uyd ali veli'),
          (3, 'T3', 1, '2026-01-20', 'Uyd Can Er'),
          (4, 'T4', 1, '2026-01-21', NULL),
          (5, 'B-T9', 2, '2026-01-21', 'GIZLI-B-TALEPCI');
        INSERT INTO requisition_items(requisition_id, line_no, product_id, quantity) VALUES
          (1, 1, 1, 1), (2, 1, 1, 1), (3, 1, 2, 1), (4, 1, 2, 1), (5, 1, 3, 1);
    """)
    c.commit()
    c.close()


def _ayar(admin, **kw):
    r = admin.post("/api/ekip/ayar", json=kw)
    assert r.status_code == 200, r.text
    return r.json()


def _ozet(c, rol, **params):
    r = c.get("/api/ekip/ozet", params={"rol": rol, **params})
    assert r.status_code == 200, r.text
    return r.json()


def _kisi(d, ad_icerir):
    return next(k for k in d["kisiler"] if ad_icerir.lower() in k["ad"].lower())


# ─── 1. Onay zinciri çözümleyici ───────────────────────────────────────────────────────────────────────────────────

def test_zincir_dort_kademe_yer_tutucu_ve_bozuk_parca():
    from app.services.ekip.onay_zinciri import zinciri_coz
    z = zinciri_coz("1 - AD BIR / 01.03.2026 08:00:00 || 2 - AD IKI / 02.03.2026 08:00:00 || "
                    "3 - AD UC / 01.01.1975 00:00:00 || 4 -  / 01.01.2100 00:00:00")
    assert [(a["kademe"], a["kisi"], a["onaylandi"]) for a in z["adimlar"]] == [
        (1, "AD BIR", True), (2, "AD IKI", True), (3, "AD UC", False), (4, None, False)]
    assert z["adimlar"][3]["zaman"] is None and z["adimlar"][2]["zaman"] is None
    assert z["ayristirilamadi"] == 0
    b = zinciri_coz("1 - AD BIR / 01.03.2026 08:00:00 || saçma parça || 2 - AD IKI / 99.99.2026 08:00:00")
    assert b["ayristirilamadi"] == 1                              # tanınmayan parça sayılır, sessiz atlanmaz
    assert [a["onaylandi"] for a in b["adimlar"]] == [True, False]  # geçersiz tarih onay sayılmaz
    assert zinciri_coz(None) == {"adimlar": [], "ayristirilamadi": 0}
    assert zinciri_coz("tamamen bozuk")["ayristirilamadi"] == 1


def test_zincir_kademe_sureleri_negatif_ve_siparis_tarihsiz():
    from app.services.ekip.onay_zinciri import kademe_sureleri, zinciri_coz
    z = zinciri_coz("1 - A / 11.01.2026 12:00:00 || 2 - B / 13.01.2026 12:00:00 || 3 - C / 12.01.2026 12:00:00")
    s = kademe_sureleri(z["adimlar"], "2026-01-10")
    assert [(x["kademe"], x["gun"], x["neden"]) for x in s] == [(1, 1.5, None), (2, 2.0, None), (3, None, "negatif")]
    s2 = kademe_sureleri(z["adimlar"], None)
    assert s2[0]["gun"] is None and s2[0]["neden"] == "siparis_tarihi_yok" and s2[1]["gun"] == 2.0
    # önceki kademe onaysız → bu kademenin süresi bilinmez
    z3 = zinciri_coz("1 -  / 01.01.2100 00:00:00 || 2 - B / 13.01.2026 12:00:00")
    assert kademe_sureleri(z3["adimlar"], "2026-01-10")[0]["neden"] == "onceki_onaysiz"


# ─── 2. Göç ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_goc_satinalmaci_sutunu_eski_sema_idempotent_yedekli(db_path):
    import app.database as D
    from app.services import backup
    D.init_db()
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1, '01', 'Uyd Firma')")
    c.execute("INSERT INTO purchase_orders(order_no, company_id, approval_date, order_key) VALUES('E1', 1, '2026-01-05', 'E1')")
    c.execute("ALTER TABLE purchase_orders DROP COLUMN buyer")             # eski şema (T31A öncesi)
    c.commit()
    eski = [r[1] for r in c.execute("PRAGMA table_info(purchase_orders)")]      # sanal dönem sütunu hariç
    once = c.execute(f"SELECT {', '.join(eski)} FROM purchase_orders").fetchall()
    c.close()
    D.init_db()
    D.init_db()                                                             # ikinci koşu: değişiklik yok
    c = sqlite3.connect(db_path)
    cols = [r[1] for r in c.execute("PRAGMA table_info(purchase_orders)")]
    assert cols.count("buyer") == 1 and cols[-1] == "buyer"
    sonra = c.execute(f"SELECT {', '.join(cols)} FROM purchase_orders").fetchall()
    assert [r[:-1] for r in sonra] == once and all(r[-1] is None for r in sonra)   # hiçbir değer türetilmez
    assert D.goc_t31a_satinalmaci(c) is False
    c.close()
    assert any("goc-t31a" in n for n in os.listdir(backup.backup_dir()))


# ─── 3. İçe aktarma ────────────────────────────────────────────────────────────────────────────────────────────────

def test_satinalmaci_alan_tanimi_ve_esleme():
    from app.services.importer import DATA_TYPES, PO_KAYNAK, BASLIK_ILK_DOLU, suggest_mapping
    f = DATA_TYPES["orders"]["fields"]["buyer"]
    assert f["label"] == "Satınalmacı" and f["kaynak"] == "dosya" and not f["required"]
    assert PO_KAYNAK["buyer"] == ("buyer",) and "buyer" in BASLIK_ILK_DOLU
    for baslik in ("Satınalmacı", "Satın Almacı", "Buyer", "Satınalma Sorumlusu"):
        assert suggest_mapping(["Sipariş No", baslik], "orders")["buyer"] == 1, baslik
    assert "satinalmaci" not in DATA_TYPES["orders"]["fields"]           # aynı başlık iki alana önerilmez


def test_yukleme_satinalmaci_cok_kalemde_en_sik_dolu(admin_client, db_path):
    bas = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Sipariş Tarihi", "Tutar", "Satınalmacı"]
    satir = [["S1", "01", "Uyd Ted", "Uyd Urun 1", "03.01.2026", "10", "Uyd Alıcı Y"],
             ["S1", "01", "Uyd Ted", "Uyd Urun 2", "03.01.2026", "10", "Uyd Alıcı X"],
             ["S1", "01", "Uyd Ted", "Uyd Urun 3", "03.01.2026", "10", ""],
             ["S1", "01", "Uyd Ted", "Uyd Urun 4", "03.01.2026", "10", "Uyd Alıcı X"],
             ["S2", "01", "Uyd Ted", "Uyd Urun 1", "04.01.2026", "10", ""]]
    esleme = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "order_date": 4,
              "amount_excl_tax": 5, "buyer": 6}
    r = admin_client.post("/api/import/paste/apply", json={
        "metin": "".join("\t".join(x) + "\r\n" for x in [bas] + satir), "ilk_satir_baslik": True,
        "data_type": "orders", "mapping": esleme, "mode": "merge", "match_key": "order_no", "dry_run": False,
        "binlik_nokta": False, "gerekce": "", "replace_onay": False})
    assert r.status_code == 200, r.text[:500]
    assert dict(_q(db_path, "SELECT order_no, buyer FROM purchase_orders")) == {"S1": "Uyd Alıcı X", "S2": None}
    assert _q(db_path, "SELECT extra FROM purchase_orders WHERE order_no='S1'")[0][0] in (None, "{}")


# ─── 4. Kişi normalizasyonu / öneri / birleştir / geri al ──────────────────────────────────────────────────────────

def test_kisi_anahtari_turkce_dogru():
    from app.services.ekip.kisi import ad_anahtari
    assert ad_anahtari("Ayşe Demir") == ad_anahtari("AYŞE  DEMİR.") == "AYŞE DEMİR"
    assert ad_anahtari("ışık ılgaz") == "IŞIK ILGAZ"
    assert ad_anahtari("  ") is None and ad_anahtari(None) is None


def test_olasi_tekrar_onerileri_guven_ve_kayit():
    from app.services.ekip.kisi import oneriler
    say = {"AHMET YILMAZ": {"yazimlar": {"Ahmet Yılmaz": 5}, "kayit": 5},
           "A YILMAZ": {"yazimlar": {"A.YILMAZ": 3}, "kayit": 3},
           "AYILMAZ": {"yazimlar": {"AYILMAZ": 1}, "kayit": 1},
           "MEHMET KAYA": {"yazimlar": {"Mehmet Kaya": 4, "MEHMET KAYA": 2}, "kayit": 6},
           "MEHMET KAYAA": {"yazimlar": {"Mehmet Kayaa": 1}, "kayit": 1},
           "ZEYNEP ER": {"yazimlar": {"Zeynep Er": 2}, "kayit": 2}}
    o = oneriler(say)
    grup = {frozenset(x["anahtarlar"]): x for x in o}
    ay = grup[frozenset({"AHMET YILMAZ", "A YILMAZ", "AYILMAZ"})]
    assert ay["kayit"] == 9 and 0 < ay["guven"] <= 1
    mk = grup[frozenset({"MEHMET KAYA", "MEHMET KAYAA"})]
    assert mk["kayit"] == 7
    assert not any("ZEYNEP ER" in x["anahtarlar"] for x in o)
    # aynı anahtarın farklı yazımları zaten tek kişidir: bilgi olarak döner (otomatik)
    assert any(x["tur"] == "ayni_anahtar" and x["anahtarlar"] == ["MEHMET KAYA"] and x["otomatik"] for x in o)


def test_birlestir_geri_al_kayit_degismez(admin_client, db_path):
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    once = _q(db_path, "SELECT * FROM purchase_orders ORDER BY id")
    d = _ozet(admin_client, "satinalmaci", company_id=1)
    assert len(d["kisiler"]) == 2
    r = admin_client.post("/api/ekip/kisi-esleme", json={"kanonik": "Uyd Ayşe Demir",
                                                          "yazimlar": ["Uyd Ayşe Demir", "Uyd Mehmet Kaya"]})
    assert r.status_code == 200, r.text
    gid = r.json()["grup"]["id"]
    assert r.json()["etkilenen_kayit"] == 3
    d2 = _ozet(admin_client, "satinalmaci", company_id=1)
    assert [(k["ad"], k["n"]) for k in d2["kisiler"]] == [("Uyd Ayşe Demir", 3)]
    assert _q(db_path, "SELECT * FROM purchase_orders ORDER BY id") == once                # KAYIT DEĞİŞMEDİ
    g = admin_client.get("/api/ekip/kisi-esleme").json()
    assert any(x["id"] == gid and not x["geri_alindi"] for x in g["gruplar"])
    r = admin_client.post(f"/api/ekip/kisi-esleme/{gid}/geri-al")
    assert r.status_code == 200, r.text
    assert len(_ozet(admin_client, "satinalmaci", company_id=1)["kisiler"]) == 2
    assert _q(db_path, "SELECT * FROM purchase_orders ORDER BY id") == once
    assert admin_client.post("/api/ekip/kisi-esleme/yok-boyle/geri-al").status_code == 404


def test_kullanici_kodu_ad_tablosu(admin_client, db_path):
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET buyer='UYD01' WHERE id=3")
    c.commit()
    c.close()
    r = admin_client.post("/api/ekip/kisi-esleme/kod", json={"kodlar": {"uyd01": "Uyd Mehmet Kaya"}})
    assert r.status_code == 200, r.text
    d = _ozet(admin_client, "satinalmaci", company_id=1)
    assert sorted(k["ad"] for k in d["kisiler"]) == ["Uyd Ayşe Demir", "Uyd Mehmet Kaya"]


# ─── 5. KPI (elle hesap) ───────────────────────────────────────────────────────────────────────────────────────────

def test_satinalmaci_kpi_elle_hesap(admin_client, db_path):
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=2)
    d = _ozet(admin_client, "satinalmaci", company_id=1)
    assert d["veri_var"] is True
    # kapsam: 4 siparişin 3'ünde satınalmacı dolu → %75 < %95 → uyarı
    assert d["kapsam"]["toplam"] == 4 and d["kapsam"]["dolu"] == 3 and d["kapsam"]["oran_pct"] == 75.0
    assert d["kapsam_uyari"]
    ay, me = _kisi(d, "ayşe"), _kisi(d, "mehmet")
    assert ay["n"] == 2 and ay["hacim_adet"] == 2 and ay["hacim_tutar_tl"] == 300.0
    assert me["n"] == 1 and me["hacim_tutar_tl"] == 300.0
    assert ay["kpi"]["tam_teslim_pct"] == 50.0 and me["kpi"]["tam_teslim_pct"] == 100.0
    assert ay["kpi"]["kalem_siparis"] == 1.0
    # Tur 37-F (KAPI kararı): döngü = talep → sipariş (aylık seriyle aynı tanım). S1'in bağlı talebi T1 (02.01) → 10.01
    # = 8 gün; S2 talepsiz → veri yok, sayıya girmez. Mehmet'in tek siparişi talepsiz → null (0 değil). Sözleşme yok → null
    assert ay["kpi"]["dongu_gun"] == 8.0 and ay["kpi_n"]["dongu_gun"] == 1
    assert me["kpi"]["dongu_gun"] is None and me["kpi_n"]["dongu_gun"] == 0
    assert ay["kpi"]["sozlesme_pay_pct"] is None
    tanim = {t["anahtar"]: t for t in d["kpi_tanimlari"]}
    assert tanim["dongu_gun"]["durum"] == "hesaplandi" and tanim["dongu_gun"]["gerekli_alan"]
    assert tanim["sozlesme_pay_pct"]["durum"] == "hesaplanmiyor"   # Tur 94-E: içe aktarmada sözleşme alanı yok
    assert tanim["tam_teslim_pct"]["tanim"]                                   # (i) metni kodun dayanak alanında
    assert d["ekip"]["kisi_sayisi"] == 2 and d["ekip"]["hacim_tutar_tl"] == 600.0
    assert d["ekip"]["medyanlar"]["tam_teslim_pct"] == 75.0 and d["ekip"]["medyan_cizgisi"] is True
    assert ay["medyan_konum"]["tam_teslim_pct"] == "alt" and me["medyan_konum"]["tam_teslim_pct"] == "ust"
    assert len(d["sparkline_aylari"]) == 12 and d["sparkline_aylari"][-1] == "2026-03"
    sp = dict((x["ay"], x["adet"]) for x in ay["sparkline"])
    assert sp["2026-01"] == 1 and sp["2026-02"] == 1


def test_az_veri_ve_ekip_esigi(admin_client, db_path):
    _tohum(db_path)
    d = _ozet(admin_client, "satinalmaci", company_id=1)                     # varsayılan eşik 20 / ekip 5
    assert d["esikler"]["az_veri_esik"] == 20 and d["esikler"]["ekip_esik"] == 5
    assert all(k["az_veri"] for k in d["kisiler"])
    assert d["ekip"]["medyan_cizgisi"] is False and d["ekip"]["medyanlar"]["tam_teslim_pct"] is None
    assert all(v is None for k in d["kisiler"] for v in k["medyan_konum"].values())
    _ayar(admin_client, az_veri_esik=2, ekip_esik=1)                          # yalnız Ayşe n ≥ 2
    d = _ozet(admin_client, "satinalmaci", company_id=1)
    assert not _kisi(d, "ayşe")["az_veri"] and _kisi(d, "mehmet")["az_veri"]
    assert d["ekip"]["medyanlar"]["tam_teslim_pct"] == 50.0                   # az veri medyana girmez


def test_onayci_kpi_ve_zincir_elle_hesap(admin_client, db_path):
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    d = _ozet(admin_client, "onayci", company_id=1)
    bir, iki = _kisi(d, "onayci bir"), _kisi(d, "onayci iki")
    assert bir["n"] == 3 and iki["n"] == 1                                    # S3 onayı sayılır, süresi negatif
    assert bir["kpi"]["kuyruk_medyan_gun"] == pytest.approx((17 / 12 + 1.0) / 2, abs=1e-3)
    assert iki["kpi"]["kuyruk_medyan_gun"] == 2.0
    assert d["kapsam"]["ayristirilamadi"] == 1 and d["kapsam"]["negatif_sure"] == 1
    # ekip tutarı: aynı siparişi iki kişi onaylasa da BİR kez (S1 100 + S2 200 + S3 300; kişi toplamı 700 olurdu)
    assert d["ekip"]["hacim_tutar_tl"] == 600.0 and d["ekip"]["hacim_adet"] == 4
    z = admin_client.get("/api/ekip/onay-zinciri", params={"company_id": 1}).json()
    k = {x["kademe"]: x for x in z["kademeler"]}
    assert k[1]["n"] == 2 and k[1]["ortalama_gun"] == pytest.approx((17 / 12 + 1.0) / 2, abs=1e-3)
    assert k[2]["n"] == 1 and k[2]["medyan_gun"] == 2.0
    assert z["en_uzun_kademe"] == 2
    assert z["uzunluk_dagilimi"] == [{"kademe_sayisi": 1, "siparis": 1}, {"kademe_sayisi": 2, "siparis": 2}]
    assert z["ayristirilamadi"] == 1 and z["negatif_sure"] == 1 and z["bekleyen_kademe"] == 1


def test_toplu_onay_ayni_dakikada(admin_client, db_path):
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1, toplu_onay_adet=5)
    c = sqlite3.connect(db_path)
    for i in range(5):
        c.execute("INSERT INTO purchase_orders(order_no, company_id, order_date, currency, approval_info) "
                  "VALUES(?, 1, '2026-03-01', 'TRY', ?)", (f"TP{i}", f"1 - UYD TOPLU / 02.03.2026 09:15:{10 + i}"))
    c.execute("INSERT INTO purchase_orders(order_no, company_id, order_date, currency, approval_info) "
              "VALUES('TP9', 1, '2026-03-01', 'TRY', '1 - UYD TOPLU / 02.03.2026 09:16:00')")
    c.commit()
    c.close()
    d = _ozet(admin_client, "onayci", company_id=1)
    assert _kisi(d, "toplu")["kpi"]["toplu_onay"] == 5 and _kisi(d, "onayci bir")["kpi"]["toplu_onay"] == 0


def test_talepci_kpi_elle_hesap(admin_client, db_path):
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1, mukerrer_gun=7)
    d = _ozet(admin_client, "talepci", company_id=1)
    ali, can = _kisi(d, "ali veli"), _kisi(d, "can er")
    assert ali["n"] == 2 and can["n"] == 1
    assert ali["kpi"]["donusum_pct"] == 50.0 and can["kpi"]["donusum_pct"] == 0.0
    assert ali["kpi"]["mukerrer"] == 1 and can["kpi"]["mukerrer"] == 0
    assert ali["kpi"]["acil_pct"] is None and ali["kpi"]["ret_pct"] is None and ali["kpi"]["ilk_onay_gun"] is None
    assert d["kapsam"]["toplam"] == 4 and d["kapsam"]["dolu"] == 3


def test_rol_icin_veri_yok_bos_durum(admin_client, db_path):
    _tohum(db_path)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET buyer=NULL")
    c.commit()
    c.close()
    d = _ozet(admin_client, "satinalmaci")
    assert d["veri_var"] is False and d["kisiler"] == [] and d["bos_durum"]["gerekli_alan"] == "Satınalmacı"
    assert d["ekip"]["hacim_tutar_tl"] is None                                # 0 değil
    assert admin_client.get("/api/ekip/ozet", params={"rol": "yok"}).status_code == 422


def test_kisi_cekmecesi_sekmeler_ve_portfoy(admin_client, db_path):
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1, portfoy_fark_pct=50)
    d = _ozet(admin_client, "satinalmaci", company_id=1)
    ay, me = _kisi(d, "ayşe"), _kisi(d, "mehmet")
    # Ayşe %100 Grup X, Mehmet %100 Grup Y; ekip %50/%50 → ikisinin de farkı %50 → çip
    assert ay["portfoy_farki"] is True and me["portfoy_farki"] is True
    r = admin_client.get(f"/api/ekip/kisi/{ay['kisi_id']}", params={"rol": "satinalmaci", "company_id": 1})
    assert r.status_code == 200, r.text
    k = r.json()
    assert k["bulundu"] is True and k["ad"] == "Uyd Ayşe Demir"
    assert sorted(k["yazimlar"]) == ["UYD  AYŞE DEMİR.", "Uyd Ayşe Demir"]
    assert k["isler"]["toplam"] == 2 and {x["kimlik"] for x in k["isler"]["satirlar"]} == {1, 2}
    assert all(x["tur"] == "siparis" for x in k["isler"]["satirlar"])
    p = {g["grup"]: g for g in k["portfoy"]["gruplar"]}
    assert p["Uyd Grup X"]["pay_pct"] == 100.0 and p["Uyd Grup X"]["ekip_pay_pct"] == 50.0
    assert k["portfoy"]["fark_pct"] == 50.0 and k["portfoy"]["portfoy_farki"] is True
    assert k["ozet"]["kpi"]["tam_teslim_pct"]["deger"] == 50.0
    # sayfalama
    k2 = admin_client.get(f"/api/ekip/kisi/{ay['kisi_id']}",
                          params={"rol": "satinalmaci", "company_id": 1, "sayfa": 2, "sayfa_boyu": 1}).json()
    assert len(k2["isler"]["satirlar"]) == 1 and k2["isler"]["toplam"] == 2
    # bilinmeyen kişi: 200 + bulundu=false (varlık sızmaz)
    y = admin_client.get("/api/ekip/kisi/abc", params={"rol": "satinalmaci"}).json()
    assert y["bulundu"] is False


def test_kisi_cekmecesi_veri_tarihi(admin_client, db_path):
    """Z2: kişi çekmecesi göreli tarihi (Son 30 gün…) bugüne değil SUNUCUNUN veri tarihine göre süzer → yanıt
    `reference_date` taşır: tedarikçi ucuyla aynı hesap (ref_date_firma: firma kapsamına uyar, yıla uymaz)."""
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    ay = _kisi(_ozet(admin_client, "satinalmaci", company_id=1), "ayşe")
    beklenen = _q(db_path, "SELECT MAX(donem_tarihi) FROM purchase_orders WHERE company_id = 1 AND donem_tarihi IS NOT NULL")[0][0][:10]
    for params in ({"company_id": 1}, {"company_id": 1, "year": int(beklenen[:4]) - 1}):
        k = admin_client.get(f"/api/ekip/kisi/{ay['kisi_id']}", params={"rol": "satinalmaci", **params}).json()
        assert k["reference_date"] == beklenen, params
    sid = _q(db_path, "SELECT supplier_id FROM purchase_orders WHERE company_id = 1 AND supplier_id IS NOT NULL LIMIT 1")[0][0]
    t = admin_client.get(f"/api/suppliers/{sid}", params={"company_id": 1}).json()
    assert t["basis"]["reference_date"] == beklenen


def test_kisi_iki_rolde_baglanir(admin_client, db_path):
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE requisitions SET requestor='UYD AYŞE DEMİR' WHERE id=3")
    c.commit()
    c.close()
    d = _ozet(admin_client, "satinalmaci", company_id=1)
    assert _kisi(d, "ayşe")["diger_roller"] == {"talepci": 1}


# ─── 6. Yetki ──────────────────────────────────────────────────────────────────────────────────────────────────────

def _izleyici(admin, ad, firmalar):
    r = admin.post("/api/auth/users", json={"username": ad, "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == ad)
    _firma_ver(admin, uid, firmalar, tum=False)
    from app.main import app
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": ad, "password": "Gecici-1234"}).status_code == 200
    assert c.post("/api/auth/change-password",
                  json={"old_password": "Gecici-1234", "new_password": "Izleyici-A-2026"}).status_code == 200
    return c


def test_yetki_kisi_izni_yoksa_ekip_toplami_ve_kilit(admin_client, db_path):
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    v = _izleyici(admin_client, "izle_a", [1])
    d = _ozet(v, "satinalmaci")
    assert d["kisi_izni"] is False and d["kisiler"] == [] and d["kilit_notu"]
    assert d["ekip"]["kisi_sayisi"] == 2 and d["ekip"]["hacim_tutar_tl"] == 600.0      # yalnız A
    assert v.get("/api/ekip/kisi/abc", params={"rol": "satinalmaci"}).status_code == 403
    assert v.get("/api/ekip/kisi-esleme").status_code == 403
    assert v.post("/api/ekip/ayar", json={"az_veri_esik": 3}).status_code == 403
    assert v.get("/api/ekip/ozet", params={"rol": "satinalmaci", "company_id": 2}).status_code == 403
    assert "GIZLI" not in json.dumps(v.get("/api/ekip/onay-zinciri").json())


def _kisi_profili(admin, ad, firmalar):
    """Tur 32-A: "Kişi bazlı veriyi görebilir" = profilin `ekip.kisi` anahtarı (eski ayar kisi_izinli_roller)."""
    from app import yetki_profili as YP
    r = admin.post("/api/auth/profiller", json={
        "ad": "Ekip kisi", "tum_firmalar": False, "firmalar": firmalar, "kurallar": [],
        "ekranlar": sorted(YP.IZLEYICI_EKRANLARI | {"ekip.kisi"})})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == ad)
    assert admin.put(f"/api/auth/users/{uid}/profil", json={"profile_id": r.json()["id"]}).status_code == 200


def test_yetki_kisi_izni_verilince_yalniz_izinli_firma(admin_client, db_path):
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    v = _izleyici(admin_client, "izle_a", [1])
    _kisi_profili(admin_client, "izle_a", [1])
    for rol in ("satinalmaci", "talepci", "onayci"):
        d = _ozet(v, rol)
        assert d["kisi_izni"] is True and d["kisiler"], rol
        assert "GIZLI" not in json.dumps(d) and "777777" not in json.dumps(d), rol
        for k in d["kisiler"]:
            r = v.get(f"/api/ekip/kisi/{k['kisi_id']}", params={"rol": rol})
            assert r.status_code == 200 and "GIZLI" not in r.text and "777777" not in r.text
    # B kişisinin kimliği A izleyicisine "bulunamadı" (var olmayan kimlikle aynı)
    from app.services.ekip.kisi import kisi_kimligi
    b_id = kisi_kimligi("GIZLI-B-ALICI")
    assert v.get(f"/api/ekip/kisi/{b_id}", params={"rol": "satinalmaci"}).json()["bulundu"] is False
    admin = _ozet(admin_client, "satinalmaci")
    assert any("GIZLI" in k["ad"] for k in admin["kisiler"])                 # yönetici tümünü görür


def test_girissiz_401(client, db_path):
    for yol in ("/api/ekip/ozet?rol=satinalmaci", "/api/ekip/kisi/abc", "/api/ekip/onay-zinciri",
                "/api/ekip/kisi-esleme", "/api/ekip/ayar"):
        assert client.get(yol).status_code == 401, yol


def test_ayar_dogrulama_ve_varsayilanlar(admin_client):
    d = admin_client.get("/api/ekip/ayar").json()
    assert d["ayar"] == {"az_veri_esik": 20, "ekip_esik": 5, "portfoy_fark_pct": 50.0, "toplu_onay_adet": 5,
                         "yavas_gun": 7, "yavas_tutar_mn_tl": 10.0, "mukerrer_gun": 7}
    assert admin_client.post("/api/ekip/ayar", json={"az_veri_esik": -1}).status_code == 422
    assert admin_client.post("/api/ekip/ayar", json={"bilinmeyen": 1}).status_code == 422
    assert admin_client.post("/api/ekip/ayar", json={"kisi_izinli_roller": ["patron"]}).status_code == 422
    # Tur 32-A: kişi izni artık profilde — eski ayar anahtarı geçerli değerle de reddedilir (iki kaynak olmasın)
    r = admin_client.post("/api/ekip/ayar", json={"kisi_izinli_roller": ["admin", "viewer"]})
    assert r.status_code == 422 and "profil" in r.text


def test_firma_yetki_detektoru_ekip_uclarini_gezer():
    from tests.test_firma_yetki_detektor import _get_rotalari
    yollar = {p: adlar for p, _, adlar in _get_rotalari()}
    for yol in ("/api/ekip/ozet", "/api/ekip/kisi/{kisi_id}", "/api/ekip/onay-zinciri", "/api/ekip/kisi-esleme",
                "/api/ekip/ayar"):
        assert yol in yollar, yol
    assert {"year", "company_id"} <= set(yollar["/api/ekip/ozet"])


# ─── 7. Evrensellik ────────────────────────────────────────────────────────────────────────────────────────────────

YASAK = re.compile(r"canias|logo\b|mikro\b|\bsap\b|netsis|denk|ambalaj", re.I)


def test_evrensellik_ekip_kodunda_sabit_ad_yok():
    dosyalar = list((KOK / "app" / "services" / "ekip").glob("*.py")) + [KOK / "app" / "routers" / "ekip.py"]
    assert len(dosyalar) >= 4
    for f in dosyalar:
        metin = f.read_text(encoding="utf-8")
        assert not YASAK.search(metin), f
        # büyük harfli "AD SOYAD" biçiminde sabit kişi adı dizgesi yok
        assert not re.search(r"[\"'][A-ZÇĞİÖŞÜ]{3,} [A-ZÇĞİÖŞÜ]{3,}[\"']", metin), f


# ─── 8. Tur 31-C: taze göz denetimi (DENETIM-31A) bulguları ───────────────────────────────────────────────────────

def _say(*adlar):
    from app.services.ekip.kisi import ad_anahtari
    d = {}
    for h in adlar:
        x = d.setdefault(ad_anahtari(h), {"yazimlar": {}, "kayit": 0})
        x["yazimlar"][h] = x["yazimlar"].get(h, 0) + 1
        x["kayit"] += 1
    return d


def _oneri_kumeleri(*adlar):
    from app.services.ekip.kisi import oneriler
    return {frozenset(o["anahtarlar"]): o for o in oneriler(_say(*adlar)) if not o["otomatik"]}


def test_t31c_oneri_gecissiz_kisa_bicim_belirsiz():
    """A~AHMET ve A~ALİ benzer ama AHMET≁ALİ → iki İKİLİ öneri (tek küme değil); kısa biçim iki kişiye uyduğu için
    güven düşük + belirsiz."""
    o = _oneri_kumeleri("A YILMAZ", "Ahmet Yılmaz", "Ali Yılmaz")
    assert set(o) == {frozenset({"A YILMAZ", "AHMET YILMAZ"}), frozenset({"A YILMAZ", "ALİ YILMAZ"})}
    assert all(x["belirsiz"] and x["guven"] == 0.5 for x in o.values())
    (x,) = _oneri_kumeleri("A YILMAZ", "Ahmet Yılmaz").values()
    assert x["tur"] == "bas_harf_soyad" and x["guven"] == 0.8 and not x["belirsiz"]


def test_t31c_oneri_harf_degisikligi_baska_kisidir():
    for a, b in (("Ahmet Yılmaz", "Mehmet Yılmaz"), ("Ayşe Kaya", "Ayşe Kara"), ("Can Yılmaz", "Canan Yılmaz"),
                 ("Ali Kaya", "Ali Kayan"), ("Ali Kaya", "Veli Kaya")):
        assert _oneri_kumeleri(a, b) == {}, (a, b)


def test_t31c_oneri_ascii_katlama_cift_harf_kisaltma():
    beklenen = {("Ahmet Yilmaz", "AHMET YILMAZ"): ("harf_katlama", 0.95),
                ("Ayse Cakir", "AYŞE ÇAKIR"): ("harf_katlama", 0.95),
                ("Mehmet Kayaa", "Mehmet Kaya"): ("duzenleme", 0.85),
                ("Meh. Yılmaz", "Mehmet Yılmaz"): ("kisaltma", 0.75),
                ("AYILMAZ", "Ahmet Yılmaz"): ("bitisik", 0.7)}
    for (a, b), (tur, guven) in beklenen.items():
        (x,) = _oneri_kumeleri(a, b).values()
        assert (x["tur"], x["guven"]) == (tur, guven), (a, b, x)
    from app.services.ekip.kisi import ad_anahtari
    assert ad_anahtari("Ahmet Yilmaz") != ad_anahtari("AHMET YILMAZ")     # kimlik değişmedi: yalnız öneri


def test_t31c_gercek_veri_uc_anahtarli_kume_artik_tek_oneri_degil():
    """DENETIM-31A: ERP dökümlerinde önerilen 3 anahtarlı bileşenin BİÇİMİ (uydurma adlarla) — bitişik 'E'+soyad,
    'H… SOYAD' ve bitişik 'H'+soyad; eski kural (mesafe ≤2, geçişli) üçünü tek öneri yapıyordu."""
    o = _oneri_kumeleri("EKORKUT", "Hasan Korkut", "HKORKUT")
    assert set(o) == {frozenset({"HASAN KORKUT", "HKORKUT"})}


def test_t31c_esleme_zincirleme():
    from app.services.ekip.kisi import Cozucu, ad_anahtari as k
    es = {"kodlar": {}, "gruplar": [
        {"kanonik": "Uyd Bb Kisi", "anahtarlar": [k("Uyd Aa Kisi"), k("Uyd Bb Kisi")]},
        {"kanonik": "Uyd Cc Kisi", "anahtarlar": [k("Uyd Bb Kisi"), k("Uyd Cc Kisi")]}]}
    c = Cozucu(es)
    assert c.coz("Uyd Aa Kisi")[0] == c.coz("uyd bb kisi")[0] == c.coz("Uyd Cc Kisi")[0] == k("Uyd Cc Kisi")
    es["gruplar"][1]["geri_alindi"] = True                                  # geri alınınca zincir de çözülür
    assert Cozucu(es).coz("Uyd Aa Kisi")[0] == k("Uyd Bb Kisi")


def test_t31c_zincir_bos_ad_gercek_tarih_onay_sayilmaz():
    """M6 kararı: boş ad + gerçek tarih = onay DEĞİL (kime yazılacağı bilinmez); bekleyen, sonraki kademe süre almaz."""
    from app.services.ekip.onay_zinciri import kademe_sureleri, zinciri_coz
    cz = zinciri_coz("1 -  / 02.02.2026 10:00:00 || 2 - UYD K / 03.02.2026 10:00:00")
    a1 = cz["adimlar"][0]
    assert a1["kisi"] is None and a1["zaman"] is None and a1["onaylandi"] is False
    s = kademe_sureleri(cz["adimlar"], "2026-02-01")
    assert [(x["kademe"], x["gun"], x["neden"]) for x in s] == [(2, None, "onceki_onaysiz")]


def test_t31c_zincir_artik_metin_ve_aykiri_tarih_sure():
    from datetime import datetime
    from app.services.ekip.onay_zinciri import kademe_sureleri, zinciri_coz
    cz = zinciri_coz("1 - UYD K / 01.02.2026 10:00:00 | 2 - UYD L / 02.02.2026 10:00:00")
    assert len(cz["adimlar"]) == 1 and cz["ayristirilamadi"] == 1               # tek '|' artığı sayılır
    cz = zinciri_coz("1 - UYD K / 01.01.2099 00:00:00", simdi=datetime(2026, 10, 2))
    assert cz["adimlar"][0]["aykiri"] is True and cz["adimlar"][0]["onaylandi"] is False
    cz = zinciri_coz("1 - UYD K / 01.06.2026 00:00:00", simdi=datetime(2026, 10, 2))
    assert cz["adimlar"][0]["aykiri"] is False and cz["adimlar"][0]["onaylandi"] is True
    s = kademe_sureleri(cz["adimlar"], "2020-01-01")
    assert s[0]["gun"] is None and s[0]["neden"] == "aykiri"


def test_t31c_yavas_tutar_ayni_siparisi_bir_kez_sayar(admin_client, db_path):
    _tohum(db_path)
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, currency, exchange_rate, "
              "approval_info) VALUES (6, 'S6', 1, 1, '2026-01-01', 'TRY', 1, ?)",
              ("1 - UYD YAVAS KISI / 20.01.2026 00:00:00 || 2 - UYD YAVAS KISI / 30.01.2026 00:00:00",))
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status) "
              "VALUES (6, 1, 1, 500, 500, 'OK')")
    c.commit()
    c.close()
    k = _kisi(_ozet(admin_client, "onayci"), "yavas kisi")
    assert k["kpi"]["yavas_tutar_tl"] == 500.0 and k["hacim_tutar_tl"] == 500.0


def test_t31c_satinalmaci_eski_serbest_alandan_okunur(admin_client, db_path):
    """Eski yükleme extra.satinalmaci: buyer boşsa Ekip onu okur (kayıt değişmez); dolu buyer önceliklidir."""
    _tohum(db_path)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET extra=? WHERE id=4", (json.dumps({"satinalmaci": "Uyd Eski Alici"}),))
    c.execute("UPDATE purchase_orders SET extra=? WHERE id=1", (json.dumps({"satinalmaci": "Uyd Yok Sayilan"}),))
    c.commit()
    c.close()
    d = _ozet(admin_client, "satinalmaci")
    adlar = {k["ad"]: k for k in d["kisiler"]}
    assert adlar["Uyd Eski Alici"]["hacim_tutar_tl"] == 400.0 and "Uyd Yok Sayilan" not in adlar
    assert d["kapsam"]["eski_alandan"] == 1 and d["kapsam"]["dolu"] == 5          # 4 buyer (B dahil) + 1 eski alan
    assert _q(db_path, "SELECT buyer FROM purchase_orders WHERE id=4") == [(None,)]


def test_t31c_zenginlestirme_satinalmaci_buyer_sutununa_yazar(admin_client, db_path):
    _tohum(db_path)
    metin = "Sipariş No\tSatınalmacı\r\nS4\tUyd Yeni Alici\r\nS1\tUyd Zengin Alici\r\n"
    j = admin_client.post("/api/import/enrich/apply", json={"ilk_satir_baslik": True, "metin": metin}).json()
    alan = {d["baslik"]: d for d in j["alanlar"]}
    assert alan["Satınalmacı"]["alan"] == "buyer" and alan["Satınalmacı"]["tur"] == "standart"
    assert dict(_q(db_path, "SELECT order_no, buyer FROM purchase_orders WHERE id IN (1, 4)")) == {
        "S1": "Uyd Zengin Alici", "S4": "Uyd Yeni Alici"}
    assert all("satinalmaci" not in (e or "") for (e,) in _q(db_path, "SELECT extra FROM purchase_orders"))
    assert "Uyd Yeni Alici" in {k["ad"] for k in _ozet(admin_client, "satinalmaci")["kisiler"]}


def test_t31c_kayitli_sablon_ve_ogrenilen_baslik_satinalmaci_buyer_olur(admin_client, db_path):
    from app.services.importer import guncel_esleme
    assert guncel_esleme("orders", {"order_no": 0, "satinalmaci": 3}) == {"order_no": 0, "buyer": 3}
    assert guncel_esleme("orders_sa", {"buyer": 2, "satinalmaci": 3}) == {"buyer": 2}       # güncel kazanır
    assert guncel_esleme("requisitions", {"satinalmaci": 3}) == {"satinalmaci": 3}
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO import_templates(name, data_type, mapping) VALUES ('Uyd Eski', 'orders_sa', ?)",
              (json.dumps({"order_no": 0, "satinalmaci": 4}),))
    c.execute("INSERT INTO ogrenilen_basliklar(baslik_anahtari, baslik, alan, veri_turu, olumlu) "
              "VALUES ('uyd alici basligi', 'Uyd Alici Basligi', 'satinalmaci', 'orders', 1)")
    c.commit()
    c.close()
    t = next(x for x in admin_client.get("/api/settings/templates").json() if x["name"] == "Uyd Eski")
    assert t["mapping"] == {"order_no": 0, "buyer": 4} and t["data_type"] == "orders"
    from app.database import get_db
    from app.services.tanima import ogrenme
    conn = get_db()
    try:
        assert ogrenme.yukle(conn, "orders")["orders"]["uyd alici basligi"] == {"buyer": 1}
    finally:
        conn.close()
    assert _q(db_path, "SELECT alan FROM ogrenilen_basliklar") == [("satinalmaci",)]       # kayıt yeniden yazılmaz


def test_t31c_talepci_suzgec_uygulanmadi_bildirilir(admin_client, db_path):
    _tohum(db_path)
    d = _ozet(admin_client, "talepci")
    assert d["suzgec_uygulanmadi"] == [] and d["suzgec_notu"] is None
    d = _ozet(admin_client, "talepci", f="kategori:1")
    assert d["suzgec_uygulanmadi"] == ["f"] and "uygulanmadı" in d["suzgec_notu"]
    assert _ozet(admin_client, "satinalmaci", f="kategori:1")["suzgec_uygulanmadi"] == []


def test_siparis_tarihsiz_zincir_onay_tarihinden_baslamaz(admin_client, db_path):
    """Tam veri denetimi Ş1: sipariş tarihi yoksa dönem tarihi = ONAY tarihi (zincirin sonu); 1. kademe başlangıcı o
    olursa sahte 'negatif' süre doğar. Kural: 1. kademe yalnız sipariş tarihinden; yoksa 'siparis_tarihi_yok'."""
    _tohum(db_path)
    once = admin_client.get("/api/ekip/onay-zinciri", params={"company_id": 1}).json()
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, currency,"
              " exchange_rate, approval_info) VALUES (6, 'S6', 1, 1, NULL, '2026-03-12', 'TRY', 1,"
              " '1 - UYD ONAYCI BIR / 10.03.2026 10:00:00 || 2 - UYD ONAYCI IKI / 12.03.2026 10:00:00')")
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) VALUES (6,1,1,5,5)")
    c.commit()
    c.close()
    z = admin_client.get("/api/ekip/onay-zinciri", params={"company_id": 1}).json()
    assert z["negatif_sure"] == once["negatif_sure"]
