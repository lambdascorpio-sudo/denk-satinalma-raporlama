"""Tur 52b P2 — Özet panosu Excel'i (Mesaj 40: "Pano Excel = her kart ayrı sayfa").
Sözleşme: sayfa = ekrandaki kart (Göstergeler · Paranın yolu · Risk defteri · Aylık harcama) · satırlar ekranın uçlarıyla
aynı (aynı fonksiyon) · boş = hücre boş, sayısı Dayanak'ta (0 değil) · YETKİ YÜZEYİ: ekran `ozet` VE `export.excel` (ESLEME), izleyici
başka firmanın verisini görmez (B işaretleri dosyada yok, company_id=B → 403). Tohum: test_firma_yetki_detektor."""
import io
from datetime import date

import openpyxl
import pytest
from fastapi.testclient import TestClient

from tests import excel_yardim as EY
from tests.test_firma_yetki_detektor import A, B, ISARETLER, _giris, _izleyici_ac, _seed

T52B_UCLARI = {"/api/export/ozet.xlsx"}
EK_SAYFALAR = ["Kontrol altındaki harcama", "Teslim", "Açık taahhüt", "Ortalama teklife göre fark", "Fiyat enflasyonu",
               "Döviz maruziyeti", "Kilitli göstergeler"]       # B3: ekrandaki OzetEkBolumu ızgarası, ekran sırasıyla
VERI_SAYFALARI = ["Göstergeler", "Paranın yolu", "Risk defteri", "Aylık harcama"] + EK_SAYFALAR
SAYFALAR = VERI_SAYFALARI + ["Dayanak"]


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    _izleyici_ac(admin_client, "izle_a", [A])
    from app.main import app
    iz = TestClient(app)
    _giris(iz, "izle_a", "Gecici-1234", "Izleyici-A-2026")
    return admin_client, iz


def _wb(r):
    assert r.status_code == 200, r.text
    return openpyxl.load_workbook(io.BytesIO(r.content))


def _veri(wb, sayfa):
    ws = wb[sayfa]
    return list(EY.basliklar(ws)), EY.veri_satirlari(ws)


def _metin(wb):
    return " ".join(str(v) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for v in row if v is not None)


def test_her_kart_ayri_sayfa_ve_dosya_adi(ortam):
    admin, iz = ortam
    for c in (admin, iz):
        r = c.get("/api/export/ozet.xlsx")
        assert _wb(r).sheetnames == SAYFALAR
    assert f"ozet-{date.today().isoformat()}.xlsx" in r.headers["content-disposition"]


@pytest.mark.parametrize("q", [{}, {"year": 2025}, {"company_id": A}])
def test_satirlar_ekran_uclariyla_ayni(ortam, q):
    admin, iz = ortam
    for c in (admin, iz):
        wb = _wb(c.get("/api/export/ozet.xlsx", params=q))
        k = c.get("/api/analytics/kpis", params=q).json()
        _, g = _veri(wb, "Göstergeler")
        deger = {s[0]: s[1] for s in g}
        assert deger["Harcama"] == k["total_spend"]
        assert deger["Sipariş"] == k["order_count"]
        assert deger["Tedarikçi"] == k["supplier_count"]
        assert deger["Tam teslim (OTIF)"] == k["otif_pct"]
        assert len(_veri(wb, "Paranın yolu")[1]) == len(c.get("/api/analytics/sankey", params=q).json())
        rk = c.get("/api/analytics/risk", params={**q, "limit": 500}).json()
        assert len(_veri(wb, "Risk defteri")[1]) == sum(len(rk[a]) for a in
                                                       ("single_source_products", "late_invoice_suppliers",
                                                        "old_pending_orders"))
        ay = c.get("/api/analytics/monthly-trend", params=q).json()
        baslik, satir = _veri(wb, "Aylık harcama")
        assert [s[0] for s in satir] == [x["month"] for x in ay]
        ac = {r[0]: r[1] for r in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True)} if "Açıklamalar" in wb.sheetnames else {}
        assert ("Önceki yıl aynı ay (TL)" in [ac.get(h, h) for h in baslik]) == ("year" in q)   # Tur 65-A: kısa başlık
        for sayfa in VERI_SAYFALARI:
            EY.bos_hucre_denetle(wb, wb[sayfa])


def test_firma_suzgeci_daraltir_ve_dayanakta(ortam):
    admin, _ = ortam
    hepsi = _veri(_wb(admin.get("/api/export/ozet.xlsx")), "Paranın yolu")[1]
    wb = _wb(admin.get("/api/export/ozet.xlsx", params={"company_id": A, "year": 2025}))
    a = _veri(wb, "Paranın yolu")[1]
    assert len(a) <= len(hepsi)
    d = {str(k): v for k, v, *_ in wb["Dayanak"].iter_rows(values_only=True)}
    assert d["Filtre: yıl"] == 2025


