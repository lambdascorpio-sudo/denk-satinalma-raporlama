"""Tur 63-F (Mesaj 41) — rapordan satır çıkarma arka ucu: önce → sonra her metrik sayısal, tümü çıkarıldı → veri yok
(0 değil), yetki retleri, not gizli (S3=A), kalıcı kural (tarihçe kalır), paylaşılan / zamanlanan raporda taşınma, eski
tanım (alan yok) bozulmadan, istemci tanımındaki `haric` yok sayılır, hazır rapor kopyası, Excel. Veriler UYDURMA.

Tohum (TRY, kur 1): 9 kalem · 4 sipariş · 3.150 TL · AD 22 · RULO 5 · KG 150.
  SP-1 (K1, Anadolu Palet): E-PAL 10 AD 1000 · E-PAL 5 AD 500        → tamamı E-PAL
  SP-2 (K1, Kuzey Filtre):  Filtre 4 RULO 400 · Streç 2 AD 200 · Granül 100 KG 300 · Filtre 1 RULO 100
  SP-3 (K2, Kuzey Ambalaj): Streç 3 AD 300 · Granül 50 KG 150
  SP-4 (K1, Anadolu Palet): E-PAL 2 AD 200                            → tamamı E-PAL
Teslim: E-PAL kalemleri 'Hiç', diğerleri 'OK' → tam teslim % önce 6/9, E-PAL çıkınca 6/6."""
import io
import json
import sqlite3

import openpyxl
import pytest

from tests import test_firma_yetki_detektor as D
from tests import excel_yardim as EY
from tests.test_r3_paylasim_zamanlama import _istemci, _kullanici, _profil

URUN_TANIM = {"taban": "urun", "olculer": ["harcama", "kalem_sayisi", "siparis_sayisi", "otif"]}
# Fiyat/tasarruf ölçülü rapor — kalıcı kural YALNIZ böyle raporda uygulanır (KAPI kararı 1, Mesaj 41 BİTTİ)
FIYAT_TANIM = {"taban": "urun", "olculer": ["harcama", "kalem_sayisi", "ort_birim_fiyat"]}
EPAL, FILTRE, STREC, GRANUL = 1, 2, 3, 4
ACIKLAMA = "Yıllık anlaşmayla alınıyor, teklif toplanmıyor; fark depozitodur."


