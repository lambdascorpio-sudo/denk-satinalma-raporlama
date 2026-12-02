"""Tur 78-X: Excel ortak yazıcı biçimi. Dosya openpyxl ile GERİ OKUNUR: açılış veri sayfası (kapak yok), başlık 1. satır, dondurma,
filtre, yatay + sığdır, genişlik tavanı, hücre türleri, Toplam (veriden ayrı, SUBTOTAL), değersiz hücre boş + sayısı Dayanak'ta,
`sutunlar` seçimi (bilinmeyen yok sayılır, tesis kapısı aşılmaz), geri yükleme sözleşmesi, `- +` metninde `'` yok. Yalnız uydurma fixture."""
import io
import json
import re
import sqlite3
import zipfile
from datetime import date, datetime

import openpyxl
import pytest

from app.routers.export import GENISLIK_EN_COK, HizliKitap, _Sheet
from tests.test_export import _seed as _seed_export
from tests.test_hazir_raporlar import _tohum
from tests.test_tesis_yetki_detektor import kur  # noqa: F401

META = {"Dayanak", "Açıklamalar", "Filtre", "Kur yok", "Veri yok", "Ara toplamlar", "Kısa adlar"}
KURUCU = {"tanim": json.dumps({"taban": "kalem", "gruplar": ["firma"]})}
UCLAR = {
    "orders": ("/api/export/orders.xlsx", {}),
    "ekran": ("/api/export/risk.xlsx", {"sekme": "gecikmis_kalem"}),
    "hazir": ("/api/raporlar/hazir/tedarikci-harcama.xlsx", {"year": 2025}),
    "kurucu": ("/api/raporlar/excel", KURUCU),
}


@pytest.fixture
def veri(admin_client, db_path):
    _tohum(db_path)
    return admin_client


@pytest.fixture
def ec(admin_client, db_path):
    _seed_export(db_path)
    return admin_client


def _kitap(c, url, params=None):
    r = c.get(url, params=params or {})
    assert r.status_code == 200, r.text
    return openpyxl.load_workbook(io.BytesIO(r.content))


def _dayanak(wb):
    return {k: v for k, v, *_ in wb["Dayanak"].iter_rows(values_only=True)}


def _basliklar(ws):
    return [c.value for c in ws[1]]


def _sutun(ws, ad):
    i = _basliklar(ws).index(ad)
    return [r[i] for r in ws.iter_rows(min_row=2)]


@pytest.mark.parametrize("uc", UCLAR)
def test_acilis_veri_sayfasi_kapak_yok_dayanak_sonda(veri, uc):
    url, prm = UCLAR[uc]
    wb = _kitap(veri, url, prm)
    ilk = wb.worksheets[0]
    assert wb.active.title == ilk.title and ilk.title not in META
    assert "Dayanak" in wb.sheetnames and wb.sheetnames.index("Dayanak") > 0
    # Kapak yok: 1. satır tablo başlığı (tüm sütunlar dolu, kalın, soru metni değil)
    bas = list(ilk[1])
    assert len(bas) >= 2 and all(c.value not in (None, "") for c in bas) and all(c.font.b for c in bas)
    assert not any(str(c.value).endswith("?") for c in bas)


@pytest.mark.parametrize("uc", UCLAR)
def test_dondurma_filtre_baski_genislik(veri, uc):
    url, prm = UCLAR[uc]
    wb = _kitap(veri, url, prm)
    ws = wb.worksheets[0]
    assert ws.freeze_panes == "A2"
    son_harf = openpyxl.utils.get_column_letter(len(list(ws[1])))
    assert ws.auto_filter.ref and ws.auto_filter.ref.startswith(f"A1:{son_harf}")
    assert ws.page_setup.orientation == "landscape"
    assert ws.sheet_properties.pageSetUpPr.fitToPage is True
    assert ws.page_setup.fitToWidth == 1 and ws.page_setup.fitToHeight == 0
    assert ws.print_title_rows and "1" in ws.print_title_rows
    genislikler = [d.width for d in ws.column_dimensions.values()]
    assert genislikler and max(genislikler) <= GENISLIK_EN_COK


