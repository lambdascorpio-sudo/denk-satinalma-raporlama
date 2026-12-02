"""Tur 19A1 — ekran tablosu Excel'i (Risk, Uyum, Performans, Mali İşler). onay: "her ekranda görünen tablo,
ekrandaki sütunlarla iner". Her uç: satır sayısı = ekranın API'si (aynı fonksiyon) · başlıklar = ekrandaki sütunlar
(sırayla) · izleyici başka firmanın verisini görmez (B işaretleri dosyada yok, company_id=B → 403) · süzgeç (yıl/firma)
ekrandakiyle aynı ve Dayanak'ta yazılı · boş = "veri yok" (0 değil). Tohum: test_firma_yetki_detektor (A/B firmaları)."""
import io
from datetime import date

import openpyxl
import pytest
from fastapi.testclient import TestClient

from tests import excel_yardim as EY
from tests.test_firma_yetki_detektor import A, B, ISARETLER, _giris, _izleyici_ac, _seed

# Ekrandaki sütun başlıkları (web/src/pages/RiskPage.tsx, satinalma/yapisal.tsx, satinalma/gecikmisKalem.tsx,
# UyumPage.tsx, PerformansPage.tsx) — sözleşme: Excel ana sayfası bu sırayla başlar
RISK_BASLIK = {
    "tek": ["Ürün / hizmet", "Tek tedarikçi", "Maruz kalan harcama"],
    "gecikmis": ["Sipariş", "Tedarikçi", "Onay", "Açık gün", "Açık tutar"],
    "faturasiz": ["Tedarikçi", "Kalem", "Açık tutar"],
    "onay": ["Sipariş", "Tedarikçi", "Firma", "Tutar"],
    "gecikmis_kalem": ["Sipariş", "Tedarikçi", "Kalem", "Termin", "Gecikme", "Tutar (TL)", "Teslim durumu", "Firma"],
    "yogunlasma": ["Kategori", "Firma", "HHI", "Baskın tedarikçi", "Payı", "Tedarikçi", "Harcama"],
    "dovizli_taahhut": ["Para birimi", "Tutar (kendi para biriminde)", "TL karşılığı", "Kur yok", "Sipariş"],
    "kilit_kisi": ["Firma · kategori", "Rol", "Pay", "Sipariş", "Kişi"],
    "oynak_tek_kaynak": ["Ürün", "Tek tedarikçi", "Oynaklık", "Alım"],
}
KARNE_BASLIK = ["Tedarikçi", "Tam teslim", "Fatura", "Fiyat istikrarı", "Hız", "Eğilim", "Toplam", "6 ay OTIF",
                "Önceki", "Kalem"]


def _ek_tohum(db_path):
    """Gecikmiş (eski, teslim edilmemiş) birer sipariş: A'nın ve B'nin (B tedarikçisi işaretli) — süzgeç/yetki ölçülsün."""
    import sqlite3
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, source)
        VALUES (5, 'A-ESKI-5', {A}, 1, '2024-06-01', 'TRY', 1.0, 'SA'), (6, 'B-ESKI-6', {B}, 3, '2024-06-01', 'TRY', 1.0, 'SA');
        INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax,
            delivery_status, invoice_status, received_qty) VALUES
            (5, 1, 3, 'AD', 100, 300, 354, 'Hiç', 'Hiç', 0), (6, 3, 1, 'AD', 777777.77, 777777.77, 777777.77, 'Hiç', 'Hiç', 0);
    """)
    c.commit()
    c.close()


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    _ek_tohum(db_path)
    _izleyici_ac(admin_client, "izle_a", [A])
    from app.main import app
    iz = TestClient(app)
    _giris(iz, "izle_a", "Gecici-1234", "Izleyici-A-2026")
    return admin_client, iz


def _wb(r):
    assert r.status_code == 200, r.text
    return openpyxl.load_workbook(io.BytesIO(r.content))


def _veri(wb, sayfa=None):
    ws = EY.veri_sayfasi(wb, sayfa)
    return _tam(wb, list(EY.basliklar(ws))), EY.veri_satirlari(ws)


def _tam(wb, basliklar):
    """Tur 63-K B3: liste Excel'i KISA başlık yazar; tam başlık "Açıklamalar" sayfasında (kısa → tam ad)."""
    ac = {r[0]: r[1] for r in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True)}         if "Açıklamalar" in wb.sheetnames else {}
    return [ac.get(h, h) for h in basliklar]


def _dayanak(wb):
    return {str(k): v for k, v, *_ in wb["Dayanak"].iter_rows(values_only=True)}


