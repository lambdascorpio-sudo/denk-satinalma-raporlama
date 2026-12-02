"""Tur 6 H2 (mesaj-8 K7) — sipariş kalemlerinde 'Son alım' ve 'Son alıma göre %'. Uydurma fixture; gerçek veri YOK.

Kural TEK KAYNAK: app/services/analytics/icgoru.onceki_alim (kalem içgörüsü 'onceki_alim' de aynı fonksiyonu çağırır).
Tohum: tests/test_icgoru._seed (A, B gizli, C) + aşağıdaki ekler (hepsi firma A, evrak tipi PO001 — biri hariç):
  PO30/PO31  P8  1 → 10        tam 10× kenarı: temiz (+%900)
  PO32..34   P9  100 → 102 → 104,1   +%2,0 (nötr kenar) · +%2,06 (artış)
  PO35       P1  115, 2025-04-01, evrak tipi GIZLI-TIP — sütun kuralıyla gizlenen kayıt (I4'ün yöneticideki önceki alımı)
  PO40/PO41  P10 100 → 101,5    +%1,5: eski ≥%1 eşiğinde "pahalı", tek eşikte (±%2 sınır dahil) NÖTR
  PO36 (A, TRY, 2025-08-01) çok kalemli: I36 P1 2×130 (I4 120'ye +%8,33, +20 TL) · I37 P4 3×450 (I13 500'e −%10, −150 TL)
       · I38 P12 ilk alım · I39 P8 miktar YOK 11 (I31 10'a +%10) → çekmece toplam satırı
"""
import io

import openpyxl
import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.test_firma_yetki_detektor import _giris, _izleyici_ac, _kural_ver
from tests.test_icgoru import A, C, _izleyici, _seed


def _seed_ek(db_path):
    _seed(db_path)
    c = sqlite3.connect(db_path)
    x = c.execute
    x("UPDATE purchase_orders SET order_type = 'PO001'")
    x("INSERT INTO products(id, code, name) VALUES(8,'P8','Urun 8'),(9,'P9','Urun 9'),(10,'P10','Urun 10'),"
      "(12,'P12','Urun 12')")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
          "order_type, source) VALUES(?,?,?,?,?,?,?,?,'SA')")
    oi = ("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status, "
          "invoice_status) VALUES(?,?,?,?,?,?,'OK','OK')")
    for (i, tarih, urun, fiyat, tip) in [(30, '2025-05-01', 8, 1, 'PO001'), (31, '2025-05-02', 8, 10, 'PO001'),
                                        (32, '2025-06-01', 9, 100, 'PO001'), (33, '2025-06-02', 9, 102, 'PO001'),
                                        (34, '2025-06-03', 9, 104.1, 'PO001'), (35, '2025-04-01', 1, 115, 'GIZLI-TIP'),
                                        (40, '2025-06-10', 10, 100, 'PO001'), (41, '2025-06-11', 10, 101.5, 'PO001')]:
        x(po, (i, f'PO{i}', A, 1, tarih, 'TRY', 1.0, tip))
        x(oi, (i, i, urun, 1, fiyat, fiyat))
    x(po, (36, 'PO36', A, 1, '2025-08-01', 'TRY', 1.0, 'PO001'))
    for (i, urun, miktar, fiyat) in [(36, 1, 2, 130), (37, 4, 3, 450), (38, 12, 1, 70), (39, 8, None, 11)]:
        x(oi, (i, 36, urun, miktar, fiyat, fiyat * (miktar or 1)))
    c.commit()
    c.close()


@pytest.fixture
def ortam(admin_client, db_path):
    _seed_ek(db_path)
    return admin_client, _izleyici(admin_client, "iz_sa", [A, C])


def _kurali_izleyici(admin):
    uid = _izleyici_ac(admin, "iz_kural", [A, C])
    _kural_ver(admin, uid, [{"field": "evrak_tipi", "values": ["PO001"]}])
    from app.main import app
    c = TestClient(app)
    _giris(c, "iz_kural", "Gecici-1234", "Kural-Izleyici-26")
    return c