def test_sayilar_sayi_tarihler_tarih_kodlarda_bastaki_sifir_metin(ec):
    ws = _kitap(ec, "/api/export/orders.xlsx", {"year": 2026, "sort_by": "order_no", "sort_dir": "asc"})["Siparişler"]
    nolar = [c for c in _sutun(ws, "Sipariş No") if c.value is not None]
    assert nolar and all(c.data_type == "s" and c.value.startswith("0000") for c in nolar)
    assert all(c.data_type == "s" and str(c.value).startswith("00") for c in _sutun(ws, "Tedarikçi VKN") if c.value)
    tarih = [c.value for c in _sutun(ws, "Onay Tarihi") if c.value is not None] if "Onay Tarihi" in _basliklar(ws) else []
    tarih_sutunu = next(b for b in _basliklar(ws) if "Tarih" in str(b))
    tarih = tarih or [c.value for c in _sutun(ws, tarih_sutunu) if c.value is not None]
    assert tarih and all(isinstance(v, (date, datetime)) for v in tarih)
    tutar_sutunu = next(b for b in _basliklar(ws) if "Tutar" in str(b))
    tutar = [c for c in _sutun(ws, tutar_sutunu) if c.value is not None]
    assert tutar and all(isinstance(c.value, (int, float)) for c in tutar)
    assert all("#,##0" in c.number_format for c in tutar)     # ham "General" değil, biçimli sayı


def _toplam_satiri(ws):
    satirlar = list(ws.iter_rows())
    bulunan = [i for i, r in enumerate(satirlar) if r[0].value == "Toplam" or any(c.value == "Toplam" for c in r[:3])]
    assert bulunan, "Toplam satırı yok"
    return bulunan[0] + 1, satirlar[bulunan[0]]


@pytest.mark.parametrize("uc", ("hazir", "kurucu"))
def test_toplam_veriden_ayri_subtotal(veri, uc):
    url, prm = UCLAR[uc]
    wb = _kitap(veri, url, prm)
    ws = wb.worksheets[0]
    no, satir = _toplam_satiri(ws)
    assert all(c.value is None for c in ws[no - 1]), "Toplam veriye bitişik"
    # filtre aralığı Toplam'ı içermez
    son = int(ws.auto_filter.ref.split(":")[1].lstrip("ABCDEFGHIJKLMNOPQRSTUVWXYZ"))
    assert son == no - 2
    formuller = [c.value for c in satir if isinstance(c.value, str) and c.value.startswith("=")]
    assert formuller, "Toplam'da formül yok"
    assert all(f.startswith("=SUBTOTAL(109,") and f.endswith(f"{son})") and "2:" in f for f in formuller), formuller
    # Formüllü toplam, veri satırlarının toplamına eşit (kâhin: elle toplama): görünen sayı yalan söylemez
    for c in satir:
        if isinstance(c.value, str) and c.value.startswith("="):
            t = sum(v for v, in ws.iter_rows(min_row=2, max_row=son, min_col=c.column, max_col=c.column, values_only=True)
                    if isinstance(v, (int, float)))
            assert t > 0


def test_kurucu_toplami_elle_hesaba_esit_ara_toplam_ayri_sayfada(veri):
    json_ = veri.get("/api/raporlar/calistir", params=KURUCU).json()
    wb = _kitap(veri, "/api/raporlar/excel", KURUCU)
    ws = wb["Rapor"]
    assert not any("ara toplam" in str(c.value) for r in ws.iter_rows(max_col=3) for c in r)
    assert "Ara toplamlar" in wb.sheetnames
    no, satir = _toplam_satiri(ws)
    kalem_i = _basliklar(ws).index("Kalem") if "Kalem" in _basliklar(ws) else len(_basliklar(ws)) - 1
    f = satir[kalem_i].value
    assert isinstance(f, str) and f.startswith("=SUBTOTAL(109,")
    t = sum(r[kalem_i] for r in ws.iter_rows(min_row=2, max_row=no - 2, values_only=True) if isinstance(r[kalem_i], (int, float)))
    assert t == json_["toplam"]["kalem"]