def _tohum(db):
    c = sqlite3.connect(db)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'K1', 'Firma Bir'), (2, 'K2', 'Firma Iki');
        INSERT INTO suppliers(id, name, supplier_code) VALUES (1, 'Anadolu Palet', 'T1'), (2, 'Kuzey Filtre', 'T2'),
                                                              (3, 'Kuzey Ambalaj', 'T3');
        INSERT INTO products(id, code, name, unit) VALUES (1, 'EPAL', 'E-PAL palet 1200x800', 'AD'),
            (2, 'F220', 'Filtre kagidi F-220', 'RULO'), (3, 'STR23', 'Strec film 23', 'AD'), (4, 'GRN', 'Granul', 'KG');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate,
                                    order_type) VALUES
            (1, 'SP-1', 1, 1, '2025-01-10', 'TRY', 1.0, 'PO001'), (2, 'SP-2', 1, 2, '2025-02-10', 'TRY', 1.0, 'PO001'),
            (3, 'SP-3', 2, 3, '2025-03-10', 'TRY', 1.0, 'PO001'), (4, 'SP-4', 1, 1, '2025-04-10', 'TRY', 1.0, 'PO001');
        INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, delivery_status) VALUES
            (1, 1, 1, 10, 'AD', 100, 1000, 'Hiç'), (2, 1, 1, 5, 'AD', 100, 500, 'Hiç'),
            (3, 2, 2, 4, 'RULO', 100, 400, 'OK'), (4, 2, 3, 2, 'AD', 100, 200, 'OK'),
            (5, 2, 4, 100, 'KG', 3, 300, 'OK'), (6, 2, 2, 1, 'RULO', 100, 100, 'OK'),
            (7, 3, 3, 3, 'AD', 100, 300, 'OK'), (8, 3, 4, 50, 'KG', 3, 150, 'OK'),
            (9, 4, 1, 2, 'AD', 100, 200, 'Hiç');
    """)
    c.commit()
    c.close()


@pytest.fixture
def kur(admin_client, db_path):
    _tohum(db_path)
    a = admin_client
    from app import yetki_profili as YP
    tam = sorted(YP.IZLEYICI_EKRANLARI)
    p_sat = _profil(a, "Satinalma 63f", None, tam)                                       # rapor.kur açık
    p_izl = _profil(a, "Izleyici 63f", None, sorted(set(tam) - {"rapor.kur"}))        # rapor.kur kapalı
    out = {"admin": a, "db": db_path, "ids": {}}
    for ad, pid in (("murat", p_sat), ("can", p_izl)):
        out["ids"][ad] = _kullanici(a, ad, pid)
        out[ad] = _istemci(ad, "Yeni-Sifre-2026")
    return out


def _rapor(c, tanim=URUN_TANIM, ad="Urun bazinda fiyat", shared=False):
    r = c.post("/api/raporlar", json={"name": ad, "tanim": tanim, "shared": shared})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _calis(c, rid, **kw):
    r = c.get("/api/raporlar/calistir", params={"rapor_id": rid, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def _govde(duzey, hedefler, kapsam="rapor", neden="yillik_anlasma", aciklama=ACIKLAMA, **ek):
    return {"duzey": duzey, "hedefler": hedefler, "neden": neden, "aciklama": aciklama, "kapsam": kapsam, **ek}


def _miktar(oz, birim):
    return next((m["deger"] for m in oz["miktar"] if m["birim"] == birim), None)


# ── 1. Önce → sonra: her metrik sayısal ─────────────────────────────────────────────────────────────────────────────

def test_onizleme_once_sonra_her_metrik_ve_kaydetmez(kur):
    a = kur["admin"]
    rid = _rapor(a)
    r = a.post(f"/api/raporlar/{rid}/haric/onizleme", json=_govde("urun", [EPAL]))
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["kaydedilmedi"] is True
    h = b["haric"]
    o, s = h["once"], h["sonra"]
    assert (o["kalem"], s["kalem"]) == (9, 6)
    assert (o["siparis"], s["siparis"]) == (4, 2)                     # SP-1 ve SP-4 tamamen E-PAL → düşer
    assert (o["tutar"], s["tutar"]) == (pytest.approx(3150), pytest.approx(1450))
    assert (_miktar(o, "AD"), _miktar(s, "AD")) == (22, 5)
    assert (_miktar(o, "RULO"), _miktar(s, "RULO")) == (5, 5)
    assert (o["agirlik_kg"], s["agirlik_kg"]) == (150, 150)           # E-PAL KG değil: ağırlık değişmez
    assert o["olculer"]["otif"] == pytest.approx(100 * 6 / 9, rel=1e-3)   # oran yeniden hesaplanır
    assert s["olculer"]["otif"] == pytest.approx(100.0)
    assert (o["olculer"]["harcama"], s["olculer"]["harcama"]) == (pytest.approx(3150), pytest.approx(1450))
    assert (o["olculer"]["siparis_sayisi"], s["olculer"]["siparis_sayisi"]) == (4, 2)
    assert b["gidenler"][0]["ne_gider"].endswith("bu rapordaki 3 kalemi")
    yeni = next(x for x in h["satirlar"] if x["yeni"])
    assert yeni["etki"]["kalem"] == 3 and yeni["etki"]["siparis"] == 2 and yeni["etki"]["tutar"] == pytest.approx(1700)
    # kaydedilmedi: rapor temiz
    assert "haric" not in _calis(a, rid)


def test_cikar_toplamlar_dayanak_ve_kalem_duzeyi_siparis_dusmez(kur):
    a = kur["admin"]
    rid = _rapor(a)
    r = a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [EPAL]))
    assert r.status_code == 200, r.text
    b = _calis(a, rid)
    t = b["toplam"]["degerler"]
    assert t["harcama"] == pytest.approx(1450) and t["kalem_sayisi"] == 6 and t["siparis_sayisi"] == 2
    assert t["otif"] == pytest.approx(100.0)
    assert b["dayanak"]["kalem"] == 6 and b["dayanak"]["siparis"] == 2      # Dayanak = çıkarma SONRASI
    assert EPAL not in [s["anahtar"] for s in b["satirlar"]]
    h = b["haric"]
    assert h["adet"] == 1 and h["rozet"] == "1 satır çıkarıldı" and h["kayit"] == {"kalem": 6, "siparis": 2}
    assert h["satirlar"][0]["kapsam"] == "Yalnız bu rapor" and h["satirlar"][0]["kim"]
    # Filtre kağıdının TEK kalemi (SP-2 / satır 1): sipariş sayısı düşmez — neden söylenir
    r = a.post(f"/api/raporlar/{rid}/haric", json=_govde("kalem", [3], neden="ek_maliyet",
                                                          aciklama="Karşı teklif yurtdışı; nakliye gümrük yok."))
    assert r.status_code == 200, r.text
    b = _calis(a, rid)
    assert b["toplam"]["degerler"]["harcama"] == pytest.approx(1050)
    assert b["toplam"]["degerler"]["siparis_sayisi"] == 2 and b["toplam"]["degerler"]["kalem_sayisi"] == 5
    k = next(s for s in b["haric"]["satirlar"] if s["duzey"] == "kalem")
    assert k["etki"]["kalem"] == 1 and k["etki"]["siparis"] == 0 and "sipariş sayısı düşmez" in k["etki"]["siparis_notu"]
    assert k["etki"]["siparis_kismi"] == 1                                  # kısmi: ayırt eden alan (KAPI 3)
    e = next(s for s in b["haric"]["satirlar"] if s["duzey"] == "urun")["etki"]
    assert e["siparis"] == 2 and e["siparis_kismi"] == 0
    assert b["haric"]["dayanak"]["metin"] == "5 / 9 kalem · 2 / 4 sipariş"   # önce ve sonra ikisi birden (KAPI 6)
    assert b["haric"]["dayanak"]["kalem"] == {"once": 9, "sonra": 5}
    assert "SP-2 / satır 1" in k["ne"]
    assert _miktar(b["haric"]["sonra"], "RULO") == 1
    assert b["haric"]["adet"] == 2
    # aynı satır iki kez çıkarılmaz
    assert a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [EPAL])).status_code == 409


def test_tumu_cikarildi_veri_yok_sifir_degil_ve_geri_al(kur):
    a = kur["admin"]
    rid = _rapor(a, {"taban": "tedarikci", "olculer": ["harcama", "kalem_sayisi"]}, ad="Ted")
    assert a.post(f"/api/raporlar/{rid}/haric", json=_govde("tedarikci", [1, 2, 3])).status_code == 200
    b = _calis(a, rid)
    assert b["veri_yok"] and b["haric"]["tumu_cikarildi"] is True
    assert b["toplam"]["degerler"] == {"harcama": None, "kalem_sayisi": None}      # 0 DEĞİL
    assert b["haric"]["sonra"]["olculer"] == {"harcama": None, "kalem_sayisi": None}
    assert b["haric"]["sonra"]["tutar"] is None and b["haric"]["sonra"]["agirlik_kg"] is None
    assert b["satirlar"] == []
    hid = b["haric"]["satirlar"][0]["id"]
    r = a.post(f"/api/raporlar/{rid}/haric/{hid}/geri-al")
    assert r.status_code == 200 and r.json()["adet"] == 2
    b = _calis(a, rid)
    assert not b.get("veri_yok") and b["toplam"]["degerler"]["harcama"] == pytest.approx(1700)   # Anadolu Palet geri
    assert a.post(f"/api/raporlar/{rid}/haric/yok/geri-al").status_code == 404


# ── 2. Yetki ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_yetki_izleyici_satinalmaci_yonetici(kur):
    a, murat, can = kur["admin"], kur["murat"], kur["can"]
    rid = _rapor(a, shared=True)                         # yöneticinin herkese açık raporu
    g = _govde("urun", [EPAL])
    r = can.post(f"/api/raporlar/{rid}/haric", json=g)
    assert r.status_code == 403 and "rapor kurmaya izin vermiyor" in r.json()["detail"]       # izleyici
    r = murat.post(f"/api/raporlar/{rid}/haric", json=g)
    assert r.status_code == 403 and "rapor sahibi ya da yönetici" in r.json()["detail"]        # başkasının raporu
    assert murat.post(f"/api/raporlar/{rid}/haric/onizleme", json=g).status_code == 403
    y = _calis(can, rid)["haric_yetki"]
    assert y["cikarabilir"] is False and "rapor kurmaya" in y["neden"]
    kendi = _rapor(murat, ad="Murat raporu")
    assert murat.post(f"/api/raporlar/{kendi}/haric", json=g).status_code == 200                # kendi raporu
    r = murat.post(f"/api/raporlar/{kendi}/haric", json=_govde("urun", [FILTRE], kapsam="kural"))
    assert r.status_code == 403 and "yalnız yönetici" in r.json()["detail"]                     # kalıcı kural
    assert murat.get("/api/ayarlar/haric-tutma").status_code == 403
    assert murat.post("/api/ayarlar/haric-tutma", json={"duzey": "urun", "hedefler": [FILTRE], "neden": "diger",
                                                        "aciklama": ACIKLAMA}).status_code == 403
    y = _calis(murat, kendi)["haric_yetki"]
    assert y["cikarabilir"] is True and y["kural_kurabilir"] is False and y["not_degistirebilir"] is True
    # yönetici başkasının (kendisine paylaşılmış) raporunda çıkarır ve notu gizler
    admin_id = next(u["id"] for u in a.get("/api/auth/users").json() if u["username"] == "admin")
    r = murat.put(f"/api/raporlar/{kendi}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": admin_id}]})
    assert r.status_code == 200, r.text
    assert a.post(f"/api/raporlar/{kendi}/haric", json=_govde("urun", [STREC])).status_code == 200
    assert a.put(f"/api/raporlar/{kendi}/haric/not", json={"gizli": True}).status_code == 200
    # paylaşılmamış raporu başkası görmez → 404 (varlığı sızmaz)
    assert can.post(f"/api/raporlar/{kendi}/haric", json=g).status_code == 404
    # firma/teklif tabanı ve düzey satırı izler
    fid = _rapor(a, {"taban": "firma", "olculer": ["harcama"]}, ad="Firma")
    assert a.post(f"/api/raporlar/{fid}/haric", json=_govde("urun", [EPAL])).status_code == 400
    assert a.post(f"/api/raporlar/{rid}/haric", json=_govde("tedarikci", [1])).status_code == 400
    assert a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [999])).status_code == 404


def test_aciklama_ve_neden_sunucuda_dogrulanir(kur):
    a = kur["admin"]
    rid = _rapor(a)
    for g in (_govde("urun", [EPAL], aciklama="kisa 9 ch"), _govde("urun", [EPAL], aciklama="x" * 161),
              _govde("urun", [EPAL], neden="kara_liste"), _govde("urun", []), _govde("urun", [EPAL], kapsam="global")):
        assert a.post(f"/api/raporlar/{rid}/haric", json=g).status_code == 400, g
    assert a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [EPAL], aciklama="y" * 160)).status_code == 200


# ── 3. Not gizli (S3=A) ─────────────────────────────────────────────────────────────────────────────────────────────

def test_not_gizli_rapor_cikarilmis_kalir_rozet_herkese(kur):
    a, can, murat = kur["admin"], kur["can"], kur["murat"]
    rid = _rapor(a, shared=True)
    a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [EPAL]))
    assert murat.put(f"/api/raporlar/{rid}/haric/not", json={"gizli": True}).status_code == 403   # sahip değil
    assert a.put(f"/api/raporlar/{rid}/haric/not", json={"gizli": True}).status_code == 200
    v = _calis(can, rid)
    assert v["toplam"]["degerler"]["harcama"] == pytest.approx(1450)          # çıkarılmış KALIR
    h = v["haric"]
    assert h["not_gizli"] is True and h["rozet"] == "1 satır çıkarıldı" and h["kayit"]["kalem"] == 6
    assert "satirlar" not in h and "once" not in h and "sonra" not in h
    assert "6 kalemden" in h["ipucu"]
    assert "cikarilanlar" not in _calis(can, rid, cikarilanlar="true")
    o = _calis(a, rid, cikarilanlar="true")
    assert o["haric"]["satirlar"] and o["haric"]["not_gizli"] is True     # sahip/yönetici tam görür
    assert o["cikarilanlar"]["satirlar"][0]["anahtar"] == EPAL and o["cikarilanlar"]["toplama_girmez"] is True
    # Excel: gizli → yalnız rozet + kayıt sayısı, Çıkarılanlar sayfası YOK
    wb = openpyxl.load_workbook(io.BytesIO(a.get("/api/raporlar/excel", params={"rapor_id": rid}).content))
    metin = " ".join(str(c.value) for row in wb["Dayanak"].iter_rows() for c in row if c.value is not None)
    assert "1 satır çıkarıldı" in metin and "6 kalem, 2 siparişten" in metin and "gizledi" in metin
    assert "Çıkarılanlar" not in wb.sheetnames and "Yıllık anlaşmayla" not in metin
    # not açık → Çıkarılanlar sayfası + önce → sonra
    assert a.put(f"/api/raporlar/{rid}/haric/not", json={"gizli": False}).status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(a.get("/api/raporlar/excel", params={"rapor_id": rid}).content))
    assert "Çıkarılanlar" in wb.sheetnames
    satir = [c.value for c in list(wb["Çıkarılanlar"].iter_rows())[1]]
    assert satir[0].startswith("E-PAL") and satir[2] == "Yıllık anlaşma" and satir[8] == 3
    metin = " ".join(str(c.value) for row in wb["Dayanak"].iter_rows() for c in row if c.value is not None)
    assert "Önce → sonra" in metin
    assert "satirlar" in _calis(can, rid)["haric"]


# ── 4. Kalıcı kural ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_kalici_kural_her_yerde_ve_geri_alinan_tarihcede_kalir(kur):
    a = kur["admin"]
    rid = _rapor(a, FIYAT_TANIM)
    harcama_rid = _rapor(a, ad="Harcama raporu")                         # fiyat/tasarruf ölçüsü yok
    once_fiyat = a.get("/api/analiz/fiyat").json()["basis"]
    assert "kalici_kural" not in once_fiyat and once_fiyat["kalem"] == 9
    r = a.post("/api/ayarlar/haric-tutma", json={"duzey": "urun", "hedefler": [EPAL], "neden": "yillik_anlasma",
                                                 "aciklama": ACIKLAMA})
    assert r.status_code == 200, r.text
    kid = r.json()["kural_id"][0]
    lst = a.get("/api/ayarlar/haric-tutma").json()
    assert lst["etkin"] == 1 and lst["kurallar"][0]["etki"]["kalem"] == 3
    assert lst["kurallar"][0]["etki"]["tutar"] == pytest.approx(1700)
    # rapor: kural satırı (Kalıcı kural, geri al Ayarlar'da) + toplamlar
    b = _calis(a, rid)
    assert b["toplam"]["degerler"]["harcama"] == pytest.approx(1450)
    ks = b["haric"]["satirlar"][0]
    assert ks["kapsam"] == "Kalıcı kural" and ks["geri_alinabilir"] is False and ks["kaynak"] == "kural"
    assert a.post(f"/api/raporlar/{rid}/haric/kural-{kid}/geri-al").status_code == 400
    assert b["haric"]["kural_etki_alani"].startswith("Fiyat ve tasarruf hesapları")
    # KAPI 1: harcama raporu (Özet ile aynı harcama) kuraldan ETKİLENMEZ
    h = _calis(a, harcama_rid)
    assert "haric" not in h and h["toplam"]["degerler"]["harcama"] == pytest.approx(3150)
    assert lst["kurallar"][0]["etki_alani"] == "fiyat_tasarruf"
    # Fiyat analizi: kapsam satırı + KPI kaynağı
    f = a.get("/api/analiz/fiyat").json()["basis"]
    assert f["kalem"] == 6 and f["kalici_kural"]["metin"] == "1 ürün kural gereği hariç"
    assert f["kalici_kural"]["kaynak_metni"] == "6 kalemden" and f["kalici_kural"]["kurallar"][0]["cikarilan_kalem"] == 3
    # Tasarruf: kural kapsamı
    from app.database import get_db
    from app.services.analytics.tasarruf import _tasarruf_hesapla
    conn = get_db()
    try:
        t = _tasarruf_hesapla(conn, None, None, None, None)
    finally:
        conn.close()
    assert t["basis"]["kalici_kural"]["cikarilan_kalem"] == 3
    assert all(x["product_id"] != EPAL for x in t["items"])
    # Ürün çekmecesi
    g = a.get(f"/api/products/{EPAL}/fiyat-gecmisi").json()
    assert g["kalici_kural"]["metin"].startswith("Fiyat ve tasarruf hesaplarından kural gereği hariç")
    assert g["kalici_kural"]["urun"][0]["aciklama"] == ACIKLAMA
    assert a.get(f"/api/products/{FILTRE}/fiyat-gecmisi").json()["kalici_kural"] is None
    # aynı hedefe ikinci etkin kural 409
    assert a.post("/api/ayarlar/haric-tutma", json={"duzey": "urun", "hedefler": [EPAL], "neden": "diger",
                                                    "aciklama": ACIKLAMA}).status_code == 409
    # geri al: erişim + tarihçe
    e = a.get(f"/api/ayarlar/haric-tutma/{kid}/etki").json()
    assert e["rapor"] == 1 and e["analiz"] == 2 and e["metin"] == "1 rapor ve 2 analiz yeniden hesaplanır"
    r = a.post(f"/api/ayarlar/haric-tutma/{kid}/geri-al")
    assert r.status_code == 200 and r.json()["rapor"] == 1 and r.json()["durum"] == "geri_alindi"
    lst = a.get("/api/ayarlar/haric-tutma").json()
    assert lst["etkin"] == 0 and lst["geri_alinan"] == 1                 # SİLİNMEDİ
    k = lst["kurallar"][0]
    assert k["durum"] == "geri_alindi" and k["geri_alan"] and k["geri_alma"]
    assert a.post(f"/api/ayarlar/haric-tutma/{kid}/geri-al").status_code == 409
    assert "haric" not in _calis(a, rid) and _calis(a, rid)["toplam"]["degerler"]["harcama"] == pytest.approx(3150)
    assert "kalici_kural" not in a.get("/api/analiz/fiyat").json()["basis"]
    # veri silinmedi / düzenlenmedi
    c = sqlite3.connect(kur["db"])
    assert c.execute("SELECT COUNT(*), SUM(amount_excl_tax) FROM order_items").fetchone() == (9, 3150)
    c.close()


def test_rapordan_kalici_kural_ve_firma_kapsami(kur):
    a = kur["admin"]
    rid = _rapor(a, FIYAT_TANIM)
    r = a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [GRANUL], kapsam="kural", firma_id=2))
    assert r.status_code == 200 and r.json()["kapsam"] == "Kalıcı kural"
    b = _calis(a, rid)
    # yalnız Firma Iki'nin granülü (SP-3, 50 KG, 150 TL) çıkar; Firma Bir'inki kalır
    assert b["toplam"]["degerler"]["harcama"] == pytest.approx(3000)
    assert (b["haric"]["once"]["agirlik_kg"], b["haric"]["sonra"]["agirlik_kg"]) == (150, 100)
    assert b["haric"]["satirlar"][0]["etki"]["siparis"] == 0
    # kural raporun tanımına YAZILMAZ (Ayarlar'da yaşar)
    d = json.loads(sqlite3.connect(kur["db"]).execute("SELECT definition FROM saved_reports WHERE id=?",
                                                      (rid,)).fetchone()[0])
    assert "haric" not in d


# ── 5. Paylaşım / zamanlama / gelen kutusu ve eski tanım ────────────────────────────────────────────────────────────

def test_paylasilan_ve_zamanlanan_raporda_haric_tasinir(kur):
    a, can = kur["admin"], kur["can"]
    rid = _rapor(a, shared=True)
    a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [EPAL]))
    v = _calis(can, rid)                                   # alıcı kendi yetkisiyle — çıkarma tanımla gelir
    assert v["toplam"]["degerler"]["harcama"] == pytest.approx(1450) and v["haric"]["adet"] == 1
    r = a.post("/api/raporlar/zamanlamalar", json={
        "rapor_id": rid, "siklik": "gunluk", "saat": "08:00", "kayan_donem": "tum", "bicim": "xlsx",
        "alicilar": [{"tur": "kullanici", "id": kur["ids"]["can"]}], "simdi_gonder": True})
    assert r.status_code == 200, r.text
    gelen = can.get("/api/raporlar/gelen").json()
    kayit = gelen["kayitlar"][0] if isinstance(gelen, dict) else gelen[0]
    g = can.get(f"/api/raporlar/gelen/{kayit['id']}").json()
    icerik = g["ozet"]
    assert icerik["haric"]["rozet"] == "1 satır çıkarıldı"
    assert any("1 satır çıkarıldı" in n for n in icerik["dayanak"]["notlar"])
    assert icerik["sayilar"][0]["deger"] == pytest.approx(1450)


def test_eski_tanim_alan_yok_bozulmadan_ve_istemci_haric_yok_sayilir(kur):
    a = kur["admin"]
    c = sqlite3.connect(kur["db"])
    uid = c.execute("SELECT id FROM users WHERE username='admin'").fetchone()[0]
    rid = c.execute("INSERT INTO saved_reports(user_id, name, base, definition, shared) VALUES (?,?,?,?,0)",
                    (uid, "Eski", "urun", json.dumps({**URUN_TANIM, "suzgec": {}}))).lastrowid
    c.commit()
    c.close()
    b = _calis(a, rid)
    assert "haric" not in b and "haric" not in b["tanim"] and b["toplam"]["degerler"]["harcama"] == pytest.approx(3150)
    # istemcinin gönderdiği haric YOK SAYILIR (serbest çalıştırma ve kayıt)
    sahte = {**URUN_TANIM, "haric": {"satirlar": [{"id": "x", "duzey": "urun", "hedef": EPAL, "neden": "diger",
                                                   "aciklama": ACIKLAMA}]}}
    r = a.get("/api/raporlar/calistir", params={"tanim": json.dumps(sahte)})
    assert r.status_code == 200 and r.json()["toplam"]["degerler"]["harcama"] == pytest.approx(3150)
    yeni = a.post("/api/raporlar", json={"name": "Sahte", "tanim": sahte}).json()
    assert "haric" not in (yeni["tanim"] or {})
    # üzerine kaydet çıkarmaları KORUR; düzenlenen tanımla çalıştırmada saklı çıkarma uygulanır
    a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [EPAL]))
    assert a.put(f"/api/raporlar/{rid}", json={"tanim": {**URUN_TANIM, "olculer": ["harcama"]}}).status_code == 200
    b = _calis(a, rid)
    assert b["haric"]["adet"] == 1 and b["toplam"]["degerler"]["harcama"] == pytest.approx(1450)
    r = a.get("/api/raporlar/calistir", params={"rapor_id": rid, "tanim": json.dumps(URUN_TANIM)})
    assert r.json()["toplam"]["degerler"]["harcama"] == pytest.approx(1450)
    assert a.put(f"/api/raporlar/{rid}", json={"tanim": {"taban": "firma"}}).status_code == 400   # çıkarmalı tabana geçiş


def test_hazir_rapora_ilk_cikarma_kopya_kaydeder(kur):
    a = kur["admin"]
    hazir = "tedarikci-harcama"
    from app.services import hazir_raporlar as H
    assert H.RAPOR[hazir].motor and H.RAPOR[hazir].motor["taban"] == "tedarikci"
    g = _govde("tedarikci", [1])
    assert a.post(f"/api/raporlar/hazir/{hazir}/haric", json=g).status_code == 400          # ad zorunlu
    p = a.post(f"/api/raporlar/hazir/{hazir}/haric/onizleme", json=g)
    assert p.status_code == 200 and p.json()["kopya_gerekir"] is True
    assert p.json()["haric"]["sonra"]["tutar"] == pytest.approx(1450)
    r = a.post(f"/api/raporlar/hazir/{hazir}/haric", json={**g, "rapor_adi": "Tedarikci harcama (paletsiz)"})
    assert r.status_code == 200 and r.json()["kopya"] is True and r.json()["rapor_adi"] == "Tedarikci harcama (paletsiz)"
    b = _calis(a, r.json()["rapor_id"])
    assert b["toplam"]["degerler"]["harcama"] == pytest.approx(1450) and b["haric"]["adet"] == 1
    assert a.get(f"/api/raporlar/hazir/{hazir}").status_code == 200                 # hazır rapor değişmedi
    motorsuz = next(k for k, v in H.RAPOR.items() if not v.motor)
    r = a.post(f"/api/raporlar/hazir/{motorsuz}/haric/onizleme", json=g)
    assert r.status_code == 400 and "kendin-kur tanımı yok" in r.json()["detail"]


def test_denetim_kaydi_her_eylem(kur):
    a = kur["admin"]
    rid = _rapor(a)
    a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [EPAL]))
    hid = _calis(a, rid)["haric"]["satirlar"][0]["id"]
    a.put(f"/api/raporlar/{rid}/haric/not", json={"gizli": True})
    a.post(f"/api/raporlar/{rid}/haric/{hid}/geri-al")
    kid = a.post("/api/ayarlar/haric-tutma", json={"duzey": "kalem", "hedefler": [3], "neden": "ek_maliyet",
                                                   "aciklama": ACIKLAMA}).json()["kural_id"][0]
    a.post(f"/api/ayarlar/haric-tutma/{kid}/geri-al")
    c = sqlite3.connect(kur["db"])
    eylemler = [r[0] for r in c.execute("SELECT action FROM audit_log WHERE ok = 1 AND action LIKE '%haric%' ORDER BY id")]
    c.close()
    assert eylemler == ["rapor_haric_ekle", "rapor_haric_not", "rapor_haric_geri_al", "haric_kural_ekle",
                        "haric_kural_geri_al"]


# ── 6. KAPI ek kararları (Mesaj 41 BİTTİ) ───────────────────────────────────────────────────────────────────────────

def test_tedarikci_kalici_kural_reddedilir_ve_kural_yazimi_atomik(kur):
    a = kur["admin"]
    tid = _rapor(a, {"taban": "tedarikci", "olculer": ["harcama", "ort_birim_fiyat"]}, ad="Ted fiyat")
    r = a.post(f"/api/raporlar/{tid}/haric", json=_govde("tedarikci", [1], kapsam="kural"))
    assert r.status_code == 400 and "Tedarikçi ve sipariş satırına kalıcı kural kurulmaz" in r.json()["detail"]
    # atomik: iki hedeften biri zaten kurallıysa HİÇBİRİ yazılmaz (yarım uygulanmaz)
    assert a.post("/api/ayarlar/haric-tutma", json={"duzey": "urun", "hedefler": [FILTRE], "neden": "diger",
                                                    "aciklama": ACIKLAMA}).status_code == 200
    r = a.post("/api/ayarlar/haric-tutma", json={"duzey": "urun", "hedefler": [EPAL, FILTRE], "neden": "diger",
                                                 "aciklama": ACIKLAMA})
    assert r.status_code == 409
    c = sqlite3.connect(kur["db"])
    assert c.execute("SELECT hedef_id FROM hesap_haric_kurallari").fetchall() == [(FILTRE,)]
    c.close()


def test_zamanlanmis_gonderim_son_gonderimden_beri_kural_sayisi(kur):
    from app.database import get_db
    from app.services import haric_tutma as HT
    a, uid = kur["admin"], kur["ids"]["can"]

    def ozet():
        conn = get_db()
        try:
            return HT.yeni_kural_ozeti(conn, uid, 7)
        finally:
            conn.close()

    assert ozet()["ilk_gonderim"] is True and ozet()["eklenen"] is None      # ilk gönderimde sayı yok
    c = sqlite3.connect(kur["db"])
    c.execute("PRAGMA foreign_keys = OFF")
    c.execute("INSERT INTO gelen_raporlar(kullanici_id, zamanlama_id, olusma, baslik, ozet_json) "
              "VALUES (?, 7, '2000-01-01 08:00:00', 'x', '{}')", (uid,))
    c.commit()
    c.close()
    assert ozet()["eklenen"] == 0 and ozet()["metin"] is None
    a.post("/api/ayarlar/haric-tutma", json={"duzey": "urun", "hedefler": [EPAL], "neden": "yillik_anlasma",
                                             "aciklama": ACIKLAMA})
    y = ozet()
    assert y["ilk_gonderim"] is False and y["eklenen"] == 1 and y["metin"] == "Son gönderimden beri 1 kural eklendi"


def test_veri_yonetimi_ve_birlestirme_kurali_tanir(kur):
    """Kural tablosu sıfırlamada gider (kimliğe bağlı) ve firma birleştirme aracı firma_id'yi taşır (yabancı anahtar)."""
    from app.services import birlestir as B
    from app.services import veri_yonetimi as vy
    c = sqlite3.connect(kur["db"])
    try:
        assert vy.Sema(c).sinifi("hesap_haric_kurallari") == "sifirlamada_gider"
        assert any(r["tablo"] == "hesap_haric_kurallari" and r["sutun"] == "firma_id"
                   for r in B.referans_tara(c)["companies"])
    finally:
        c.close()


