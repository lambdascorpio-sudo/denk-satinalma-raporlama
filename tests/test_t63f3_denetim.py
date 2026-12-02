"""Tur 63-F3 — taze-göz denetimin (iç kayıt) bulgularının kalıcı testleri.

B1 firma sınırı: kural bilgisi (ürün adı, sipariş no, açıklama, adet, "kayıt bulunamadı") yalnız okuyucunun izinli
   firmalarındaki kurallardan · B2 ürün çekmecesi aynı sınırla · B3 `haric` oku-değiştir-yaz yarışında kayıp yok ·
B4 rapor kapsamı dışındaki hedef 400 · B5 (KAPI kararı) kopyalayan kendi kopyasının sahibidir · Ş1 etkisiz kural alan
üretmez · Ş2 firma birleştirmesinde iki firmanın aynı ürüne etkin kuralı. Veriler UYDURMA (tohum test_t63f'den)."""
import json
import sqlite3
import threading

import pytest

from tests.test_r3_paylasim_zamanlama import _istemci, _kullanici, _profil
from tests.test_t63f_haric_tutma import (ACIKLAMA, EPAL, FILTRE, FIYAT_TANIM, GRANUL, STREC, URUN_TANIM, _calis,
                                         _govde, _rapor, kur)  # noqa: F401  (kur = fikstür)


def _firma1(kur, ad="fb1"):
    """Yalnız Firma Bir'e yetkili satınalmacı (rapor.kur açık)."""
    from app import yetki_profili as YP
    a = kur["admin"]
    _kullanici(a, ad, _profil(a, "Firma1 sat " + ad, [1], sorted(YP.IZLEYICI_EKRANLARI)))
    return _istemci(ad, "Yeni-Sifre-2026")


def _kural(a, **g):
    r = a.post("/api/ayarlar/haric-tutma", json={"neden": "diger", "aciklama": ACIKLAMA, **g})
    assert r.status_code == 200, r.text
    return r.json()["kural_id"][0]


def _metin(x) -> str:
    return json.dumps(x, ensure_ascii=False)


# ── B1 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_B1_baska_firmanin_kurali_okuyana_sizmaz_ve_bulunamadi_denmez(kur):
    a = kur["admin"]
    fb1 = _firma1(kur)
    _kural(a, duzey="kalem", hedefler=[7], aciklama="Gizli firma iki kalem aciklamasi")       # SP-3 (Firma Iki)
    _kural(a, duzey="urun", hedefler=[GRANUL], aciklama="Firma iki granul ozel anlasma", firma_id=2)
    rid = _rapor(fb1, FIYAT_TANIM, ad="fb1 fiyat")
    b = _calis(fb1, rid)
    f = fb1.get("/api/analiz/fiyat").json()
    t = fb1.get("/api/quotes/savings")
    assert t.status_code == 200, t.text
    for ad, y in (("rapor", b), ("fiyat", f), ("tasarruf", t.json())):
        s = _metin(y)
        assert "SP-3" not in s and "Strec film 23 ·" not in s, ad
        assert "Gizli firma iki" not in s and "Firma iki granul" not in s, ad
        assert "bulunamadı" not in s, ad
    assert "kural_uyari" not in b and "haric" not in b
    assert "kalici_kural" not in f["basis"] and "kalici_kural" not in (t.json().get("basis") or {})
    # yönetici (tüm firmalar) iki kuralı da görür — davranış değişmedi
    ab = _calis(a, _rapor(a, FIYAT_TANIM, ad="admin fiyat"))
    assert ab["haric"]["kural_adet"] == 2 and ab["haric"]["kural_uyari"] is None


def test_B1_kapsamdaki_kayitsiz_kural_yine_soylenir(kur):
    """Okuyucunun kapsamındaki (tüm firmalar) kuralın hedefi gerçekten yoksa uyarı kısıtlı okuyucuda da kalır."""
    a = kur["admin"]
    fb1 = _firma1(kur)
    _kural(a, duzey="urun", hedefler=[GRANUL])
    _kural(a, duzey="kalem", hedefler=[7])                                       # Firma Iki — fb1'e görünmez
    c = sqlite3.connect(kur["db"])
    c.execute("PRAGMA foreign_keys = OFF")
    c.execute("UPDATE hesap_haric_kurallari SET hedef_id = 777 WHERE duzey = 'urun'")
    c.commit()
    c.close()
    b = _calis(fb1, _rapor(fb1, FIYAT_TANIM, ad="fb1 fiyat"))
    assert b["kural_uyari"]["metin"] == "1 kural kaydı bulunamadı"
    assert [k["hedef_id"] for k in b["kural_uyari"]["kurallar"]] == [777]
    assert fb1.get("/api/analiz/fiyat").json()["basis"]["kalici_kural"]["uyari"]["adet"] == 1