def _liste(client, **q):
    r = client.get("/api/orders/items", params={"limit": 500, **q})
    assert r.status_code == 200, r.text
    return r.json()


def _satirlar(client, **q):
    return {r["item_id"]: r for r in _liste(client, **q)["data"]}


ALANLAR = ("son_alim", "son_alima_gore_pct", "son_alim_durum", "son_alim_neden", "son_alim_sapma_durumu")


def test_ayni_gun_sayilmaz(ortam):
    """I20 (USD, 07-10) ile I9 aynı gün: son alım I8 (06-10), I9 DEĞİL."""
    _, iz = ortam
    r = _satirlar(iz)[20]
    assert r["son_alim_durum"] == "hesaplandi" and r["son_alim"]["kalem_id"] == 8
    assert r["son_alim"]["tarih"] == "2025-06-10" and r["son_alim"]["siparis_id"] == 8
    assert r["son_alima_gore_pct"] == pytest.approx(7.1429, abs=1e-4)


def test_farkli_para_birimi_karsilastirilmaz(ortam):
    """I8 (USD 7): aynı firmadaki önceki P2 alımı TL (I7) — değişim yok + neden; I9 (USD) arada TL alım (I10) olsa da
    USD I8'e göre."""
    _, iz = ortam
    s = _satirlar(iz)
    r = s[8]
    assert r["son_alim_durum"] == "farkli_para_birimi" and r["son_alima_gore_pct"] is None
    assert r["son_alim"]["para_birimi"] == "TL" and r["son_alim"]["kalem_id"] == 7
    assert "para birim" in r["son_alim_neden"] and r["son_alim_sapma_durumu"] is None
    assert s[9]["son_alim"]["kalem_id"] == 8 and s[9]["son_alim"]["para_birimi"] == "USD"
    assert s[9]["son_alima_gore_pct"] == pytest.approx(14.2857, abs=1e-4)


def test_ilk_alim_null_sifir_degil(ortam):
    """I13 (P4 tek alım) ve I5 (P1, firma C'nin ilk P1 alımı — A'nın alımları referans OLMAZ): değer None, 0 değil."""
    _, iz = ortam
    s = _satirlar(iz)
    for i in (13, 5):
        r = s[i]
        assert r["son_alim_durum"] == "ilk_alim" and r["son_alim"] is None
        assert r["son_alima_gore_pct"] is None and r["son_alima_gore_pct"] != 0
        assert "ilk alım" in r["son_alim_neden"]


def test_on_kat_belirsiz_karsilastirilmaz_tam_on_kat_temiz(ortam):
    """I12 (30) ↔ I11 (2): 15× → iki değerli grupta hangisinin yanlış olduğu bilinemez (suphe_siniflari: belirsiz) —
    değişim yok, son alım bilgi için döner. I31 (10) ↔ I30 (1): tam 10× temiz (+%900)."""
    from app.services.analytics.icgoru import suphe_siniflari
    _, iz = ortam
    s = _satirlar(iz)
    r = s[12]
    assert suphe_siniflari([30, 2]) == ["belirsiz", "belirsiz"]
    assert r["son_alim_durum"] == "supheli" and r["son_alima_gore_pct"] is None
    assert r["son_alim"]["kalem_id"] == 11 and "şüphe" in r["son_alim_neden"]
    assert suphe_siniflari([10, 1]) == ["temiz", "temiz"]
    assert s[31]["son_alim_durum"] == "hesaplandi" and s[31]["son_alima_gore_pct"] == pytest.approx(900.0)


def test_ton_bandi_iki_yuzde_notr(ortam):
    _, iz = ortam
    s = _satirlar(iz)
    assert s[33]["son_alima_gore_pct"] == pytest.approx(2.0) and s[33]["son_alim_sapma_durumu"] == "notr"
    assert s[34]["son_alim_sapma_durumu"] == "yukari"                       # +%2,06: artış = kötü
    assert s[3]["son_alim_sapma_durumu"] == "asagi"                         # 110 → 90: düşüş = iyi
    assert s[4]["son_alim"]["kalem_id"] == 35 and s[4]["son_alim_sapma_durumu"] == "yukari"   # 115 → 120 (kuralsız izleyici)
    assert s[31]["son_alim_sapma_durumu"] == "sapan"                        # ≥ %20