# ── 7. EK-F2 (KAPI kararları: izleyici, yedek, birleştirme, kayıtsız uyarı, kopya, Excel üstü) ─────────────────────

def test_hazir_rapor_yaniti_satir_hedefi_ve_yetki_tasir(kur):
    """EK-H2: hazır rapor sayfası satırdan çıkarır — yanıt `haric_yetki` + satır başına `haric_hedef` (motor tanımlı,
    satır düzeyli tabanda); motorsuz / firma tabanlı raporda alan YOK (eylem gösterilmez)."""
    from app.services import hazir_raporlar as H
    a = kur["admin"]
    r = a.get("/api/raporlar/hazir/tedarikci-harcama", params={"limit": 50})
    assert r.status_code == 200, r.text
    b = r.json()
    y = b["haric_yetki"]
    assert y["cikarabilir"] is True and y["duzey"] == "tedarikci" and y["kural_kurabilir"] is False
    satirlar = b["tablo"]["satirlar"]
    assert satirlar and {s["haric_hedef"] for s in satirlar} == {1, 2, 3}
    assert all(s["haric_hedef"] == s["kayit"]["id"] for s in satirlar)
    # izleyici (rapor.kur kapalı): alan gelir ama kapalı + nedenli (kapalı eylem gizlenmez)
    yi = kur["can"].get("/api/raporlar/hazir/tedarikci-harcama").json()["haric_yetki"]
    assert yi["cikarabilir"] is False and yi["neden"]
    # EK-H3: motorsuz raporda satır varlıksa alan gelir (kilitli, yalnız kural) — burada varlıksız satırlı motorsuz rapor
    # Tur 65-B: varlıksız (toplu) satırlı rapor da alanı alır — sessiz eksik yok: kilitli + neden, hedef yok
    motorsuz = next(k for k, v in H.RAPOR.items() if not v.motor and v.tablo and v.satir_acilmaz)
    firma = next(k for k, v in H.RAPOR.items() if v.motor and v.motor["taban"] == "firma")
    for hid in (motorsuz, firma):
        x = a.get(f"/api/raporlar/hazir/{hid}")
        if x.status_code != 200 or not (x.json().get("tablo") or {}).get("satirlar"):
            continue
        y = x.json()["haric_yetki"]
        assert y["toplu"] is True and y["cikarabilir"] is False and y["duzey"] is None and y["neden"]
        assert all(s["haric_hedef"] is None for s in x.json()["tablo"]["satirlar"])