# ── B2 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_B2_urun_cekmecesi_yalniz_okuyanin_firmasindaki_kurali_gosterir(kur):
    a = kur["admin"]
    fb1 = _firma1(kur)
    _kural(a, duzey="urun", hedefler=[GRANUL], aciklama="Firma iki granul ozel anlasma", firma_id=2)
    g = fb1.get(f"/api/products/{GRANUL}/fiyat-gecmisi")
    assert g.status_code == 200, g.text
    assert g.json()["kalici_kural"] is None and "Firma iki granul" not in g.text
    assert a.get(f"/api/products/{GRANUL}/fiyat-gecmisi").json()["kalici_kural"]["urun"][0]["firma_id"] == 2
    _kural(a, duzey="urun", hedefler=[GRANUL], aciklama="Firma bir granul anlasmasi", firma_id=1)
    u = fb1.get(f"/api/products/{GRANUL}/fiyat-gecmisi").json()["kalici_kural"]["urun"]
    assert [k["firma_id"] for k in u] == [1]


# ── B3 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────

def _yaris(monkeypatch, *isler):
    """Her iş ilk `_sakli_haric` okumasından sonra bariyerde bekler: hepsi aynı ESKİ tanımı okumuş olur, sonra yazar."""
    from app.routers import raporlar as RR
    orj = RR._sakli_haric
    bar = threading.Barrier(len(isler), timeout=30)
    yerel = threading.local()

    def yavas(ham):
        out = orj(ham)
        if not getattr(yerel, "bekledi", False):
            yerel.bekledi = True
            bar.wait()
        return out
    monkeypatch.setattr(RR, "_sakli_haric", yavas)
    sonuc = [None] * len(isler)

    def kos(i, fn):
        sonuc[i] = fn()
    th = [threading.Thread(target=kos, args=(i, fn)) for i, fn in enumerate(isler)]
    [x.start() for x in th]
    [x.join() for x in th]
    monkeypatch.setattr(RR, "_sakli_haric", orj)
    return [r.status_code for r in sonuc]


def _tanim(db, rid):
    c = sqlite3.connect(db)
    try:
        return json.loads(c.execute("SELECT definition FROM saved_reports WHERE id=?", (rid,)).fetchone()[0])
    finally:
        c.close()


def test_B3_eszamanli_iki_cikarma_ikisi_de_tanimda_kalir(kur, monkeypatch):
    a, db = kur["admin"], kur["db"]
    rid = _rapor(a, URUN_TANIM, ad="yaris")
    st = _yaris(monkeypatch, lambda: a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [EPAL])),
                lambda: a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [FILTRE])))
    assert st == [200, 200]
    assert sorted(s["hedef"] for s in _tanim(db, rid)["haric"]["satirlar"]) == [EPAL, FILTRE]
    c = sqlite3.connect(db)
    assert c.execute("SELECT COUNT(*) FROM audit_log WHERE action='rapor_haric_ekle' AND ok=1").fetchone()[0] == 2
    c.close()


def test_B3_cikarma_not_geri_al_ve_kaydet_yarisinda_kayip_yok(kur, monkeypatch):
    a, db = kur["admin"], kur["db"]
    # çıkar × not gizle
    rid = _rapor(a, URUN_TANIM, ad="yaris not")
    st = _yaris(monkeypatch, lambda: a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [EPAL])),
                lambda: a.put(f"/api/raporlar/{rid}/haric/not", json={"gizli": True}))
    h = _tanim(db, rid)["haric"]
    assert st == [200, 200] and h["not_gizli"] is True and [s["hedef"] for s in h["satirlar"]] == [EPAL]
    # çıkar × geri al (başka satır)
    rid = _rapor(a, URUN_TANIM, ad="yaris geri al")
    assert a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [EPAL])).status_code == 200
    eid = _tanim(db, rid)["haric"]["satirlar"][0]["id"]
    st = _yaris(monkeypatch, lambda: a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [FILTRE])),
                lambda: a.post(f"/api/raporlar/{rid}/haric/{eid}/geri-al"))
    assert st == [200, 200] and [s["hedef"] for s in _tanim(db, rid)["haric"]["satirlar"]] == [FILTRE]
    # üzerine kaydet (PUT, :702 yolu) × çıkar
    rid = _rapor(a, URUN_TANIM, ad="yaris kaydet")
    yeni = dict(URUN_TANIM, olculer=["harcama", "kalem_sayisi"])
    st = _yaris(monkeypatch, lambda: a.put(f"/api/raporlar/{rid}", json={"tanim": yeni}),
                lambda: a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [STREC])))
    d = _tanim(db, rid)
    assert st == [200, 200] and d["olculer"] == ["harcama", "kalem_sayisi"]
    assert [s["hedef"] for s in d["haric"]["satirlar"]] == [STREC]


