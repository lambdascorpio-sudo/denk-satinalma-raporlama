"""Raporlama doğruluk + yetki düzeltmeleri (denetim RAPOR-DUZELTME: B1–B5, Ş1, Ş3–Ş6, teklif = ekran, ekran kapısı).

Her test bir KAPI maddesinin kırmızı-önce sınamasıdır:
  B1  harcama n'i iptal kalemi saymaz (rapor = Keşfet kırılımı)
  B2  sipariş/kalem tabanında tamamı iptal sipariş / iptal kalem satır olarak listelenmez (satır = sayaç)
  B3  Excel "Satır sayısı" Toplam ve ara toplam satırlarını saymaz · B5 aynı başlıklı iki sütun yok
  B4  süzgeç özeti firma KİMLİĞİ değil firma kodu/adı (çip metni) ve kimlik alanı adı
  T   teklif tabanı TL'si teklifin KENDİ kuruyla (T30A) — sipariş çekmecesi teklif karşılaştırmasıyla aynı sayı
  E   ekran kapısı: taban → ekran; kapalı taban katalogda yok, istek 403 ekran_kapali, kayıtlı rapor açılmaz
  K   kişi boyutu (satınalmacı) yalnız ekip.kisi ile; değer purchase_orders.buyer sütunundan
  Ş4/Ş5 tutar_bos / doviz_kalem iptali saymaz · Ş6 yetki dışı süzgeç değeri açık uyarı
Veriler uydurma; firma/tedarikçi/kişi adları gerçek değildir."""
import io
import json
import sqlite3

import openpyxl
import pytest

from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil


def _run(c, tanim=None, **kw):
    params = dict(kw)
    if tanim is not None:
        params["tanim"] = json.dumps(tanim)
    return c.get("/api/raporlar/calistir", params=params)


def _excel(c, tanim):
    r = c.get("/api/raporlar/excel", params={"tanim": json.dumps(tanim)})
    assert r.status_code == 200, r.text
    return openpyxl.load_workbook(io.BytesIO(r.content))


def _dayanak(wb) -> dict:
    out = {}
    for k, v in wb["Dayanak"].iter_rows(values_only=True):
        out.setdefault(k, []).append(v)
    return out


# ── Tohum: 2 firma; S-1 bir iptal + iki geçerli kalem, S-2 TAMAMI iptal, S-3 dövizli (iptal dövizli kalem dahil) ──