def test_gizli_kayit_referans_olmaz(ortam):
    """PO35 (evrak tipi GIZLI-TIP, 115) yöneticide I4'ün son alımıdır; evrak tipi kuralıyla onu görmeyen izleyicide son
    alım I3 (90) — gizli fiyat, tarih, sipariş no hiçbir alanda sızmaz. Firma B (gizli) kaydı hiç referans olmaz."""
    admin, iz_kuralsiz = ortam
    yon = _satirlar(admin)[4]
    assert yon["son_alim"]["kalem_id"] == 35 and yon["son_alim"]["birim_fiyat"] == 115
    iz = _kurali_izleyici(admin)          # giriş (oturum yazımı) veri sürümünü değiştirir — önbelleği ısıtmadan ÖNCE
    # aynı firma kümesinde kuralsız izleyici önce ister: önbellek (firma kümesi aynı) kural farkını anahtarda taşımalı
    assert _satirlar(iz_kuralsiz)[4]["son_alim"]["kalem_id"] == 35
    d = _liste(iz)
    s = {r["item_id"]: r for r in d["data"]}
    assert 35 not in s
    assert s[4]["son_alim"]["kalem_id"] == 3 and s[4]["son_alima_gore_pct"] == pytest.approx(33.3333, abs=1e-4)
    # Tur 49-Y2 (karar C): teklif kayıtları (quote_date taşıyan satırlar) kural altında meşru görünür; bir teklifin tarihi
    # gizli PO35'in tarihiyle aynı (2025-04-01) — sızıntı teklif satırları DIŞINDA ölçülür
    def tekliflersiz(x):
        if isinstance(x, dict):
            return {k: tekliflersiz(v) for k, v in x.items()}
        if isinstance(x, list):
            return [tekliflersiz(v) for v in x if not (isinstance(v, dict) and "quote_date" in v)]
        return x
    metin = str(d) + str(tekliflersiz(iz.get("/api/orders/4").json())) + str(tekliflersiz(
        iz.get("/api/orders/4/process").json()))
    for sizinti in ("PO35", "2025-04-01", "GIZLI"):
        assert sizinti not in metin, sizinti
    referanslar = {r["son_alim"]["kalem_id"] for r in d["data"] if r["son_alim"]}
    assert 6 not in referanslar and 35 not in referanslar                  # I6 = firma B


@pytest.mark.parametrize("kurali", [False, True])
def test_icgoru_ile_ayni_deger_iki_uc_esit(ortam, kurali):
    """Liste kalemi ↔ kalem içgörüsü 'onceki_alim' ↔ sipariş çekmecesi (/orders/{id} ve /process): aynı değer, aynı
    referans kalem, aynı neden."""
    admin, iz = ortam
    if kurali:
        iz = _kurali_izleyici(admin)
    s = _satirlar(iz)
    assert len(s) >= 20
    for i, r in s.items():
        o = next(x for x in iz.get(f"/api/icgoru/kalem/{i}").json()["items"] if x["key"] == "onceki_alim")
        if o["status"] == "hesaplandi":
            assert r["son_alima_gore_pct"] == o["value"], i
            assert r["son_alim"]["kalem_id"] == o["basis"]["onceki_kalem_id"], i
            assert r["son_alim"]["birim_fiyat"] == o["basis"]["onceki_fiyat"], i
        else:
            assert r["son_alima_gore_pct"] is None and r["son_alim_neden"] == o["reason"], i
        cek = {x["id"]: x for x in iz.get(f"/api/orders/{r['order_id']}").json()["items"]}
        sur = {x["id"]: x for x in iz.get(f"/api/orders/{r['order_id']}/process").json()["items_timeline"]}
        for uc in (cek[i], sur[i]):
            assert {a: uc[a] for a in ALANLAR} == {a: r[a] for a in ALANLAR}, i