def _dayanak_notlari(wb):
    return [str(v) for k, v, *_ in wb["Dayanak"].iter_rows(values_only=True) if k == "Not"]


def _metin(wb):
    return " ".join(str(v) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for v in row if v is not None)


def _risk_api(c, sekme, q):
    """Ekranın kullandığı uç (RiskPage.tsx) — satırlar ve toplam."""
    if sekme in ("tek", "gecikmis", "faturasiz"):
        d = c.get("/api/analytics/risk", params={**q, "limit": 500}).json()
        k = {"tek": "single_source_products", "gecikmis": "old_pending_orders", "faturasiz": "late_invoice_suppliers"}[sekme]
        assert d["totals"][k]["count"] == len(d[k])          # tohum küçük: tek sayfa = tablonun tamamı
        return d[k]
    if sekme == "onay":
        return c.get("/api/analytics/uyum", params=q).json()["onaysiz"]["rows"]
    if sekme == "gecikmis_kalem":
        return c.get("/api/analiz/gecikmis-kalem", params={**q, "limit": 500}).json()["satirlar"]
    t = c.get("/api/analiz/risk-turleri", params=q).json()["turler"][sekme]
    return t["para_birimleri"] if sekme == "dovizli_taahhut" else t["satirlar"]


@pytest.mark.parametrize("sekme", list(RISK_BASLIK))
def test_risk_sekme_satir_baslik_ve_suzgec(ortam, sekme):
    admin, iz = ortam
    for c in (admin, iz):
        for q in ({}, {"year": 2025}, {"year": 2024}, {"company_id": A}):
            r = c.get("/api/export/risk.xlsx", params={"sekme": sekme, **q})
            wb = _wb(r)
            baslik, satir = _veri(wb)
            assert baslik == RISK_BASLIK[sekme], (sekme, baslik)
            assert len(satir) == len(_risk_api(c, sekme, q)), (sekme, q)
            d = _dayanak(wb)
            assert d["Satır sayısı"] == len(satir)
            if "year" in q:
                assert d["Filtre: yıl"] == q["year"]
            EY.bos_hucre_denetle(wb, EY.veri_sayfasi(wb))     # boş hücre yalnız Dayanak'ta sayılıysa
    assert f"risk-{sekme}-{date.today().isoformat()}.xlsx" in r.headers["content-disposition"]


def test_risk_satir_degerleri_ekranla_ayni(ortam):
    admin, _ = ortam
    api = _risk_api(admin, "gecikmis", {})
    assert api, "tohumda gecikmiş sipariş yok — karşılaştırma kör"
    _, satir = _veri(_wb(admin.get("/api/export/risk.xlsx", params={"sekme": "gecikmis"})))
    beklenen = sorted(api, key=lambda o: (o["total_spend"] is None, -(o["total_spend"] or 0)))
    assert [s[0] for s in satir] == [o["order_no"] for o in beklenen]
    assert [s[4] for s in satir] == [o["total_spend"] for o in beklenen]       # aynı sayı, kopya hesap yok
    api = _risk_api(admin, "faturasiz", {})
    _, satir = _veri(_wb(admin.get("/api/export/risk.xlsx", params={"sekme": "faturasiz"})))
    assert [(s[0], s[1], s[2]) for s in satir] == [(x["supplier_name"], x["count"], x["total_amount"]) for x in api]


def test_risk_suzgec_daraltir_ve_kilitli_sekme_400(ortam):
    admin, _ = ortam
    hepsi = _veri(_wb(admin.get("/api/export/risk.xlsx", params={"sekme": "gecikmis"})))[1]
    a = _veri(_wb(admin.get("/api/export/risk.xlsx", params={"sekme": "gecikmis", "company_id": A})))[1]
    assert 0 < len(a) < len(hepsi), "firma süzgeci tabloyu daraltmalı (B siparişi düşer)"
    assert admin.get("/api/export/risk.xlsx", params={"sekme": "kilitli"}).status_code == 400
    assert admin.get("/api/export/risk.xlsx", params={"sekme": "yok"}).status_code == 400


@pytest.mark.parametrize("uc,params", [("/api/export/risk.xlsx", {"sekme": s}) for s in RISK_BASLIK]
                         + [("/api/export/uyum.xlsx", {}), ("/api/export/performans.xlsx", {"year": 2025, "onceki": 1}),
                            ("/api/export/mali-isler.xlsx", {})])