def test_yerlesik_izleyici_rapor_kur_acik_olsa_da_cikaramaz(kur):
    a = kur["admin"]
    c = sqlite3.connect(kur["db"])
    izl = c.execute("SELECT id FROM access_profiles WHERE builtin='izleyici'").fetchone()[0]
    c.close()
    _kullanici(a, "ilker", izl)
    i = _istemci("ilker", "Yeni-Sifre-2026")
    rid = _rapor(i, ad="Izleyici raporu")                                # rapor.kur açık: kendi raporunu kurar
    for m, yol in (("POST", f"/api/raporlar/{rid}/haric"), ("POST", f"/api/raporlar/{rid}/haric/onizleme"),
                   ("PUT", f"/api/raporlar/{rid}/haric/not"), ("POST", f"/api/raporlar/{rid}/haric/x/geri-al"),
                   ("POST", "/api/raporlar/hazir/x/haric")):
        r = i.request(m, yol, json={})                                    # gövde doğrulamasından ÖNCE 403
        assert r.status_code == 403 and "İzleyici rapordan satır çıkaramaz" in r.json()["detail"], (yol, r.text)
    assert i.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [EPAL])).status_code == 403
    y = _calis(i, rid)["haric_yetki"]
    assert y["cikarabilir"] is False and y["not_degistirebilir"] is False and y["kural_kurabilir"] is False
    # satınalmacı (rapor.kur açık, yerleşik olmayan profil) kendi raporunda çıkarmaya DEVAM eder
    m = _rapor(kur["murat"], ad="Murat raporu")
    assert kur["murat"].post(f"/api/raporlar/{m}/haric", json=_govde("urun", [EPAL])).status_code == 200