def test_sunucu_siralamasi_ve_sayac(ortam):
    _, iz = ortam
    tum = _liste(iz, sort_by="degisim", sort_dir="desc")
    pct = [r["son_alima_gore_pct"] for r in tum["data"]]
    dolu = [p for p in pct if p is not None]
    assert dolu == sorted(dolu, reverse=True) and pct[:len(dolu)] == dolu      # boş değer sonda
    parca = _liste(iz, sort_by="degisim", sort_dir="desc", limit=3, offset=3)["data"]
    assert [r["item_id"] for r in parca] == [r["item_id"] for r in tum["data"][3:6]]   # sayfadan bağımsız
    tarih = [r["son_alim"]["tarih"] for r in _liste(iz, sort_by="son_alim", sort_dir="asc")["data"]
             if r["son_alim_durum"] == "hesaplandi"]
    assert tarih == sorted(tarih)
    say = tum["basis"]["son_alim"]["sayac"]
    durum = [r["son_alim_durum"] for r in tum["data"]]
    assert say["karsilastirilan"] == durum.count("hesaplandi") == len(dolu)
    assert say["ilk_alim"] == durum.count("ilk_alim")
    assert say["karsilastirilamaz"] == sum(durum.count(d) for d in ("farkli_para_birimi", "farkli_birim", "supheli"))
    assert say["pahali"] + say["ucuz"] + say["notr"] == say["karsilastirilan"]
    assert sum(v for k, v in say.items() if k not in ("pahali", "ucuz", "notr")) == tum["total"]
    assert iz.get("/api/orders/items", params={"sort_by": "yok"}).status_code == 400


# ── Takip turu (KAPI Tur 6): tek eşik · çekmece toplamı · Fiyat ekranı tek kaynak · Excel ─────────────────────────

def test_tek_esik_dort_yer_esit(ortam):
    """±%2 SINIR DAHİL nötr: I41 (+%1,5) ve I33 (+%2,0) hiçbir yerde "pahalı" değil. Pahalı kalem kümesi dört yerde aynı:
    kalem içgörüsü (tone kotu) · sipariş listesi (son_alim_sapma_durumu yukari/sapan) · Fiyat ekranı · Bulgular."""
    admin, _ = ortam
    s = _satirlar(admin)
    icg = {i: next(x for x in admin.get(f"/api/icgoru/kalem/{i}").json()["items"] if x["key"] == "onceki_alim")
           for i in s}
    for i in (41, 33):
        assert s[i]["son_alim_sapma_durumu"] == "notr" and icg[i]["tone"] == "notr", i
    assert s[34]["son_alim_sapma_durumu"] == "yukari" and icg[34]["tone"] == "kotu"     # +%2,06
    pahali_icg = {i for i, o in icg.items() if o["status"] == "hesaplandi" and o["tone"] == "kotu"}
    pahali_liste = {i for i, r in s.items() if r["son_alim_sapma_durumu"] in ("yukari", "sapan")}
    assert pahali_icg == pahali_liste and 41 not in pahali_liste and len(pahali_liste) >= 5
    f = admin.get("/api/analiz/fiyat").json()["onceki_alim"]
    b = next(x for x in admin.get("/api/bulgular/").json()["items"] if x["kural"] == "son-alim-pahali")
    assert f["kalem"] == b["sayi"] == len(pahali_liste)
    assert f["karsilastirilan"] - f["suphe_disi"] == sum(r["son_alim_durum"] == "hesaplandi" for r in s.values())
    assert "%2" in f["kural"] and "%1" not in f["kural"]