def test_sabit_kalan_toplam_formule_donmez():
    """Toplamı veri toplamına eşit olmayan sütun (ortalama) formül olmaz, hesaplanan değer kalır."""
    from app.routers.export import AltSatir, _build
    cols = [("Ad", "text", 10), ("Tutar", "money", 10), ("Ortalama", "num", 10)]
    ham = _build("t", "Veri", cols, [["a", 10.0, 2.0], ["b", 20.0, 4.0], AltSatir(["Toplam", 30.0, 3.0])], {})
    ws = openpyxl.load_workbook(io.BytesIO(bytes(ham)))["Veri"]
    assert ws["A5"].value == "Toplam"
    assert ws["B5"].value == "=SUBTOTAL(109,B2:B3)" and ws["C5"].value == 3.0
    assert ws["A4"].value is None
    assert ws.auto_filter.ref == "A1:C3"
    # Korumalı Görünüm hesap yapmaz: formülün değeri dosyada yazılı
    hesap = openpyxl.load_workbook(io.BytesIO(bytes(ham)), data_only=True)["Veri"]
    assert hesap["B5"].value == 30 and hesap["C5"].value == 3.0


@pytest.mark.parametrize("uc", ("hazir", "kurucu"))
def test_toplam_onbellegi_veri_toplamina_esit_formul_durur(veri, uc):
    """Korumalı Görünüm'ün gördüğü (`data_only`) Toplam elle toplamaya eşit, 0/boş değil; `<f>` de yerinde (filtreye uyar)."""
    url, prm = UCLAR[uc]
    r = veri.get(url, params=prm)
    assert r.status_code == 200, r.text
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).worksheets[0]
    hesap = openpyxl.load_workbook(io.BytesIO(r.content), data_only=True).worksheets[0]
    no, satir = _toplam_satiri(ws)
    formullu = [c for c in satir if isinstance(c.value, str) and c.value.startswith("=")]
    assert formullu
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        xml = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
    for c in formullu:
        t = sum(v for v, in ws.iter_rows(min_row=2, max_row=no - 2, min_col=c.column, max_col=c.column, values_only=True)
                if isinstance(v, (int, float)))
        assert t > 0 and hesap.cell(no, c.column).value == pytest.approx(t), c.coordinate
        hucre = re.search(rf'<c r="{c.coordinate}"[^>]*>(.*?)</c>', xml).group(1)
        assert re.fullmatch(r"<f>SUBTOTAL\(109,[A-Z]+2:[A-Z]+\d+\)</f><v>[-\d.e+]+</v>", hucre), hucre


def test_toplam_formulu_sayisi_olmayan_sutunda_bos_sifir_yazilmaz():
    wb = HizliKitap()
    s = _Sheet(wb.create_sheet("V"), [("Ad", "text", 10), ("Tutar", "money", 10)])
    s.append(["a", None])
    assert s.toplam_formulu(1, "#,##0.00") is None


def test_yorumlu_toplam_satiri_degersiz_formul_yazmaz():
    """Satırda yorum varsa hızlı yol çalışmaz, openpyxl formüle değer yazamaz: hücre sabit sayı olur, boş formül değil."""
    from app.routers.export import AltSatir, Notlu, _build
    cols = [("Ad", "text", 10), ("Tutar", "money", 10), ("Adet", "int", 10)]
    ham = _build("t", "Veri", cols, [["a", 10.0, 1], ["b", 20.0, 2], AltSatir(["Toplam", 30.0, Notlu(3, "not")])], {})
    assert openpyxl.load_workbook(io.BytesIO(bytes(ham)), data_only=True)["Veri"]["B5"].value == 30


def test_sayi_sutunu_genislik_tabani_ve_toplam_sigar(veri):
    """Sayı sütunu en az 11; Toplam (biçimli) sütuna sığar, ###### çıkmaz; tavan 45."""
    from openpyxl.utils import get_column_letter
    r = veri.get(UCLAR["kurucu"][0], params=UCLAR["kurucu"][1])
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).worksheets[0]
    hesap = openpyxl.load_workbook(io.BytesIO(r.content), data_only=True).worksheets[0]
    no, satir = _toplam_satiri(ws)
    for c in satir:
        en = ws.column_dimensions[get_column_letter(c.column)].width
        d = hesap.cell(no, c.column).value
        assert en <= GENISLIK_EN_COK
        if isinstance(d, (int, float)):
            assert en >= 11 and len(f"{d:,.2f}") <= en, c.coordinate