def test_yetki_yuzeyi_izleyici_baska_firmayi_gormez(ortam):
    admin, iz = ortam
    metin = _metin(_wb(iz.get("/api/export/ozet.xlsx")))
    assert not [i for i in ISARETLER if i in metin], "B verisi Excel'e sızdı"
    assert iz.get("/api/export/ozet.xlsx", params={"company_id": B}).status_code == 403
    assert admin.get("/api/export/ozet.xlsx").status_code == 200


def test_yetki_esleme_ekran_ve_excel_izni():
    from app import yetki_profili as YP
    assert YP.ESLEME["GET /api/export/ozet.xlsx"] == (("ozet",), ("export.excel",))
    acik = {"ozet", "export.excel"}
    assert YP.kosul_saglanir(YP.ESLEME["GET /api/export/ozet.xlsx"], acik)
    assert not YP.kosul_saglanir(YP.ESLEME["GET /api/export/ozet.xlsx"], {"ozet"}), "Excel izni kapalıyken açık"
    assert not YP.kosul_saglanir(YP.ESLEME["GET /api/export/ozet.xlsx"], {"export.excel", "analizler"}), "Özet kapalıyken açık"


def test_kayitta(ortam):
    from app.routers.export import EKRAN_EXCEL_UCLARI
    assert T52B_UCLARI <= set(EKRAN_EXCEL_UCLARI)
    assert all(EKRAN_EXCEL_UCLARI[u] == () for u in T52B_UCLARI)


# ── B3: Özet ek kartları (yapisal.tsx OzetEkBolumu ↔ /api/analiz/ozet-ek) ─────────────────────────────────────────
def _olculer(wb, sayfa):
    baslik, satir = _veri(wb, sayfa)
    assert baslik == ["Ölçü", "Değer", "Birim"]
    return {s[0]: s[1] for s in satir}


def test_ek_kart_sayfalari_var(ortam):
    admin, _ = ortam
    wb = _wb(admin.get("/api/export/ozet.xlsx"))
    assert EY.veri_sayfa_adlari(wb)[-len(EK_SAYFALAR):] == EK_SAYFALAR and wb.sheetnames[-1] == "Dayanak"
    assert all(len(ad) <= 31 for ad in EK_SAYFALAR)


@pytest.mark.parametrize("q", [{}, {"year": 2025}, {"company_id": A}])
def test_ek_kart_degerleri_ekran_ucuyla_ayni(ortam, q):
    admin, iz = ortam
    for c in (admin, iz):
        wb = _wb(c.get("/api/export/ozet.xlsx", params=q))
        e = c.get("/api/analiz/ozet-ek", params=q).json()
        tes = _olculer(wb, "Teslim")
        assert tes["Tam teslim"] == e["teslim"]["tam_teslim"]["pct"]
        assert tes["Tam teslim kalem"] == e["teslim"]["tam_teslim"]["tam_kalem"]
        acik = _olculer(wb, "Açık taahhüt")
        assert acik["Toplam"] == e["acik_taahhut"]["toplam_try"]
        for k in e["acik_taahhut"]["kovalar"]:
            assert acik[f"{k['kova']} gün"] == k["tutar_try"]
        enf = _olculer(wb, "Fiyat enflasyonu")
        assert enf["Değişim"] == e["enflasyon"]["degisim_pct"]
        assert _olculer(wb, "Döviz maruziyeti")["Dövizli harcama payı"] == e["doviz"]["doviz_pay_pct"]
        ko = _olculer(wb, "Kontrol altındaki harcama")
        if e["kontrol"]["durum"] == "hesaplandi":
            assert ko["Kontrol altındaki pay"] == e["kontrol"]["pct"]
        else:
            assert ko == {"Hesaplanmadı": e["kontrol"]["neden"] or None}
        fk = _olculer(wb, "Ortalama teklife göre fark")
        if e["tasarruf"]["durum"] == "hesaplandi":
            assert fk["Fark"] == (e["tasarruf"]["try"] or {}).get("tutar")
        else:
            assert fk == {"Hesaplanmadı": e["tasarruf"]["neden"] or None}
        kl = _veri(wb, "Kilitli göstergeler")[1]
        assert [r[0] for r in kl] == [k["baslik"] for k in e["kilitli"]]
        assert [r[2] for r in kl] == [k["neden"] or "veri yok" for k in e["kilitli"]]


def _sahte_ek(monkeypatch, **degistir):
    """Ekran fonksiyonunu boş değerli sonuçla değiştir (dışa aktarma `AE.ozet_ek`i çağırır, hesap kopyası yok)."""
    from app.routers import analiz_ekranlari as AE
    asil = AE.ozet_ek

    def sahte(conn, year, company_id):
        e = dict(asil(conn, year, company_id))
        e.update(degistir)
        return e
    monkeypatch.setattr(AE, "ozet_ek", sahte)