def test_geri_donuste_kurallar_urunlerle_birlikte_yedekten_gelir(kur):
    a = kur["admin"]
    kural = {"duzey": "urun", "neden": "diger", "aciklama": ACIKLAMA}
    assert a.post("/api/ayarlar/haric-tutma", json={**kural, "hedefler": [EPAL]}).status_code == 200
    r = a.post("/api/settings/backups")
    assert r.status_code == 200, r.text
    ad = r.json()["name"] if "name" in r.json() else r.json()["backup"]["name"]
    assert a.post("/api/ayarlar/haric-tutma", json={**kural, "hedefler": [FILTRE]}).status_code == 200
    r = a.post(f"/api/settings/backups/{ad}/restore")
    assert r.status_code == 200, r.text
    c = sqlite3.connect(kur["db"])
    assert c.execute("SELECT hedef_id, durum FROM hesap_haric_kurallari").fetchall() == [(EPAL, "etkin")]
    c.close()


def test_urun_birlestirmede_kural_kalana_tasinir_ve_geri_alinir(kur):
    from app.services import veri_duzeltme as V
    a = kur["admin"]
    c = sqlite3.connect(kur["db"])
    c.execute("INSERT INTO products(id, code, name, unit) VALUES (9, NULL, 'E-PAL palet eski yazim', 'AD')")
    c.commit()
    c.close()
    kural = {"duzey": "urun", "neden": "diger", "aciklama": ACIKLAMA}
    assert a.post("/api/ayarlar/haric-tutma", json={**kural, "hedefler": [9]}).status_code == 200
    s = V.birlestir_uygula("urun", EPAL, [9], "admin")
    c = sqlite3.connect(kur["db"])
    assert c.execute("SELECT hedef_id, hedef_kod, durum FROM hesap_haric_kurallari").fetchall() == [(EPAL, "EPAL", "etkin")]
    c.close()
    lst = a.get("/api/ayarlar/haric-tutma").json()["kurallar"]
    assert lst[0]["hedef_durumu"] == "eslesiyor" and lst[0]["etki"]["kalem"] == 3
    V.geri_al("admin", kayit_id=s["degisiklik_id"])
    c = sqlite3.connect(kur["db"])
    assert c.execute("SELECT hedef_id FROM hesap_haric_kurallari").fetchall() == [(9,)]
    c.close()