def test_veri_yok_sayi_sutununda_bos_hucre_dayanakta_sayi_sifir_yazilmaz(ec):
    wb = _kitap(ec, "/api/export/orders.xlsx", {"year": 2026, "sort_by": "order_no", "sort_dir": "asc"})
    ws = wb["Siparişler"]
    tutar_sutunu = next(b for b in _basliklar(ws) if "Tutar" in str(b))
    nolar = [c.value for c in _sutun(ws, "Sipariş No")]
    tutarlar = [c.value for c in _sutun(ws, tutar_sutunu)]
    bos = tutarlar[nolar.index("0000103")]
    assert bos is None, "değersiz tutar hücresi boş kalmalı (0 ya da metin değil)"
    assert all(v != 0 for v in tutarlar if v is not None)
    dayanak = _dayanak(wb)
    satir = {k: v for k, v in dayanak.items() if str(k).startswith("Boş hücre") and tutar_sutunu in str(k)}
    assert satir, sorted(map(str, dayanak))
    assert any("0 yazılmadı" in str(v) and str(v).startswith("1 hücre") for v in satir.values())


def _yaz_oku(kolonlar, satirlar):
    wb = HizliKitap()
    ws = wb.create_sheet("V")
    s = _Sheet(ws, kolonlar)
    for r in satirlar:
        s.append(r)
    s.bitir()
    buf = io.BytesIO()
    wb.save(buf)
    return openpyxl.load_workbook(io.BytesIO(buf.getvalue()))["V"], s


@pytest.mark.parametrize("kind", ("money", "num", "int", "pct", "tam", "date"))
def test_degersiz_metinler_bos_hucre_ve_sayilir(kind):
    ws, s = _yaz_oku([("K", "text", 5), ("A", kind, 10)], [["k", x] for x in ("veri yok", "kur yok", "tutar yok", "—", None)])
    assert [r[1] for r in ws.iter_rows(min_row=2, values_only=True)] == [None] * 5
    assert s.bos == {("A", "veri yok"): 2, ("A", "kur yok"): 1, ("A", "tutar yok"): 1, ("A", "—"): 1}


@pytest.mark.parametrize("uc,sutun,gizli", [
    ("/api/export/orders.xlsx", "order_no,supplier_name", "Firma"),
])
def test_sutunlar_gizler_bilinmeyen_yok_sayilir(veri, uc, sutun, gizli):
    ws = _kitap(veri, uc, {"sutunlar": sutun}).worksheets[0]
    bas = _basliklar(ws)
    assert gizli not in bas and "bilinmeyen_sutun" not in bas
    assert len(bas) >= 2 and "Sipariş No" in bas and "Tedarikçi" in bas


def test_hazir_sutunlar_gizler_bilinmeyen_tek_basina_tabloyu_bosaltmaz(veri):
    url, prm = UCLAR["hazir"]
    d = veri.get("/api/raporlar/hazir/tedarikci-harcama", params=prm).json()
    sutun = d["tablo"]["sutunlar"]
    anahtar, baslik = sutun[0]["anahtar"], sutun[0]["baslik"]
    diger = next(c for c in sutun[1:] if not c.get("icinde"))
    ws = _kitap(veri, url, {**prm, "sutunlar": f"{anahtar},bilinmeyen"}).worksheets[0]
    assert _basliklar(ws)[0] == baslik and diger["baslik"] not in _basliklar(ws)
    wb = _kitap(veri, url, {**prm, "sutunlar": "yalniz_bilinmeyen"})
    assert diger["baslik"] in _basliklar(wb.worksheets[0])     # hiçbiri tanınmadıysa tablo boşaltılmaz