@pytest.fixture
def iptalli(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'K1', 'Firma Bir'), (2, 'K2', 'Firma Iki');
        INSERT INTO suppliers(id, name, supplier_code) VALUES (1, 'Ted Bir', 'T1'), (2, 'Ted Iki', 'T2');
        INSERT INTO products(id, code, name) VALUES (1, 'U1', 'Urun Bir'), (2, 'U2', 'Urun Iki');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate,
                                    order_type, buyer) VALUES
            (1, 'S-1', 1, 1, '2025-01-10', 'TRY', 1.0, 'PO001', 'Alici Bir'),
            (2, 'S-2', 1, 2, '2025-02-10', 'TRY', 1.0, 'PO001', 'Alici Iki'),
            (3, 'S-3', 2, 1, '2025-03-15', 'EUR', 30.0, 'PO002', 'Alici Bir');
        INSERT INTO order_items(order_id, product_id, quantity, amount_excl_tax, delivery_status, line_status) VALUES
            (1, 1, 1, 100, 'OK', NULL), (1, 2, 1, 50, 'OK', 'acik'), (1, 2, 1, NULL, NULL, 'iptal'),
            (2, 1, 1, 70, NULL, 'iptal'), (2, 2, 1, 30, NULL, 'iptal'),
            (3, 1, 1, 10, 'OK', NULL), (3, 2, 1, 20, NULL, 'iptal');
    """)
    c.commit()
    c.close()
    return admin_client


# geçerli (iptal dışı) kalem: S-1 2 + S-3 1 = 3 · sipariş: S-1, S-3 = 2 · iptal kalem 4, tamamı iptal sipariş 1


def test_b1_harcama_n_iptal_saymaz_ve_kesfet_ayni(iptalli):
    b = _run(iptalli, {"taban": "firma", "olculer": ["harcama", "kalem_sayisi"]}).json()
    assert b["dayanak"]["kalem"] == 3
    assert b["toplam"]["n"]["harcama"] == 3                       # eskiden 7 (iptal kalemler COUNT(spend)'e giriyordu)
    assert b["toplam"]["degerler"]["harcama"] == pytest.approx(100 + 50 + 10 * 30)
    satir = {s["hucreler"]["firma"]: s["n"]["harcama"] for s in b["satirlar"]}
    assert satir == {"Firma Bir": 2, "Firma Iki": 1}
    # Keşfet (serbest kırılım) aynı ölçü sözlüğü: satır n'leri rapor satır n'lerine eşit
    k = iptalli.get("/api/analytics/breakdown", params={"dim": "firma", "measure": "harcama"}).json()
    assert sorted(r["n"] for r in k["rows"]) == sorted(satir.values())
    assert k["total"] == pytest.approx(b["toplam"]["degerler"]["harcama"])
    # karşılaştırma: dönem başına n = kalem
    kk = _run(iptalli, {"taban": "firma", "karsilastirma": {"c1": {"bas": "2025-01-01", "bit": "2025-02-28"},
                                                             "c2": {"bas": "2025-03-01", "bit": "2025-03-31"}}}).json()
    t = kk["karsilastirma"]["toplam"]
    assert (t["n_c1"], t["kalem_c1"], t["n_c2"], t["kalem_c2"]) == (2, 2, 1, 1)


def test_b2_siparis_ve_kalem_tabaninda_iptal_satir_yok(iptalli):
    s = _run(iptalli, {"taban": "siparis", "olculer": ["harcama"]}).json()
    assert [x["hucreler"]["siparis_no"] for x in s["satirlar"]] == ["S-3", "S-1"]   # S-2 (tamamı iptal) yok
    assert s["dayanak"]["satir"] == s["dayanak"]["siparis"] == 2
    k = _run(iptalli, {"taban": "kalem", "olculer": ["harcama"]}).json()
    assert k["dayanak"]["satir"] == k["dayanak"]["kalem"] == len(k["satirlar"]) == 3
    assert all(x["kalem"] == 1 for x in k["satirlar"])
    # gruplu: grup satır sayısı da iptal satırı saymaz; yalnız iptal satırlı grup listelenmez
    g = _run(iptalli, {"taban": "siparis", "gruplar": ["tedarikci"], "olculer": ["harcama"]}).json()
    gruplar = {x["etiket"]: x["satir"] for x in g["satirlar"] if x["tur"] == "grup"}
    assert gruplar == {"Ted Bir": 2}                                 # Ted Iki yalnız tamamı iptal S-2'de
    assert sum(1 for x in g["satirlar"] if x["tur"] == "satir") == g["dayanak"]["satir"] == 2
    # Ç1/Ç2: taban anahtarlı karşılaştırmada iptal sipariş satırı yok
    kk = _run(iptalli, {"taban": "siparis", "karsilastirma": {"c1": {"bas": "2025-01-01", "bit": "2025-02-28"},
                                                               "c2": {"bas": "2025-03-01", "bit": "2025-03-31"}}}).json()
    assert {x["etiket"] for x in kk["karsilastirma"]["satirlar"]} == {"S-1", "S-3"}


def test_b3_b5_excel_satir_sayisi_ve_tekil_basliklar(iptalli):
    wb = _excel(iptalli, {"taban": "siparis", "gruplar": ["firma"], "olculer": ["harcama", "kalem_sayisi"]})
    d = _dayanak(wb)
    assert d["Satır sayısı"] == [2]                                  # 2 sipariş; 2 ara toplam + Toplam SAYILMAZ
    basliklar = next(wb["Rapor"].iter_rows(values_only=True))
    assert len(basliklar) == len(set(basliklar)), basliklar
    assert "Kayıt sayısı" in basliklar and "Kalem sayısı" in basliklar      # T63-E EK-2: "(n)" Açıklamalar'da


def test_b4_suzgec_ozeti_firma_kodu_adi_ve_kimlik_alani_adi(iptalli):
    b = _run(iptalli, {"taban": "firma", "suzgec": {"firma": 1, "f": ["tedarikci:1"]}}).json()
    oz = b["dayanak"]["suzgec"]
    assert oz["firma"] == "K1 — Firma Bir"                          # web FilterBar.parseCompanies çip metni
    assert oz["süzgeç: Tedarikçi"] == "Ted Bir"
    d = _dayanak(_excel(iptalli, {"taban": "firma", "suzgec": {"firma": 1}}))
    assert d["Filtre: firma"] == ["K1 — Firma Bir"]


def test_s4_s5_tutar_bos_ve_doviz_kalem_iptali_saymaz(iptalli):
    b = _run(iptalli, {"taban": "kalem"}).json()["dayanak"]
    assert b["tutar_bos"] == 0                                       # tek boş tutarlı kalem iptal
    assert b["doviz_kalem"] == 1                                     # EUR: 1 geçerli + 1 iptal
    pb = {p["para_birimi"]: p for p in _run(iptalli, {"taban": "kalem"}).json()["para_birimleri"]}
    assert pb["TL"]["tutar_bos"] == 0


# ── Teklif tabanı = ekran (teklif kuru T30A) ──────────────────────────────────────────────────────────────────

@pytest.fixture
def teklifli(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'K1', 'Firma Bir');
        INSERT INTO suppliers(id, name, supplier_code) VALUES (1, 'Ted Bir', 'T1'), (2, 'Ted Iki', 'T2'),
                                                              (3, 'Ted Uc', 'T3');
        INSERT INTO products(id, code, name) VALUES (1, 'U1', 'Urun Bir');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate,
                                    internal_req_no, internal_req_key)
            VALUES (1, 'S-1', 1, 2, '2025-01-10', 'USD', 40.0, 'T-1', 'T-1');
        INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status)
            VALUES (1, 1, 10, 12, 120, 'OK');
        INSERT INTO quotes(id, internal_req_no, internal_req_key, supplier_id, company_id, product_id, price, quantity,
                           currency, exchange_rate, quote_date) VALUES
            (1, 'T-1', 'T-1', 1, 1, 1, 400, 10, 'TRY', NULL, '2025-01-05'),
            (2, 'T-1', 'T-1', 2, 1, 1, 12, 10, 'EUR', 35.0, '2025-01-05'),
            (3, 'T-1', 'T-1', 3, 1, 1, 11, 10, 'USD', NULL, '2025-01-05');
    """)
    c.commit()
    c.close()
    return admin_client


