"""Tur 63-F4 — "Pano yalan söylemez" tutarlılık açıkları (RAPOR-63F EK-F4). Veriler UYDURMA (tohum test_t63f'den).

1 etkisiz saklı çıkarma: rapor süzgeci sonradan değişince kapsam dışına düşen çıkarma rozette/adette SAYILMAZ, `etkisiz`
  listesinde ayrı söylenir (silinmez) · 2 Teklifler listesi/Excel kayıt gösterir, kurala giren grup işaretlenir (KPI
  saymaz, fark basis'te) · 3 kalıcı kurala giren kalem "pahalı alım" bulgusu üretmez, gizlenen sayı söylenir; kural
  ekle / geri al → bulgular yeniden hesaplanır · 5 B1 ikinci kilit: "yalnız kendi" okuyucuda görünmeyen kural hedefi
  "bulunamadı" sayılmaz."""
import io
import json
import sqlite3

import openpyxl
import pytest

from tests.test_t63f3_denetim import _kural
from tests.test_t63f_haric_tutma import (EPAL, FILTRE, FIYAT_TANIM, STREC, URUN_TANIM, _calis, _govde, _rapor,
                                         kur)  # noqa: F401  (kur = fikstür)

ETKISIZ = "Rapor süzgecinde olmadığı için etkisi yok"


def _sql(db, *komutlar):
    c = sqlite3.connect(db)
    try:
        for k in komutlar:
            c.execute(*k) if isinstance(k, tuple) else c.execute(k)
        c.commit()
    finally:
        c.close()


# ── 1. Etkisiz saklı çıkarma ────────────────────────────────────────────────────────────────────────────────────────

def test_etkisiz_sakli_cikarma_rozette_sayilmaz_ayri_listelenir(kur):
    a, murat = kur["admin"], kur["murat"]
    rid = _rapor(a, URUN_TANIM, ad="etkisiz", shared=True)
    for h in (EPAL, STREC):
        assert a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [h])).status_code == 200
    assert _calis(a, rid)["haric"]["rozet"] == "2 satır çıkarıldı"
    # süzgeç sonradan Firma Iki'ye: E-PAL bu kapsamda yok (SP-3: Streç + Granül)
    r = a.put(f"/api/raporlar/{rid}", json={"tanim": dict(URUN_TANIM, suzgec={"firma": 2, "yil": None, "f": []})})
    assert r.status_code == 200, r.text
    b = _calis(a, rid)
    h = b["haric"]
    assert h["adet"] == 1 and h["rozet"] == "1 satır çıkarıldı" and h["rapor_adet"] == 1 and h["kural_adet"] == 0
    assert [s["hedef"] for s in h["satirlar"]] == [STREC]
    assert h["etkisiz_adet"] == 1 and [s["hedef"] for s in h["etkisiz"]] == [EPAL]
    e = h["etkisiz"][0]
    assert e["etkisiz"] is True and e["etkisiz_metni"] == ETKISIZ and e["etki"]["kalem"] == 0 and e["geri_alinabilir"]
    # dayanak yalnız etkili çıkarmadan: SP-3 2 kalem → Streç çıkınca 1
    assert h["dayanak"]["metin"] == "1 / 2 kalem · 1 / 1 sipariş"
    assert b["toplam"]["degerler"]["harcama"] == pytest.approx(150)
    # tanımda silinmedi
    c = sqlite3.connect(kur["db"])
    d = json.loads(c.execute("SELECT definition FROM saved_reports WHERE id=?", (rid,)).fetchone()[0])
    c.close()
    assert sorted(s["hedef"] for s in d["haric"]["satirlar"]) == [EPAL, STREC]
    # not gizliyken başka okuyucu: ayrıntı (etkisiz listesi dahil) gelmez, sayı gelir
    assert a.put(f"/api/raporlar/{rid}/haric/not", json={"gizli": True}).status_code == 200
    v = _calis(murat, rid)["haric"]
    assert "etkisiz" not in v and v["etkisiz_adet"] == 1 and v["rozet"] == "1 satır çıkarıldı"