def test_hedefi_bulunamayan_kural_sessiz_kalmaz(kur):
    a = kur["admin"]
    rid = _rapor(a, FIYAT_TANIM)
    assert a.post("/api/ayarlar/haric-tutma", json={"duzey": "urun", "hedefler": [GRANUL], "neden": "diger",
                                                    "aciklama": ACIKLAMA}).status_code == 200
    c = sqlite3.connect(kur["db"])
    c.execute("PRAGMA foreign_keys = OFF")
    c.execute("UPDATE hesap_haric_kurallari SET hedef_id = 777")             # kimlik kaydı: hedef artık yok
    c.commit()
    c.close()
    b = _calis(a, rid)
    assert "haric" not in b and b["kural_uyari"]["metin"] == "1 kural kaydı bulunamadı"
    assert b["kural_uyari"]["kurallar"][0]["hedef_durumu"] == "kayit_yok"
    assert "kural_uyari" not in _calis(a, _rapor(a, ad="Harcama"))       # kural uygulanmayan raporda uyarı yok
    assert a.get("/api/analiz/fiyat").json()["basis"]["kalici_kural"]["uyari"]["metin"] == "1 kural kaydı bulunamadı"


def test_kopyasini_kaydet_cikarmalari_sunucudan_tasir(kur):
    a = kur["admin"]
    rid = _rapor(a)
    assert a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [EPAL])).status_code == 200
    sahte = {"satirlar": [{"id": "x", "duzey": "urun", "hedef": FILTRE}]}
    r = a.post("/api/raporlar", json={"name": "Kopya", "tanim": {**URUN_TANIM, "haric": sahte}, "kaynak_id": rid})
    assert r.status_code == 200, r.text
    h = _calis(a, r.json()["id"])["haric"]
    assert [s["hedef"] for s in h["satirlar"]] == [EPAL]                   # kaynaktan; istemcinin haric'i YOK
    r = a.post("/api/raporlar", json={"name": "Kopya 2", "tanim": URUN_TANIM})
    assert "haric" not in _calis(a, r.json()["id"])                        # kaynak verilmezse eski davranış
    assert a.post("/api/raporlar", json={"name": "K3", "tanim": URUN_TANIM, "kaynak_id": 9999}).status_code == 404