def test_teklif_tabani_tl_teklif_kuruyla_ekranla_ayni(teklifli):
    b = _run(teklifli, {"taban": "teklif", "gruplar": ["tedarikci"], "olculer": ["teklif_tutari"]}).json()
    rapor = {x["etiket"]: x["degerler"]["teklif_tutari"] for x in b["satirlar"] if x["tur"] == "grup"}
    # Kur önceliği ekranla TEK tanım (M.teklif_tl_kuru, Tur 91-D): kıyas günü teklifin bağlı siparişinin (S-1) tarihi.
    # TRY 400×10 · EUR: firmada EUR sipariş yok → teklifin kendi kuru 35 (teklif tarihindeki kur; siparişin USD kuru 40
    # EUR'a KULLANILMAZ) → 12×10×35 = 4200 · USD: S-1 günü aynı firmanın USD sipariş kuru 40 → 11×10×40 = 4400.
    assert rapor == {"Ted Bir": pytest.approx(4000), "Ted Iki": pytest.approx(4200), "Ted Uc": pytest.approx(4400)}
    assert b["dayanak"]["kur_yok"] == 0
    # ekran: sipariş çekmecesi › Teklifler › karşılaştırma (teklif_karsilastirma, T30A) — sütun TL toplamı
    e = teklifli.get("/api/orders/1/teklif-karsilastirma").json()
    ekran = {s["tedarikci"]: s["toplam_tl"] for s in e["sutunlar"]}
    assert ekran == rapor
    # Teklifler ekranı özeti ile teklif sayısı
    assert b["dayanak"]["teklif"] == 3


def test_teklif_tabani_kopya_kur_ve_bag_sql_yok():
    from app.services import rapor_motoru as R
    assert not hasattr(R, "_Q_KUR_JOIN")
    assert "purchase_orders" not in R._Q_FROM


# ── Ekran kapısı: taban → ekran ─────────────────────────────────────────────────────────────────────────────

def _kul(admin, ad, ekranlar, kurallar=()):
    # Tur 50-C: oluşturucunun serbest tanım çalıştırması "Rapor kurabilir" ister — bu testler taban → ekran kapısını sınar
    pid = _profil(admin, f"P {ad}", None, kurallar=kurallar, ekranlar=list(ekranlar) + ["rapor.kur"])
    _kullanici(admin, ad, pid)
    return _istemci(ad)


def _kapali(r, ekran):
    return r.status_code == 403 and r.json().get("ekran_kapali") is True and r.json()["gereken_ekranlar"] == [ekran]


def test_ekran_kapisi_katalog_ve_istek(iptalli):
    c = _kul(iptalli, "u_sip", ["raporlar", "siparisler", "export.excel"])
    k = c.get("/api/raporlar/katalog").json()
    assert [t["key"] for t in k["tabanlar"]] == ["kalem", "siparis", "talep"]   # Tur 41: talep = Siparişler ekranı
    assert k["teklif"] is None
    assert _run(c, {"taban": "siparis"}).status_code == 200
    for taban, ekran in (("urun", "urunler"), ("tedarikci", "tedarikciler"), ("firma", "ozet"),
                         ("teklif", "teklifler")):
        assert _kapali(_run(c, {"taban": taban}), ekran), taban
        r = c.get("/api/raporlar/excel", params={"tanim": json.dumps({"taban": taban})})
        assert _kapali(r, ekran), taban
        r = c.post("/api/raporlar", json={"name": f"x {taban}", "tanim": {"taban": taban}})
        assert _kapali(r, ekran), taban
    # yalnız Raporlar açık: hiç taban yok, tanımsız çalıştırma (varsayılan firma) da kapı yanıtı
    y = _kul(iptalli, "u_rap", ["raporlar"])
    assert y.get("/api/raporlar/katalog").json()["tabanlar"] == []
    assert _kapali(_run(y), "ozet")