def test_kurucu_sutunlar_gizler_bilinmeyen_yok_sayilir(veri):
    d = veri.get("/api/raporlar/calistir", params=KURUCU).json()
    assert d["olculer"], "ölçü yok"
    tum = _basliklar(_kitap(veri, "/api/raporlar/excel", KURUCU)["Rapor"])
    anahtar = f"o_{d['olculer'][0]['key']}"
    wb = _kitap(veri, "/api/raporlar/excel", {**KURUCU, "sutunlar": f"{anahtar},bilinmeyen"})
    bas = _basliklar(wb["Rapor"])
    assert 1 < len(bas) < len(tum)
    assert any("gizlenen" in str(v) for row in wb["Dayanak"].iter_rows(values_only=True) for v in row if v)
    assert _basliklar(_kitap(veri, "/api/raporlar/excel", {**KURUCU, "sutunlar": "yalniz_bilinmeyen"})["Rapor"]) == tum


@pytest.mark.parametrize("url,sutun", [("/api/export/orders.xlsx", "order_no,tesis")])
def test_sutunlar_tesis_kapisini_asamaz(kur, url, sutun):  # noqa: F811
    from tests.test_tesis_yetki_detektor import _excel_hucreleri
    _, c = kur("s1")
    r = c.get(url, params={"sutunlar": sutun})
    assert r.status_code == 200, r.text
    hucre = _excel_hucreleri(r.content)
    assert not [h for h in hucre if h.startswith(("B02 / ", "A01 / 02"))], hucre
    assert not [h for h in hucre if "GIZLI-T-" in h], hucre


def test_geri_yukleme_sozlesmesi_veri_sayfasi_ilk_baslik_ilk_satir(ec):
    r = ec.get("/api/export/orders.xlsx")
    assert r.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    ad = wb.sheetnames[0]
    on = ec.post("/api/import/preview", files={"file": ("x.xlsx", r.content, "application/octet-stream")},
                 data={"sheet_name": ad})
    assert on.status_code == 200, on.text
    j = on.json()
    assert j["suggested_mappings"]["orders"]
    for hedef in ("order_no", "supplier_name"):
        assert hedef in j["suggested_mappings"]["orders"].values() or hedef in j["suggested_mappings"]["orders"], j


# ── `- +` metni: `'` değerin parçası değil ─────────────────────────────────────────────


@pytest.mark.parametrize("kind", ("text", "auto", "num", "money"))
@pytest.mark.parametrize("deger", ("-5; 20", "+90 212", "- not", "-"))
def test_isaretli_zararsiz_metinde_apostrof_yok_quote_prefix_var(kind, deger):
    ws, _ = _yaz_oku([("A", kind, 10)], [[deger]])
    c = ws["A2"]
    assert c.value == deger and c.data_type == "s" and c.quotePrefix is True


@pytest.mark.parametrize("kind", ("text", "auto", "num", "money"))
@pytest.mark.parametrize("deger", ("=1+1", "@SUM(A1:A2)", "-2+3", "+cmd|' /C calc'!A0", "-A1*2", "\t=1"))
def test_formul_gorunumlu_metin_kalkanda_kalir(kind, deger):
    ws, _ = _yaz_oku([("A", kind, 10)], [[deger]])
    c = ws["A2"]
    assert c.value == "'" + deger and c.data_type == "s"


def test_kdv_birlesik_negatif_hucre_uctan(ec, db_path):
    """Uç: kalem KDV alanı `-5; 20` (uydurma) hücrede metin, `'` yok."""
    c = sqlite3.connect(db_path)
    c.execute("UPDATE suppliers SET name = ? WHERE id = 10", ("-5; 20",))
    c.commit()
    c.close()
    ws = _kitap(ec, "/api/export/orders.xlsx", {"year": 2026, "sort_by": "order_no", "sort_dir": "asc"})["Siparişler"]
    hucre = _sutun(ws, "Tedarikçi")[0]
    assert hucre.value == "-5; 20" and hucre.data_type == "s" and hucre.quotePrefix is True