def test_bos_deger_veri_yok_sifir_degil(ortam, monkeypatch):
    admin, _ = ortam
    _sahte_ek(monkeypatch,
              enflasyon={"endeks_son": None, "degisim_pct": None, "urun": None, "kural": "k"},
              doviz={"doviz_pay_pct": None, "kur_yok": 0},
              kur_sapmasi={"sayi": None, "birim": "sipariş", "veri_yok": True},
              teslim={"tam_teslim": {"pct": None, "tam_kalem": None, "bilinen_kalem": None}, "zamaninda": "kilitli"})
    wb = _wb(admin.get("/api/export/ozet.xlsx"))
    enf = _olculer(wb, "Fiyat enflasyonu")
    assert enf == {"Değişim": None, "Sepet zincir endeksi": None, "Ürün": None}
    assert EY.bos_hucre_sayisi(wb, "Fiyat enflasyonu", "Değer") == 3
    dv = _olculer(wb, "Döviz maruziyeti")
    assert dv["Dövizli harcama payı"] is None and dv["Kur sapması (Bulgular)"] is None
    assert EY.bos_hucre_sayisi(wb, "Döviz maruziyeti", "Değer") >= 2
    tes = _olculer(wb, "Teslim")
    assert tes["Tam teslim"] is None and tes["Tam teslim kalem"] is None
    assert EY.bos_hucre_sayisi(wb, "Teslim", "Değer") >= 2
    assert 0 not in enf.values() and 0 not in dv.values()


def test_hesaplanmadi_kart_neden_satiri(ortam, monkeypatch):
    admin, _ = ortam
    _sahte_ek(monkeypatch,
              kontrol={"durum": "kilitli", "neden": "onay sütunu yok", "pct": None, "parcalar": None},
              tasarruf={"durum": "veri_yok", "neden": None, "try": None, "doviz": []})
    wb = _wb(admin.get("/api/export/ozet.xlsx"))
    assert _veri(wb, "Kontrol altındaki harcama")[1] == [("Hesaplanmadı", "onay sütunu yok", "kilitli")]
    assert _veri(wb, "Ortalama teklife göre fark")[1] == [("Hesaplanmadı", None, "veri_yok")]
    assert EY.bos_hucre_sayisi(wb, "Ortalama teklife göre fark", "Değer") == 1


# ── Tur 60-A (DOGRULAMA-52B B5): Göstergeler null → "veri yok" ölçülür (`or 0` mutasyonu KIRMIZI olmalı) ──────────
def test_gostergeler_null_veri_yok_sifir_degil(ortam, monkeypatch):
    from app.routers import analytics as AN
    admin, _ = ortam
    asil = AN.get_kpis

    def sahte(year=None, company_id=None, *a, **kw):
        k = dict(asil(year, company_id, *a, **kw))
        k.update(otif_pct=None, avg_lead_time=None, hhi=None)
        return k
    monkeypatch.setattr(AN, "get_kpis", sahte)
    wb = _wb(admin.get("/api/export/ozet.xlsx"))
    g = {s[0]: s for s in _veri(wb, "Göstergeler")[1]}
    for ad in ("Tam teslim (OTIF)", "Ortalama teslim süresi", "Yoğunlaşma (HHI)"):
        assert g[ad][1] is None, (ad, g[ad])
    assert EY.bos_hucre_sayisi(wb, "Göstergeler", "Değer") >= 3


def test_tedarikci_satiri_dayanak_ekranla_ayni(ortam):
    """DOGRULAMA-52B Ş4: ekranda tedarikçi sayısı Sipariş kartının alt satırıdır, kendi dayanak sayacı yok → Kayıt "—"
    (sipariş sayısı DEĞİL) ve Dayanak notu bunu söyler."""
    admin, _ = ortam
    wb = _wb(admin.get("/api/export/ozet.xlsx"))
    g = {s[0]: s for s in _veri(wb, "Göstergeler")[1]}
    k = admin.get("/api/analytics/kpis").json()
    assert g["Tedarikçi"][1] == k["supplier_count"]
    assert g["Tedarikçi"][3:5] == (None, "—")     # sayı sütunu boş (sipariş sayısı DEĞİL), nedeni Dayanak'ta
    assert EY.bos_hucre_nedenleri(wb, "Göstergeler", "Kayıt").get("—", 0) >= 1
    notlar = " ".join(str(v) for row in wb["Dayanak"].iter_rows(values_only=True) for v in row if v is not None)
    assert "Sipariş kartının alt satırı" in notlar