def test_yalniz_etkisiz_cikarma_rozet_yok_toplam_degismez(kur):
    a = kur["admin"]
    rid = _rapor(a, URUN_TANIM, ad="yalniz etkisiz")
    assert a.post(f"/api/raporlar/{rid}/haric", json=_govde("urun", [EPAL])).status_code == 200
    r = a.put(f"/api/raporlar/{rid}", json={"tanim": dict(URUN_TANIM, suzgec={"firma": 2, "yil": None, "f": []})})
    assert r.status_code == 200, r.text
    b = _calis(a, rid)
    h = b["haric"]
    assert h["adet"] == 0 and h["rozet"] is None and h["rapor_adet"] == 0 and h["satirlar"] == []
    assert [s["hedef"] for s in h["etkisiz"]] == [EPAL] and h["etkisiz"][0]["etkisiz_metni"] == ETKISIZ
    assert h["tumu_cikarildi"] is False and "veri_yok" not in b
    assert b["toplam"]["degerler"]["harcama"] == pytest.approx(450)
    assert h["dayanak"]["metin"] == "2 / 2 kalem · 1 / 1 sipariş"
    # Excel: rozet satırı yok (etkili çıkarma yok)
    x = a.get("/api/raporlar/excel", params={"rapor_id": rid})
    assert x.status_code == 200, x.text
    wb = openpyxl.load_workbook(io.BytesIO(x.content))
    metin = " ".join(str(c.value) for ws in wb for row in ws.iter_rows() for c in row if c.value is not None)
    assert "satır çıkarıldı" not in metin and "None ·" not in metin


# ── 2. Teklifler listesi / Excel: kayıt gösterir, kural işaretler ───────────────────────────────────────────────────

def _teklif_tohumu(db):
    q = ("INSERT INTO quotes(internal_req_no, internal_req_key, supplier_id, company_id, product_id, price, currency, "
         "quote_date) VALUES(?,?,?,?,?,?,?,?)")
    _sql(db, *[(q, r) for r in [
        ("T1", "T1", 1, 1, EPAL, 100, "TRY", "2025-01-05"), ("T1", "T1", 2, 1, EPAL, 105, "TRY", "2025-01-06"),
        ("T2", "T2", 1, 1, FILTRE, 90, "TRY", "2025-02-01"), ("T2", "T2", 2, 1, FILTRE, 95, "TRY", "2025-02-02"),
        ("T3", "T3", 3, 2, 4, 3, "TRY", "2025-03-01"), ("T3", "T3", 2, 2, 4, 4, "TRY", "2025-03-02")]],
         "UPDATE purchase_orders SET internal_req_no = 'T2', internal_req_key = 'T2' WHERE id = 2")


def _excel_tablo(r, baslik="Talep No"):
    assert r.status_code == 200, r.text
    ws = openpyxl.load_workbook(io.BytesIO(r.content))["Teklifler"]
    rows = [[c.value for c in row] for row in ws.iter_rows()]
    bas = next(i for i, x in enumerate(rows) if baslik in x)
    return rows[bas], rows[bas + 1:]