def test_izleyici_baska_firmanin_verisini_gormez(ortam, uc, params):
    admin, iz = ortam
    metin = _metin(_wb(iz.get(uc, params=params)))
    assert not [i for i in ISARETLER if i in metin], "B verisi Excel'e sızdı"
    assert iz.get(uc, params={**params, "company_id": B}).status_code == 403
    assert admin.get(uc, params=params).status_code == 200


def test_uyum_ana_tablo_ve_kart_sayfalari(ortam):
    admin, iz = ortam
    for c in (admin, iz):
        u = c.get("/api/analytics/uyum").json()
        wb = _wb(c.get("/api/export/uyum.xlsx"))
        assert wb.sheetnames == ["Onay kaydı boş", "Yer tutucu onay", "Teklifsiz bantlar", "Bölünmüş sipariş",
                                 "Onay hızı", "Talep eden", "Dayanak", "Açıklamalar"]     # Tur 65-A: kısa başlık sözlüğü
        baslik, satir = _veri(wb)
        assert baslik == ["Sipariş", "Tedarikçi", "Firma", "Mn TRY"]
        assert len(satir) == len(u["onaysiz"]["rows"])
        assert len(_veri(wb, "Yer tutucu onay")[1]) == len(u["yer_tutucu"]["rows"])
        assert len(_veri(wb, "Onay hızı")[1]) == len(u["onay_hizi"]["rows"])
        assert len(_veri(wb, "Talep eden")[1]) == len(u["talep_eden"]["rows"])
        bant = u["bantlar"]
        beklenen = 0 if bant.get("status") == "kilitli" else len(bant["rows"]) + (1 if bant.get("toplam") else 0)
        assert len(_veri(wb, "Teklifsiz bantlar")[1]) == beklenen


def test_performans_karne_kapsam_sira_ve_onceki(ortam):
    admin, iz = ortam
    for c in (admin, iz):
        api = c.get("/api/analytics/supplier-scorecard", params={"year": 2025}).json()
        wb = _wb(c.get("/api/export/performans.xlsx", params={"year": 2025}))
        assert wb.sheetnames == ["Tedarikçi karnesi", "Firmaya göre tam teslim", "Teslim süresi dağılımı",
                                 "Sipariş süreleri", "Dayanak", "Açıklamalar"]        # T24A · Tur 65-A
        baslik, satir = _veri(wb)
        assert baslik == KARNE_BASLIK
        assert len(satir) == len(api)
        assert {s[9] for s in satir} == {x["total_items"] for x in api}
        assert all(s[8] is None for s in satir), "ekran Önceki'yi göstermiyorsa Excel de karşılaştırmaz (0 yazılmaz)"
        assert EY.bos_hucre_nedenleri(wb, "Tedarikçi karnesi", "Önceki").get("—", 0) == len(satir)   # neden Dayanak'ta
        esik = _veri(_wb(c.get("/api/export/performans.xlsx", params={"year": 2025, "min_kalem": 10 ** 6})))[1]
        assert esik == [], "≥N kalem kapsamı ekrandaki gibi süzer"
        lt = c.get("/api/analytics/lead-time", params={"year": 2025}).json()
        assert len(_veri(wb, "Teslim süresi dağılımı")[1]) == len(lt["histogram"]["order_to_stock"])
    otif = [s[1] for s in _veri(_wb(admin.get("/api/export/performans.xlsx")))[1]]
    sayi = [v for v in otif if isinstance(v, (int, float))]
    assert sayi == sorted(sayi) and otif[:len(sayi)] == sayi, "Tam teslim artan, veri yok sonda (ekran sırası)"
    wo = _wb(admin.get("/api/export/performans.xlsx", params={"year": 2026, "onceki": 1}))
    assert all(s[8] != "—" for s in _veri(wo)[1])
    assert "—" not in EY.bos_hucre_nedenleri(wo, "Tedarikçi karnesi", "Önceki"), "karşılaştırma açıkken '—' nedeni olmaz"


def test_mali_isler_kart_sayfalari_ve_kur_notu(ortam):
    admin, iz = ortam
    for c in (admin, iz):
        n = c.get("/api/analiz/nakit").json()
        wb = _wb(c.get("/api/export/mali-isler.xlsx"))
        assert wb.sheetnames == ["Peşin ve kart", "Vade dağılımı", "Döviz payı", "Yaşlandırma",
                                 "Faturalandı teslim yok", "Dayanak"]
        baslik, satir = _veri(wb)
        assert baslik == ["Firma", "Peşin", "Kart", "Harcama (TRY)"]
        pk = n["pesin_kart"]
        assert len(satir) == len(pk["satirlar"]) + (1 if pk.get("diger") else 0)
        assert len(_veri(wb, "Döviz payı")[1]) == len(n["doviz"]["satirlar"])
        assert any("kur çevrimli" in x for x in _dayanak_notlari(wb))
        assert any("veri yok" in x for x in _dayanak_notlari(wb))