# ── B4 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_B4_rapor_kapsami_disindaki_hedef_400(kur):
    a = kur["admin"]
    rid = _rapor(a, dict(URUN_TANIM, suzgec={"firma": 1, "yil": None, "f": []}), ad="firma1 urun")
    for yol in (f"/api/raporlar/{rid}/haric", f"/api/raporlar/{rid}/haric/onizleme"):
        r = a.post(yol, json=_govde("kalem", [7]))                               # SP-3 = Firma Iki
        assert r.status_code == 400 and r.json()["detail"] == "Bu satır raporda yok", (yol, r.text)
    b = _calis(a, rid)
    assert "haric" not in b and b["toplam"]["degerler"]["harcama"] == pytest.approx(2700)
    # kapsamdaki hedef çıkar (kalem 8 değil 5: Firma Bir granülü)
    assert a.post(f"/api/raporlar/{rid}/haric", json=_govde("kalem", [5])).status_code == 200
    assert _calis(a, rid)["haric"]["rozet"] == "1 satır çıkarıldı"
    # yıl süzgeci dışı ürün de raporda yok
    rid2 = _rapor(a, dict(URUN_TANIM, suzgec={"firma": None, "yil": 2019, "f": []}), ad="2019")
    assert a.post(f"/api/raporlar/{rid2}/haric/onizleme", json=_govde("urun", [EPAL])).status_code == 400


# ── B5 (KAPI kararı: kabul edilen davranış) ─────────────────────────────────────────────────────────────────────────

def test_B5_not_gizli_rapor_kopyasi_kopyalayanin_kendi_raporudur(kur):
    """Not gizleme SUNUM içindir, gizlilik değil: paylaşılan raporda alıcı ayrıntıyı görmez; "Kopyasını kaydet" ile
    kopyalayan kendi kopyasının sahibidir — çıkarmalar taşınır, ayrıntıyı görür, notu açabilir (KAPI kararı B5)."""
    a, murat = kur["admin"], kur["murat"]
    rid = _rapor(a, URUN_TANIM, ad="gizli kaynak", shared=True)
    assert a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [EPAL])).status_code == 200
    assert a.put(f"/api/raporlar/{rid}/haric/not", json={"gizli": True}).status_code == 200
    v = _calis(murat, rid)["haric"]
    assert "satirlar" not in v and "once" not in v and v["rozet"] == "1 satır çıkarıldı"
    r = murat.post("/api/raporlar", json={"name": "kopyam", "tanim": URUN_TANIM, "kaynak_id": rid})
    assert r.status_code == 200, r.text
    k = _calis(murat, r.json()["id"])["haric"]
    assert k["not_gizli"] is True and [s["aciklama"] for s in k["satirlar"]] == [ACIKLAMA]
    assert murat.put(f"/api/raporlar/{r.json()['id']}/haric/not", json={"gizli": False}).status_code == 200
    assert "satirlar" not in _calis(murat, rid)["haric"]                       # kaynak rapor hâlâ gizli


# ── Ş1 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_S1_kapsamda_etkisi_olmayan_kural_alan_uretmez(kur):
    a = kur["admin"]
    _kural(a, duzey="urun", hedefler=[GRANUL], firma_id=2)
    f1 = a.get("/api/analiz/fiyat", params={"company_id": 1}).json()["basis"]
    assert "kalici_kural" not in f1
    t1 = a.get("/api/quotes/savings", params={"company_id": 1}).json()
    assert "kalici_kural" not in (t1.get("basis") or {})
    f = a.get("/api/analiz/fiyat").json()["basis"]                            # tüm firmalar: etkisi var
    assert f["kalici_kural"]["metin"] == "1 ürün kural gereği hariç"