def test_cekmece_toplam_satiri(ortam):
    """PO36 (KAPI Tur 6 denetim düzeltmesi: ağırlık = kalem TRY tutarı, miktar DEĞİL): I36 260 TL +%8,3333 · I37 1.350 TL
    −%10 · I39 11 TL +%10 (miktarı yok ama tutarı var → ortalamaya girer, TL etkisine girmez) →
    (8,3333×260 − 10×1350 + 10×11) / 1621 = −6,9237 (miktar ağırlığı −2,6667 verirdi). TL etkisi = 20 − 150 = −130 =
    satırların toplamı; ilk alım hariç ama sayılır (0 değil). PO20 (USD, kur yok): % var, TL etkisi yok + kur_yok 1."""
    _, iz = ortam
    d = iz.get("/api/orders/36").json()
    oz = d["son_alim_ozeti"]
    assert oz["agirlikli_pct"] == pytest.approx((8.3333 * 260 - 10 * 1350 + 10 * 11) / 1621, abs=1e-4)
    assert oz["agirlikli_pct"] == pytest.approx(-6.9237, abs=1e-4)
    etkiler = [i["son_alim_etki_try"] for i in d["items"] if i["son_alim_etki_try"] is not None]
    assert etkiler == [20.0, -150.0] and oz["etki_try"] == sum(etkiler) == -130.0 and oz["etki_kalem"] == 2
    assert oz["sayac"] == {"toplam": 4, "karsilastirilan": 3, "ilk_alim": 1, "karsilastirilamaz": 0, "veri_yok": 0,
                           "tutar_yok": 0, "miktar_yok": 1, "kur_yok": 0}
    assert "tutar ağırlıklı" in oz["kural"] and "miktar ağırlıklı" not in oz["kural"]
    k = iz.get("/api/orders/20").json()["son_alim_ozeti"]
    assert k["etki_try"] is None and k["sayac"]["kur_yok"] == 1 and k["agirlikli_pct"] == pytest.approx(7.1429, abs=1e-4)
    # içgörü etkisi = kalemin işaretli etkisinin mutlak değeri
    o = next(x for x in iz.get("/api/icgoru/kalem/37").json()["items"] if x["key"] == "onceki_alim")
    assert o["impact_try"] == 150.0


def test_fiyat_ekrani_icgoru_fonksiyonunu_cagirir(monkeypatch, ortam):
    """Fiyat ekranı 'önceki alıma göre pahalı' kendi kopyasını değil icgoru.onceki_alim sonucunu kullanır."""
    from app.services.analytics import icgoru
    admin, _ = ortam
    once = admin.get("/api/analiz/fiyat").json()["onceki_alim"]
    asil = icgoru.onceki_alim

    def hep_ucuz(V, k, **kw):
        o = asil(V, k, **kw)
        return o | {"ton": "iyi"} if o["durum"] == "hesaplandi" else o
    monkeypatch.setattr(icgoru, "onceki_alim", hep_ucuz)
    icgoru.onbellek_temizle()
    sonra = admin.get("/api/analiz/fiyat").json()["onceki_alim"]
    assert once["kalem"] > 0 and sonra["kalem"] == 0 and sonra["karsilastirilan"] == once["karsilastirilan"]


@pytest.mark.parametrize("q", [{"sort_by": "degisim", "sort_dir": "desc"}, {"sort_by": "son_alim", "sort_dir": "asc"},
                               {}])
def test_excel_son_alim_sutunlari_ve_ekran_sirasi(ortam, q):
    _, iz = ortam
    ekran = _liste(iz, **q)["data"]
    r = iz.get("/api/export/order-items.xlsx", params=q)
    assert r.status_code == 200, r.text
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    satir = list(wb["Kalemler"].iter_rows(values_only=True))
    ac = {k: t for k, t, *_ in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True)}   # 63-K B3: kısa → tam ad
    assert tuple(ac.get(h, h) for h in satir[0][17:23]) == ("Önceki Alım Değeri", "Önceki Alım Döviz", "Önceki Alım Günü", "Önceki Alım Sipariş",
                               "Son Alıma Göre %", "Son Alım Okunuşu")
    satir = satir[1:]
    assert [x[0] for x in satir] == [d["order_no"] for d in ekran]
    for x, d in zip(satir, ekran):
        assert x[21] == d["son_alima_gore_pct"]
        assert x[17] == (d["son_alim"]["birim_fiyat"] if d["son_alim"] else None)
        assert x[20] == (d["son_alim"]["siparis_no"] if d["son_alim"] else None)
        if d["son_alima_gore_pct"] is None:
            assert x[22] == d["son_alim_neden"]
    okunus = {x[0]: x[22] for x in satir}
    assert okunus["PO41"] == "nötr (±%2 içi)" and okunus["PO34"] == "pahalı"