def test_ekran_kapisi_paylasilan_rapor_okuyanda_acilmaz(iptalli):
    r = iptalli.post("/api/raporlar", json={"name": "Teklif paylasim", "tanim": {"taban": "teklif"}, "shared": True})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    c = _kul(iptalli, "u_sip2", ["raporlar", "siparisler"])
    satir = next(x for x in c.get("/api/raporlar").json() if x["id"] == rid)
    assert satir["tanim"] is None
    assert any("Teklifler" in u and "açık değil" in u for u in satir["warnings"]), satir["warnings"]
    assert _kapali(_run(c, rapor_id=rid), "teklifler")


# ── Kişi boyutu: ekip.kisi + buyer sütunu ──────────────────────────────────────────────────────────────────────

SATINALMACI = "alan:satinalmaci"


def test_kisi_boyutu_ekip_kisi_yoksa_katalogda_yok_istekte_403(iptalli):
    c = _kul(iptalli, "u_kisisiz", ["raporlar", "ozet", "ekip"])
    k = c.get("/api/raporlar/katalog").json()
    assert SATINALMACI not in {d["dim"] for d in k["boyutlar"]}
    r = _run(c, {"taban": "firma", "gruplar": [SATINALMACI]})
    assert r.status_code == 403 and "Kişi bazlı" in r.json()["detail"]
    r = _run(c, {"taban": "firma", "pivot": {"satir": "firma", "sutun": SATINALMACI}})
    assert r.status_code == 403
    # paylaşılan raporda kişi boyutu okuyanın yetkisiyle ayıklanır
    s = iptalli.post("/api/raporlar", json={"name": "Kisi paylasim", "shared": True,
                                            "tanim": {"taban": "firma", "gruplar": [SATINALMACI]}})
    assert s.status_code == 200, s.text
    satir = next(x for x in c.get("/api/raporlar").json() if x["id"] == s.json()["id"])
    assert satir["tanim"]["gruplar"] == [] and satir["dropped"] == 1


def test_kisi_boyutu_ekip_kisi_ile_buyer_sutunundan(iptalli):
    c = _kul(iptalli, "u_kisili", ["raporlar", "ozet", "ekip", "ekip.kisi", "kisi.satinalmaci_adi"])   # 53-P5: ad açık
    k = c.get("/api/raporlar/katalog").json()
    assert SATINALMACI in {d["dim"] for d in k["boyutlar"]}
    c = _kul(iptalli, "u_kisili2", ["raporlar", "siparisler", "ekip", "ekip.kisi", "kisi.satinalmaci_adi"])
    b = _run(c, {"taban": "siparis", "gruplar": [SATINALMACI], "olculer": ["kalem_sayisi"]}).json()
    gruplar = {x["etiket"]: x["degerler"]["kalem_sayisi"] for x in b["satirlar"] if x["tur"] == "grup"}
    assert gruplar == {"Alici Bir": 3}                               # buyer sütunu; "(boş)" değil; S-2 tamamı iptal


# ── Ş6: yetki dışı süzgeç değeri ──────────────────────────────────────────────────────────────────────────────

def test_s6_yetki_disi_suzgec_acik_uyari(iptalli):
    c = _kul(iptalli, "u_tip", ["raporlar", "ozet", "export.excel"],
             kurallar=[{"field": "evrak_tipi", "values": ["PO002"]}])
    b = _run(c, {"taban": "firma", "suzgec": {"f": ["evrak_tipi:PO001"]}}).json()
    assert b["dayanak"]["kalem"] == 0
    assert any("veri yetkinizin dışında" in u for u in b["uyarilar"]), b["uyarilar"]
    d = _dayanak(_excel(c, {"taban": "firma", "suzgec": {"f": ["evrak_tipi:PO001"]}}))
    assert any("veri yetkinizin dışında" in str(n) for n in d["Not"])
    ok = _run(c, {"taban": "firma", "suzgec": {"f": ["evrak_tipi:PO002"]}}).json()
    assert not any("veri yetkinizin dışında" in u for u in ok["uyarilar"])


# ── Madde 8: n ve teslim/tutarsız tarih sayaçları Excel dayanak notunda ─────────────────────────────────────────

def test_n_ve_teslim_sayaclari_excel_notunda(iptalli):
    d = _dayanak(_excel(iptalli, {"taban": "firma", "olculer": ["harcama", "teslim_suresi"]}))
    notlar = " ".join(str(n) for n in d["Not"])
    assert "Harcama (TRY, kur çevrimli) 3 kayıttan" in notlar
    assert "teslim tarihi yok" in notlar and "tutarsız tarih" in notlar