# ── Ş2 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_S2_firma_birlestirme_iki_firmanin_ayni_urune_kurali(kur):
    """İki firma (aynı kod anahtarı) birleşirken ikisinde de aynı ürüne ETKİN kural var: birleşenin kuralı kalana
    taşınırsa kısmi tekil indeks ihlal olur. Beklenen: küme birleştirilmez, veri bozulmaz, neden Türkçe."""
    from app.services import birlestir as B
    a = kur["admin"]
    c = sqlite3.connect(kur["db"])
    c.execute("INSERT INTO companies(id, code, name) VALUES (5, 'K9', 'Firma Dokuz'), (6, 'k 9', 'Firma Dokuz')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
              "exchange_rate, order_type) VALUES (5, 'SP-5', 5, 1, '2025-05-10', 'TRY', 1.0, 'PO001'), "
              "(6, 'SP-6', 6, 1, '2025-06-10', 'TRY', 1.0, 'PO001')")
    c.execute("INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, "
              "delivery_status) VALUES (15, 5, 4, 10, 'KG', 3, 30, 'OK'), (16, 6, 4, 10, 'KG', 3, 30, 'OK')")
    c.commit()
    c.close()
    _kural(a, duzey="urun", hedefler=[GRANUL], firma_id=5)
    _kural(a, duzey="urun", hedefler=[GRANUL], firma_id=6)
    once = sqlite3.connect(kur["db"])
    k0 = once.execute("SELECT id, firma_id, durum FROM hesap_haric_kurallari ORDER BY id").fetchall()
    f0 = once.execute("SELECT id FROM companies ORDER BY id").fetchall()
    once.close()
    c = sqlite3.connect(kur["db"])
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    c.execute("BEGIN")
    plan = B.birlestir(c)
    c.commit()
    c.close()
    k9 = [k for k in plan["atlanan"] if k["varlik"] == "firma" and {u["id"] for u in k["uyeler"]} == {5, 6}]
    assert len(k9) == 1 and "kalıcı hariç tutma kuralı" in k9[0]["neden"], plan["atlanan"]
    c = sqlite3.connect(kur["db"])
    assert c.execute("SELECT id, firma_id, durum FROM hesap_haric_kurallari ORDER BY id").fetchall() == k0
    assert c.execute("SELECT id FROM companies ORDER BY id").fetchall() == f0
    c.close()


# ── KAPI ek maddesi: Teklifler KPI şeridi kalıcı kuralı uygular ───────────────────────────────────────────────────────

def test_teklifler_kpi_kalici_kurali_uygular_ve_geri_al_eski_hal(kur):
    a = kur["admin"]
    c = sqlite3.connect(kur["db"])
    q = ("INSERT INTO quotes(internal_req_no, internal_req_key, supplier_id, company_id, product_id, price, currency, "
         "quote_date) VALUES(?,?,?,?,?,?,?,?)")
    for r in [("T1", "T1", 1, 1, EPAL, 100, "TRY", "2025-01-05"), ("T1", "T1", 2, 1, EPAL, 105, "TRY", "2025-01-06"),
              ("T2", "T2", 1, 1, FILTRE, 90, "TRY", "2025-02-01"), ("T2", "T2", 2, 1, FILTRE, 95, "TRY", "2025-02-02"),
              ("T3", "T3", 3, 2, GRANUL, 3, "TRY", "2025-03-01"), ("T3", "T3", 2, 2, GRANUL, 4, "TRY", "2025-03-02")]:
        c.execute(q, r)
    c.execute("UPDATE purchase_orders SET internal_req_no = 'T2', internal_req_key = 'T2' WHERE id = 2")
    c.commit()
    c.close()
    once = a.get("/api/quotes/summary").json()
    assert once["total_groups"] == 3 and "kalici_kural" not in once["basis"]
    kid = _kural(a, duzey="urun", hedefler=[EPAL])
    s = a.get("/api/quotes/summary").json()
    assert s["total_groups"] == 2
    kk = s["basis"]["kalici_kural"]
    assert kk["metin"] == "1 ürün kural gereği hariç" and kk["cikarilan_kalem"] == 1
    assert kk["birim"] == "teklif grubu" and kk["kaynak_metni"] == "2 teklif grubundan"
    # kalem kuralı: kalemin grubu (firma + talep no + ürün) düşer
    kid2 = _kural(a, duzey="kalem", hedefler=[3])                              # SP-2 Filtre (talep T2)
    assert a.get("/api/quotes/summary").json()["total_groups"] == 1
    # okuyucunun firma kapsamı: Firma Iki kuralı Firma Bir okuyucusunda yok
    _kural(a, duzey="urun", hedefler=[GRANUL], firma_id=2)
    fb1 = _firma1(kur)
    f = fb1.get("/api/quotes/summary").json()
    assert f["total_groups"] == 0 and "GRN" not in _metin(f)            # Firma Iki granül kuralı sızmaz
    assert [k["firma_id"] for k in f["basis"]["kalici_kural"]["kurallar"]] == [None, 1]
    # geri al → eski hâl
    for k in (kid, kid2):
        assert a.post(f"/api/ayarlar/haric-tutma/{k}/geri-al").status_code == 200
    s = a.get("/api/quotes/summary").json()
    assert s["total_groups"] == 2 and s["basis"]["kalici_kural"]["kurallar"][0]["firma_id"] == 2