def test_teklif_listesi_kurali_isaretler_silmez_excel_kural_sutunu(kur):
    a = kur["admin"]
    _teklif_tohumu(kur["db"])
    once = a.get("/api/quotes/comparisons").json()
    assert once["total"] == 3 and all("kural_haric" not in g for g in once["data"])
    assert "kalici_kural" not in once["basis"]
    bas, _ = _excel_tablo(a.get("/api/export/quotes.xlsx"))
    assert "Kural" not in bas                                              # kural yok: dosya birebir eski
    kid = _kural(a, duzey="urun", hedefler=[EPAL])
    li = a.get("/api/quotes/comparisons").json()
    assert li["total"] == 3                                                # liste kayıt gösterir — satır silinmez
    isaret = {g["internal_req_no"]: (g["kural_haric"], g["kural_id"]) for g in li["data"]}
    assert isaret == {"T1": (True, kid), "T2": (False, None), "T3": (False, None)}
    kk = li["basis"]["kalici_kural"]
    assert kk["liste_farki"].startswith("KPI şeridi kural gereği hariç 1 teklif grubunu saymaz")
    assert "ürün koduyla" in kk["kalem_kurali_siniri"]
    s = a.get("/api/quotes/summary").json()
    assert s["total_groups"] == 2 and s["basis"]["kalici_kural"]["liste_farki"] == kk["liste_farki"]
    bas, satir = _excel_tablo(a.get("/api/export/quotes.xlsx"))
    i, t = bas.index("Kural"), bas.index("Talep No")
    hucre = {r[t]: r[i] for r in satir if r[t]}
    assert hucre == {"T1": f"Kural gereği hariç · kural #{kid}", "T2": None, "T3": None}
    # sütun seçimli (katalog) dışa aktarma da işaretler
    # 63-E2: sütun seçimli Excel başlığı KISA addır (tam ad "Açıklamalar" sayfasında) — tek sözlükten okunur
    from app.services.kisaltmalar import katalog_kisa
    dahili = katalog_kisa("Dahili sipariş no")
    bas2, satir2 = _excel_tablo(a.get("/api/export/quotes.xlsx", params={"sutunlar": "internal_req_no,currency"}),
                                dahili)
    t2 = bas2.index(dahili)
    assert {r[t2]: r[bas2.index("Kural")] for r in satir2 if r[t2]} == hucre
    # geri al → işaret ve alan kalkar
    assert a.post(f"/api/ayarlar/haric-tutma/{kid}/geri-al").status_code == 200
    son = a.get("/api/quotes/comparisons").json()
    assert all("kural_haric" not in g for g in son["data"]) and "kalici_kural" not in son["basis"]


def test_teklif_yalniz_urun_koduyla_bagli_grupta_kalem_kurali_eslesmez(kur):
    """Belgelenen sınır (davranış değişmez): teklif satırının ürünü siparişinkinden AYRI kayıt (aynı kod) → grup koda
    bağlanır; kalem kuralı grup anahtarına (ürün KİMLİĞİ) bağlandığından o grubu ne KPI'dan çıkarır ne işaretler."""
    a, db = kur["admin"], kur["db"]
    _sql(db, "INSERT INTO products(id, code, name, unit) VALUES (9, 'F220', 'Filtre kagidi (teklif kaydi)', 'RULO')",
         ("INSERT INTO quotes(internal_req_no, internal_req_key, supplier_id, company_id, product_id, price, currency, "
          "quote_date) VALUES ('T2','T2',1,1,9,90,'TRY','2025-02-01'), ('T2','T2',2,1,9,95,'TRY','2025-02-02')",),
         "UPDATE purchase_orders SET internal_req_no = 'T2', internal_req_key = 'T2' WHERE id = 2")
    g0 = a.get("/api/quotes/comparisons").json()
    assert g0["total"] == 1 and g0["data"][0]["link_status"] != "no_order", g0["data"][0]
    _kural(a, duzey="kalem", hedefler=[3])                                  # SP-2 Filtre kalemi (talep T2)
    li = a.get("/api/quotes/comparisons").json()
    assert [(g["kural_haric"], g["kural_id"]) for g in li["data"]] == [(False, None)]
    assert a.get("/api/quotes/summary").json()["total_groups"] == 1


# ── 3. Bulgular: kurala giren kalem pahalı alım bulgusu üretmez ─────────────────────────────────────────────────────

def _pahali_tohum(db):
    """SP-5 (Firma Bir, Mayıs): E-PAL 130 (önceki 100) · Filtre 150 (önceki 100) → iki "son alıma göre pahalı" kalem."""
    _sql(db, "INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
             "order_type) VALUES (5, 'SP-5', 1, 1, '2025-05-10', 'TRY', 1.0, 'PO001')",
         "INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, "
         "delivery_status) VALUES (20, 5, 1, 10, 'AD', 130, 1300, 'OK'), (21, 5, 2, 2, 'RULO', 150, 300, 'OK')")


def _son_alim(c):
    r = c.get("/api/bulgular/")
    assert r.status_code == 200, r.text
    j = r.json()
    return next(b for b in j["items"] if b["kural"] == "son-alim-pahali"), j