# ── Denetim düzeltmesi (KAPI Tur 6, DENETIM-H2): Y1 iki anlam · O1 aynı gün · farklı birim · D1 tek yuvarlama ─────────
# Ek tohum (hepsi firma A, TRY, evrak tipi PO001):
#   P13  PO50 + PO51 aynı gün (2025-09-01): I50 1×100, I51 3×120 → o günün miktar ağırlıklı ortalaması 115
#        PO52 (2025-09-10) I52 1×115 → +%0 (nötr). Eski kural (en büyük kimlik I51 = 120) −%4,17 derdi; ilk kayıt (100)
#        +%15; basit ortalama (110) +%4,55. PO57 (2025-10-01) I57 2×115, TUTARI YOK → toplam satırında tutar_yok.
#   P14  PO53 (2024-12-20) I53 100 → PO54 (2025-02-01) I54 130: gerçek son alım (dönemden bağımsız) +%30 pahalı;
#        2025 seçiliyken dönem içinde önceki alım YOK → Fiyat/Bulgular'a girmez.
#   P15  PO55 (2025-09-01) I55 50 KG → PO56 (2025-09-05) I56 60 ADET: aynı para birimi, farklı ölçü birimi.
#   P16  PO60..62 (2025-11-01..03) I60 1×1 → I61 0,1×1,04 (+%4, etki 0,004) → I62 0,1×1,0816 (+%4, etki 0,00416):
#        kalem başına yuvarlanmış etkiler 0,00 + 0,00; ham toplam 0,00816 → TEK yuvarlamada 0,01.

def _seed_duz(db_path):
    _seed_ek(db_path)
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO products(id, code, name) VALUES(13,'P13','Urun 13'),(14,'P14','Urun 14'),(15,'P15','Urun 15'),"
      "(16,'P16','Urun 16')")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
          "order_type, source) VALUES(?,?,?,?,?,'TRY',1.0,'PO001','SA')")
    oi = ("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, unit, delivery_status, "
          "invoice_status) VALUES(?,?,?,?,?,?,?,'OK','OK')")
    for (i, tarih, urun, miktar, fiyat, tutar, birim) in [
            (50, '2025-09-01', 13, 1, 100, 100, None), (51, '2025-09-01', 13, 3, 120, 360, None),
            (52, '2025-09-10', 13, 1, 115, 115, None), (57, '2025-10-01', 13, 2, 115, None, None),
            (53, '2024-12-20', 14, 1, 100, 100, None), (54, '2025-02-01', 14, 1, 130, 130, None),
            (55, '2025-09-01', 15, 1, 50, 50, 'KG'), (56, '2025-09-05', 15, 1, 60, 60, 'ADET'),
            (60, '2025-11-01', 16, 1, 1, 1, None), (61, '2025-11-02', 16, 0.1, 1.04, 0.104, None),
            (62, '2025-11-03', 16, 0.1, 1.0816, 0.10816, None)]:
        x(po, (i, f'PO{i}', A, 1, tarih))
        x(oi, (i, i, urun, miktar, fiyat, tutar, birim))
    c.commit()
    c.close()


@pytest.fixture
def ortam_duz(admin_client, db_path):
    _seed_duz(db_path)
    return admin_client, _izleyici(admin_client, "iz_duz", [A, C])


def _icg(client, i):
    return next(x for x in client.get(f"/api/icgoru/kalem/{i}").json()["items"] if x["key"] == "onceki_alim")