def test_excel_isaret_ve_dayanak_tablonun_hemen_ustunde(kur):
    a = kur["admin"]
    rid = _rapor(a)
    assert a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [EPAL])).status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(a.get("/api/raporlar/excel", params={"rapor_id": rid}).content))
    ilk = [r[0].value for r in list(wb["Rapor"].iter_rows())[:3]]
    assert ilk[0].startswith("1 satır çıkarıldı") and "6 / 9 kalem" in ilk[0]
    assert "Önce → sonra" in ilk[0] and "Çıkarılanlar" in wb.sheetnames
    assert EY.baslik_satiri(wb["Rapor"]) == 2 and ilk[1] == EY.basliklar(wb["Rapor"])[0]    # tek bilgi satırı, başlık hemen altta
    assert a.put(f"/api/raporlar/{rid}/haric/not", json={"gizli": True}).status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(a.get("/api/raporlar/excel", params={"rapor_id": rid}).content))
    ilk = [r[0].value for r in list(wb["Rapor"].iter_rows())[:2]]
    assert "gizledi" in ilk[0] and not str(ilk[1]).startswith("Önce")
    # çıkarma yoksa sayfa birebir eski: 1. satır başlık
    wb = openpyxl.load_workbook(io.BytesIO(a.get("/api/raporlar/excel",
                                                 params={"rapor_id": _rapor(a, ad="Yalin")}).content))
    assert list(wb["Rapor"].iter_rows())[0][0].value != "" and "çıkarıldı" not in str(list(wb["Rapor"].iter_rows())[0][0].value)