def test_bulgular_kurala_giren_kalem_pahali_alim_uretmez_gizlenen_sayilir(kur):
    a = kur["admin"]
    _pahali_tohum(kur["db"])
    b, j = _son_alim(a)
    assert b["hesap"] == "bulgu" and b["sayi"] == 2 and "kalici_kural" not in j["basis"]
    assert b["tutar_try"] == pytest.approx(300 + 100)                      # (130−100)×10 + (150−100)×2
    kid = _kural(a, duzey="urun", hedefler=[EPAL])
    b, j = _son_alim(a)
    assert b["sayi"] == 1 and b["tutar_try"] == pytest.approx(100)         # sayı = tutar kümesi (Fiyat ekranı)
    assert "E-PAL" not in json.dumps(b["kanit"], ensure_ascii=False)
    assert {"metin": "kalıcı kural gereği hariç kalem", "sayi": 4} in b["haric"]
    kk = j["basis"]["kalici_kural"]
    assert kk["gizlenen"] == 1 and kk["metin"] == "1 bulgu kural gereği gösterilmiyor"
    assert kk["kurallar"]["son-alim-pahali"] == 4
    f = a.get("/api/analiz/fiyat").json()
    assert f["onceki_alim"]["etki_try"] == pytest.approx(b["tutar_try"])
    # kalem kuralı da (Filtre kalemi): iki bulgu da gizli → temiz, gerçek sıfır
    kid2 = _kural(a, duzey="kalem", hedefler=[21])
    b, j = _son_alim(a)
    # kalan kalemlerin karşılaştırılabilir önceki alımı yok → veri yok (0 değil); kural satırı ve gizlenen sayı söylenir
    assert b["hesap"] == "veri_yok" and b["sayi"] is None and j["basis"]["kalici_kural"]["gizlenen"] == 2
    assert {"metin": "kalıcı kural gereği hariç kalem", "sayi": 5} in b["haric"]
    # geri al → bulgular yeniden hesaplanır (önbellek veri sürümüyle düşer), eski hâl
    for k in (kid, kid2):
        assert a.post(f"/api/ayarlar/haric-tutma/{k}/geri-al").status_code == 200
    b, j = _son_alim(a)
    assert b["sayi"] == 2 and "kalici_kural" not in j["basis"]
    assert all(h["metin"] != "kalıcı kural gereği hariç kalem" for h in b["haric"])


# ── 5. B1 ikinci kilit: "yalnız kendi" okuyucu ──────────────────────────────────────────────────────────────────────

def test_B1_yalniz_kendi_okuyucuda_gorunmeyen_kural_hedefi_bulunamadi_sayilmaz(kur):
    """Kural hedefi (SP-2 kalemi) okuyucunun "yalnız kendi" gölgesinde görünmez ama ANA tabloda vardır: okuyucuya
    "kural kaydı bulunamadı" denmez (hedef_durumu ANA tablodan — F3 B1 ikinci kilit)."""
    from tests.test_t53_yetki_devri import _kullanici as kendi_kullanici
    a, db = kur["admin"], kur["db"]
    _sql(db, "UPDATE purchase_orders SET buyer = 'Uyd Kendi' WHERE id IN (1, 4)")
    _kural(a, duzey="kalem", hedefler=[3])                                  # SP-2 — kendi okuyucuya görünmez
    rid = _rapor(a, FIYAT_TANIM, ad="paylasilan fiyat", shared=True)
    k, _, _ = kendi_kullanici(a, "kendi63", kendi=True, sat_adi="Uyd Kendi")
    me = k.get("/api/auth/me").json()
    assert me["siparis_kapsami"]["durum"] == "kendi"
    b = _calis(k, rid)
    assert {s["anahtar"] for s in b["satirlar"] if s.get("tur") == "satir"} == {EPAL}   # gölge gerçekten daraltıyor
    s = json.dumps(b, ensure_ascii=False)
    assert "bulunamadı" not in s and "kural_uyari" not in b and "haric" not in b
    f = k.get("/api/analiz/fiyat").json()
    assert "kalici_kural" not in f["basis"] and "bulunamadı" not in json.dumps(f, ensure_ascii=False)
    # yönetici aynı kuralı etkili görür (kural gerçekten var ve eşleşiyor)
    ab = _calis(a, rid)["haric"]
    assert ab["kural_adet"] == 1 and ab["kural_uyari"] is None