def test_kurucu_excel_talep_kalemi_tek_sutun_ekranla_ayni():
    """Tur 79: talep tabanında "Talep kalemi" ölçüsü seçiliyse kayıt sütunu yazılmaz (ekran `kayitSutunuVar`); başka ölçüde kalır."""
    from app.routers.raporlar import _excel_satirlari, excel_aciklamalari

    def out(olcu, baslik):
        return {"kayit_birimi": "talep", "gruplar": [], "sutunlar": [{"key": "ad", "title": "Talep", "tur": "text"}],
                "olculer": [{"key": olcu, "title": baslik, "bicim": "sayi"}],
                "satirlar": [{"tur": "satir", "hucreler": {"ad": "T1"}, "degerler": {olcu: 4}, "kalem": 4},
                             {"tur": "satir", "hucreler": {"ad": "T2"}, "degerler": {olcu: 7}, "kalem": 7}],
                "toplam": {"degerler": {olcu: 11}, "kalem": 11}}
    tek = out("talep_kalem_sayisi", "Talep kalemi")
    cols, rows = _excel_satirlari(tek)
    assert [c[0] for c in cols] == ["Talep", "Talep kalemi"]
    assert [list(r) for r in rows] == [["T1", 4], ["T2", 7], ["Toplam", 11]]
    cols, rows = _excel_satirlari(tek, sirala="o_talep_kalem_sayisi:desc")
    assert [c[0] for c in cols] == ["Talep", "Talep kalemi"] and all(len(r) == 2 for r in rows)
    assert "Kayıt sayısı" not in [r[0] for r in excel_aciklamalari(tek)[2]]
    iki = out("talep_sayisi", "Talep sayısı")
    cols, rows = _excel_satirlari(iki)
    assert [c[0] for c in cols] == ["Talep", "Talep sayısı", "Kayıt sayısı"]
    assert list(rows[-1]) == ["Toplam", 11, 11]
    assert "Kayıt sayısı" in [r[0] for r in excel_aciklamalari(iki)[2]]


def test_hazir_yalniz_sayi_sutunu_toplam_her_sayi_sutununda_etiket_yok(veri):
    """Sütun seçimi yalnız sayı bıraktı: ilk sütunun Toplam'ı da yazılır, sayı hücresine "Toplam" metni girmez."""
    url, prm = UCLAR["hazir"]
    d = veri.get("/api/raporlar/hazir/tedarikci-harcama", params=prm).json()
    sayi = [c for c in d["tablo"]["sutunlar"] if c.get("toplanir") and not c.get("toplam_ayrac") and not c.get("icinde")]
    assert sayi, "toplanan sayı sütunu yok"
    r = veri.get(url, params={**prm, "sutunlar": ",".join(c["anahtar"] for c in sayi)})
    assert r.status_code == 200, r.text
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    ws, hesap = wb.worksheets[0], openpyxl.load_workbook(io.BytesIO(r.content), data_only=True).worksheets[0]
    assert _basliklar(ws) == [c["baslik"] for c in sayi]
    satirlar = list(ws.iter_rows())
    assert not any(isinstance(c.value, str) and "oplam" in c.value for s in satirlar[1:] for c in s)
    no = next(i for i, s in enumerate(satirlar, 1) if str(s[0].value).startswith("=SUBTOTAL"))
    assert all(c.value is None for c in satirlar[no - 2]), "Toplam veriye bitişik"
    for c in satirlar[no - 1]:
        assert str(c.value).startswith("=SUBTOTAL(109,"), c.coordinate
        t = sum(v for v, in ws.iter_rows(min_row=2, max_row=no - 2, min_col=c.column, max_col=c.column, values_only=True)
                if isinstance(v, (int, float)))
        assert hesap.cell(no, c.column).value == pytest.approx(t), c.coordinate
    assert "Toplam" in _dayanak(wb)["Alt satırlar"]


def test_orders_sutun_secimi_aciklamalarda_uyari_yalniz_secimde(veri):
    from app.routers.import_ import _aciklamalar_sozlugu
    url = "/api/export/orders.xlsx"
    metin = "Bu dosyada sütun seçimi uygulandı; geri yüklerken 'değiştir' modunda kullanmayın, gizli sütunlar silinir."
    satirlar = [list(r) for r in _kitap(veri, url, {"sutunlar": "order_no,supplier_name"})["Açıklamalar"].iter_rows(values_only=True)]
    assert satirlar[1] == ["Uyarı", None, metin]
    assert "Uyarı" not in _aciklamalar_sozlugu(satirlar)       # geri yüklemenin kısa → tam ad sözlüğüne girmez
    tum = _kitap(veri, url)
    assert not any(metin == v for ws in tum.worksheets for r in ws.iter_rows(values_only=True) for v in r)