def test_o1_ayni_gun_miktar_agirlikli_ortalama(ortam_duz):
    """O1: referans günde birden çok önceki alım → o günün MİKTAR AĞIRLIKLI ortalaması (100×1 + 120×3) / 4 = 115; liste,
    kalem içgörüsü ve kural metni aynı şeyi söyler. Temsilci kayıt (bağlantı) o günün son kaydı I51."""
    _, iz = ortam_duz
    s = _satirlar(iz)
    r = s[52]
    assert r["son_alim"]["birim_fiyat"] == pytest.approx(115.0) and r["son_alim"]["ayni_gun_alim"] == 2
    assert r["son_alim"]["kalem_id"] == 51 and r["son_alim"]["tarih"] == "2025-09-01"
    assert r["son_alima_gore_pct"] == pytest.approx(0.0) and r["son_alim_sapma_durumu"] == "notr"
    o = _icg(iz, 52)
    assert o["value"] == pytest.approx(0.0) and o["basis"]["onceki_fiyat"] == pytest.approx(115.0)
    assert "o günün 2 alımının miktar ağırlıklı ortalaması" in o["basis"]["text"] and o["basis"]["records"] == 2
    kural = _liste(iz)["basis"]["son_alim"]["kural"]
    assert "MİKTAR AĞIRLIKLI" in kural and "dönemden bağımsız" in kural
    assert s[51]["son_alim_durum"] == "ilk_alim"            # aynı gün sayılmaz: I50 I51'in referansı değil


def test_farkli_olcu_birimi_karsilastirilmaz(ortam_duz):
    """Aynı para birimi, farklı ölçü birimi (KG → ADET): değişim yok, neden 'karşılaştırılmaz · farklı birim', önceki
    alım bilgi için döner; sayaçta karşılaştırılmaz."""
    _, iz = ortam_duz
    d = _liste(iz)
    r = {x["item_id"]: x for x in d["data"]}[56]
    assert r["son_alim_durum"] == "farkli_birim" and r["son_alima_gore_pct"] is None
    assert "karşılaştırılmaz · farklı birim" in r["son_alim_neden"]
    assert r["son_alim"]["olcu_birimi"] == "KG" and r["son_alim"]["kalem_id"] == 55
    assert r["son_alim_sapma_durumu"] is None
    assert d["basis"]["son_alim"]["sayac"]["karsilastirilamaz"] >= 1
    assert _icg(iz, 56)["status"] == "hesaplanamaz"


def test_y1_iki_anlam_tek_fonksiyon(ortam_duz):
    """Y1: sipariş listesi 'son alım' dönemden bağımsız (I54 → 2024 alımı I53, +%30); Fiyat ekranı ve Bulgular 2025
    seçiliyken önceki alım da 2025 içinde olmalı → I54 girmez. Dönem içi pahalı kümesi = gerçek son alımı seçili yılın
    içinde olan pahalı kalemler (bağımsız hesap). Süzgeçsiz görünümde iki anlam AYNI sayı."""
    admin, _ = ortam_duz
    s25 = _satirlar(admin, year=2025)
    assert s25[54]["son_alim"]["kalem_id"] == 53 and s25[54]["son_alim"]["tarih"] == "2024-12-20"
    assert s25[54]["son_alim_sapma_durumu"] == "sapan"                         # +%30: dönem süzgeci sınırlamaz
    pahali = {i for i, r in s25.items() if r["son_alim_sapma_durumu"] in ("yukari", "sapan")}
    donem_ici = {i for i in pahali if s25[i]["son_alim"]["tarih"].startswith("2025")}
    assert 54 in pahali and 54 not in donem_ici and len(donem_ici) >= 5
    f25 = admin.get("/api/analiz/fiyat", params={"year": 2025}).json()["onceki_alim"]
    b25 = next(x for x in admin.get("/api/bulgular/", params={"year": 2025}).json()["items"]
               if x["kural"] == "son-alim-pahali")
    assert f25["kalem"] == b25["sayi"] == len(donem_ici)
    assert f25["donem"] == 2025 and "seçili dönem (2025)" in f25["kural"] and "seçili dönem (2025)" in b25["tanim"]
    # süzgeçsiz: iki anlam aynı sayı (liste = kalem içgörüsü = Fiyat = Bulgular)
    s = _satirlar(admin)
    tum = {i for i, r in s.items() if r["son_alim_sapma_durumu"] in ("yukari", "sapan")}
    f = admin.get("/api/analiz/fiyat").json()["onceki_alim"]
    b = next(x for x in admin.get("/api/bulgular/").json()["items"] if x["kural"] == "son-alim-pahali")
    icg = {i for i in s if (o := _icg(admin, i))["status"] == "hesaplandi" and o["tone"] == "kotu"}
    assert f["kalem"] == b["sayi"] == len(tum) and icg == tum and 54 in tum
    assert f["donem"] is None and "dönem seçili değil" in f["kural"]
    assert "dönem seçili değil" in _icg(admin, 54)["basis"]["text"]