def test_kur_yok_notu_ve_bos_hucre(admin_client, db_path):
    """Döviz + kur yok kalem: TL toplamına girmez, Dayanak'ta sayısı yazılır; boş tutar hücresi 'veri yok'/'kur yok'."""
    import sqlite3
    _seed(db_path)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET currency='EUR', exchange_rate=NULL WHERE id=2")
    c.commit()
    c.close()
    wb = _wb(admin_client.get("/api/export/mali-isler.xlsx"))
    assert any("kur yok" in x for x in _dayanak_notlari(wb)), _dayanak_notlari(wb)
    _, satir = _veri(wb, "Döviz payı")
    eur = [s for s in satir if s[0] == "EUR"]
    assert eur and eur[0][2] == "kur yok, hariç"


def test_her_ekran_excel_ucu_bu_dosyada_sinanir():
    """Kayıttaki (export.EKRAN_EXCEL_UCLARI) her uç burada satır/başlık/yetki testi alır; 19A2 ucu eklenip testi
    yazılmazsa KIRMIZI (test_m1b_api.test_her_excel_ucu_eslenmis bu kayda güvenir)."""
    from app.routers.export import EKRAN_EXCEL_UCLARI
    sinanan = {"/api/export/risk.xlsx", "/api/export/uyum.xlsx", "/api/export/performans.xlsx",
               "/api/export/mali-isler.xlsx"}
    from tests.test_t19a2_ekran_excel import T19A2_UCLARI   # 19A2 uçları kendi dosyasında sınanır
    from tests.test_t52b_ozet_excel import T52B_UCLARI     # Tur 52b P2: Özet panosu kendi dosyasında
    from tests.test_t60a_pano_excel import T60A_UCLARI     # Tur 60-A: Nakliye · Veri kapsamı · Yönetici panoları
    from tests.test_t60a_pano_excel import T60A2_UCLARI    # Tur 60-A2: Yönetici › Pazarlık kartı · Kategori paneli
    assert set(EKRAN_EXCEL_UCLARI) == sinanan | T19A2_UCLARI | T52B_UCLARI | T60A_UCLARI | T60A2_UCLARI
    assert set(EKRAN_EXCEL_UCLARI["/api/export/risk.xlsx"]) == set(RISK_BASLIK)


# ── Tur 19D (denetim T2): formül enjeksiyonu — zehirli hücre formül olarak yazılmaz ──────────────────────────────

ZEHIR_ONEK = ("=", "+", "-", "@")


def _zehirle(db_path):
    """Kullanıcı verisine formül gibi başlayan değerler (=, +, -, @): tedarikçi, ürün, firma, sipariş no, talep eden."""
    import sqlite3
    c = sqlite3.connect(db_path)
    c.execute("UPDATE suppliers SET name='=HYPERLINK(\"http://x\",\"t\")' || id")
    c.execute("UPDATE products SET name='+CMD|' || id")
    c.execute("UPDATE companies SET name='@SUM(1)' || id")
    c.execute("UPDATE purchase_orders SET order_no='-2+3' || id, requestor='=1+1', approval_info='=onay'")
    c.commit()
    c.close()


def zehir_denetle(r, beklenen):
    """Dosyada formül hücresi / korumasız (formül önekiyle başlayan) metin yok; zehir dosyaya GERÇEKTEN ulaştı
    (`beklenen` parçaları metinde, korumalı biçimde) — boşa koşan test olmasın."""
    wb = _wb(r)
    kotu = [f"{ws.title}!{c.coordinate}={c.value!r}" for ws in wb.worksheets for row in ws.iter_rows() for c in row
            if c.value is not None and (c.data_type == "f" or (isinstance(c.value, str) and c.value.startswith(ZEHIR_ONEK)))]
    assert kotu == [], kotu[:10]
    metin = _metin(wb)
    assert [z for z in beklenen if z not in metin] == [], "zehir dosyaya ulaşmadı — test boşa koşuyor"


@pytest.mark.parametrize("sekme,beklenen", [("gecikmis", ("HYPERLINK", "-2+3")), ("tek", ("+CMD|", "HYPERLINK"))])
def test_risk_excel_zehirli_hucre_formul_olarak_yazilmaz(ortam, db_path, sekme, beklenen):
    admin, _ = ortam
    _zehirle(db_path)
    zehir_denetle(admin.get("/api/export/risk.xlsx", params={"sekme": sekme}), beklenen)