def test_fiyat_supheli_sayisi_sabit(ortam):
    """O4: Fiyat ekranının şüpheli sayısı tek başına sabitlenir (I12 15× belirsiz, I18 0,5 ↔ 12 = 24×, I19 11 ↔ 0,5 = 22×) ve karşılaştırılan =
    hesaplandi + şüpheli (şüpheliler karşılaştırılandan düşmez).
    KAPI Tur 7 kararı 1 (BEKLENTİ DEĞİŞTİ, gerekçe): 10× şüpheli alım önceki alım REFERANSI olmaz. I19'un (11) son önceki
    alımı I18 (0,5, grupta 10× şüpheli) artık atlanır; referans bir önceki temiz alım → I19 hesaplandi (eski: şüpheli, 22×).
    Şüpheli sayısı 3 → 2."""
    admin, _ = ortam
    s = _satirlar(admin)
    sup = {i for i, r in s.items() if r["son_alim_durum"] == "supheli"}
    f = admin.get("/api/analiz/fiyat").json()["onceki_alim"]
    assert sup == {12, 18} and f["suphe_disi"] == 2
    assert s[19]["son_alim_durum"] == "hesaplandi" and s[19]["son_alim"]["birim_fiyat"] != 0.5
    assert f["karsilastirilan"] == sum(r["son_alim_durum"] == "hesaplandi" for r in s.values()) + 2


def test_d1_bulgular_fiyat_tek_yuvarlama(ortam_duz):
    """D1: Bulgular TL toplamı = Fiyat TL toplamı = ham etkilerin toplamı BİR KEZ yuvarlanmış (I61 0,004 + I62 0,00416:
    kalem başına yuvarlanmış toplam 0,01 eksik kalır)."""
    admin, _ = ortam_duz
    s = _satirlar(admin)
    pahali = [r for r in s.values() if r["son_alim_sapma_durumu"] in ("yukari", "sapan")]
    kur = {r["item_id"]: 1.0 if r["currency"] == "TL" else (r["exchange_rate"] if (r["exchange_rate"] or 1) != 1 else None)
           for r in pahali}                                                     # metrikler.spend_sql kur kuralı
    etkiler = [(r["unit_price"] - r["son_alim"]["birim_fiyat"]) * r["quantity"] * kur[r["item_id"]] for r in pahali
               if kur[r["item_id"]] and r["quantity"]]           # miktarsız kalem (I39) TL etkisine girmez
    f = admin.get("/api/analiz/fiyat").json()["onceki_alim"]
    b = next(x for x in admin.get("/api/bulgular/").json()["items"] if x["kural"] == "son-alim-pahali")
    assert {61, 62} <= {r["item_id"] for r in pahali} and f["miktar_yok"] == 1
    assert f["kur_yok"] == sum(v is None for v in kur.values()) >= 1
    assert f["etki_try"] == b["tutar_try"] == round(sum(etkiler), 2)
    assert round(sum(round(e, 2) for e in etkiler), 2) != round(sum(etkiler), 2)   # tohum farkı gerçekten sınıyor


def test_cekmece_tutar_yok_sayilir(ortam_duz):
    """PO57: karşılaştırılan tek kalemin tutarı yok → ağırlıklı % 'veri yok' (null, 0 değil) + tutar_yok 1; TL etkisi
    (fark × miktar) yine hesaplanır (115 → 115: 0)."""
    _, iz = ortam_duz
    oz = iz.get("/api/orders/57").json()["son_alim_ozeti"]
    assert oz["agirlikli_pct"] is None and oz["sayac"]["tutar_yok"] == 1 and oz["sayac"]["karsilastirilan"] == 1
    assert oz["etki_try"] == 0.0 and oz["etki_kalem"] == 1
