"""Tur 91-C: Tur 91-B'nin Excel yüzü. Teklif karşılaştırma dosyası (`/api/export/quotes.xlsx`) grup başına iki yeni sayı
taşır — "TL Karşılığıyla Kıyaslanan Teklif" (başka para birimli, TL karşılığıyla kıyas para birimine çevrilen) ve
"Kuru Bulunamayan Teklif" (çevrilemeyen, kıyas dışı). Hazır rapor "Dönem özeti" Excel'inde ekrandaki Diğer hücresinin eki
ayrı "Diğer orijinal" sütunudur. Ayırt edici: aynı para biriminde iki sayı 0 ve orijinal boş; çevrilende sayı ve orijinal
dolu; kur bulunamayanda yalnız "kuru bulunamayan" dolu. Uydurma veri (tests/test_t91b_teklif_kur.py senaryoları)."""
from tests.excel_yardim import basliklar, kitap, toplam_satiri, veri_satirlari, veri_sayfasi
from tests.test_t81_pes_pese_tasarruf import Q
from tests.test_t91b_teklif_kur import EUR, veri  # noqa: F401  (pytest fikstürü)


def _sayfa(cl, yol, **p):
    """Veri sayfası + TAM başlıklar: dosya kısa başlık yazar, kısa → tam ad "Açıklamalar" sayfasındadır (Tur 63-K)."""
    r = cl.get(yol, params=p)
    assert r.status_code == 200, r.text
    wb = kitap(r.content)
    ws = veri_sayfasi(wb)
    tam = ({x[0]: x[1] for x in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True) if x and x[0]}
           if "Açıklamalar" in wb.sheetnames else {})
    b = [str(tam.get(h, h)) if h is not None else "" for h in basliklar(ws)]
    return ws, b


def _sutun(b, ad):
    adaylar = [i for i, h in enumerate(b) if h == ad or h.endswith(ad)]
    assert len(adaylar) == 1, f"{ad!r} başlığı tek değil/yok: {b}"
    return adaylar[0]


def _satir(ws, b, kod_basligi, kod):
    k = _sutun(b, kod_basligi)
    s = [r for r in veri_satirlari(ws) if r[k] == kod]
    assert len(s) == 1, f"{kod} satırı tek değil: {len(s)}"
    return s[0]


# Tur 91-E: Tur 91-D S1 (kıyas günü = SİPARİŞ tarihi) sonrası EU ile EU8 aynı DB'de ayrışmaz — fikstürde bütün siparişler
# aynı gün (SIP), EU'nun gün 3 EUR kuru EU8'in siparişine de ±7 gün içinde düşer (eski ayrım teklif günündeydi: EU8'in
# teklifi kurdan 8 gün uzaktı). Çevrilen ve kursuz senaryo ayrı veriyle sınanır; kursuzda kur siparişten 8 gün önce
# (tests/test_t91b_teklif_kur.py EU8 emsali).
def test_teklif_excel_tl_karsiligi_ve_kuru_bulunamayan_ayri_sayilir(veri):
    # EU: USD grup, iki EUR rakip, sipariş günü EUR kuru var → 2 çevrilen, 0 kursuz
    # AYNI: tüm teklifler aynı para biriminde → 0 / 0 (çevrim yok)
    cl = veri("AYNI", "EU", kurlar=[(3, "EUR", EUR)])
    ws, b = _sayfa(cl, "/api/export/quotes.xlsx")
    cev, kursuz = _sutun(b, "TL Karşılığıyla Kıyaslanan Teklif"), _sutun(b, "Kuru Bulunamayan Teklif")
    haric = _sutun(b, "Hariç Tutulan Teklif")
    assert cev == haric + 1 and kursuz == cev + 1          # tanımdaki yer: haric tutulanın hemen ardından
    eu, ayni = (_satir(ws, b, "Ürün Kodu", k) for k in ("EU", "AYNI"))
    assert (eu[cev], eu[kursuz]) == (2, 0)
    assert (ayni[cev], ayni[kursuz]) == (0, 0)


def test_teklif_excel_kuru_bulunamayan(veri):
    # EU8: aynı yapı, EUR kuru siparişten 8 gün önce (±7 dışı) → 0 çevrilen, 2 kursuz; dönem özetinde Diğer ve orijinal boş
    cl = veri("AYNI", "EU8", kurlar=[(8, "EUR", EUR)])
    ws, b = _sayfa(cl, "/api/export/quotes.xlsx")
    cev, kursuz = _sutun(b, "TL Karşılığıyla Kıyaslanan Teklif"), _sutun(b, "Kuru Bulunamayan Teklif")
    haric = _sutun(b, "Hariç Tutulan Teklif")
    eu8 = _satir(ws, b, "Ürün Kodu", "EU8")
    assert (eu8[cev], eu8[kursuz]) == (0, 2)
    # kuru bulunamayan teklif "başka para birimi, kıyas dışı" sayısının ALT kırılımıdır: ondan büyük olamaz
    assert eu8[haric] >= eu8[kursuz]
    ws, b = _sayfa(cl, "/api/raporlar/hazir/donem-ozeti.xlsx", **Q)
    org, dig = _sutun(b, "Diğer orijinal"), _sutun(b, "Diğer")
    eu8 = _satir(ws, b, "Ürün kodu", "EU8")
    assert eu8[org] in (None, "") and eu8[dig] in (None, "")   # kur yok: ikisi de boş (0 değil)


def test_teklif_excel_kisa_basliklar_anlamli(veri):
    """Tur 91-E: dosyadaki KISA başlık anlamlı ("Kuru" / yarım kesik değil; "Kursuz kalem" emsali), tam ad Açıklamalar'da."""
    cl = veri("EU", kurlar=[(3, "EUR", EUR)])
    r = cl.get("/api/export/quotes.xlsx")
    assert r.status_code == 200, r.text
    wb = kitap(r.content)
    ham = [str(h) for h in basliklar(veri_sayfasi(wb)) if h is not None]
    tam = {x[0]: x[1] for x in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True) if x and x[0]}
    assert "Kursuz teklif" in ham and tam["Kursuz teklif"] == "Kuru Bulunamayan Teklif"
    assert "Çevrili teklif" in ham and tam["Çevrili teklif"] == "TL Karşılığıyla Kıyaslanan Teklif"
    assert "Kuru" not in ham


def test_hazir_rapor_excel_diger_orijinal_ayri_sutun(veri):
    cl = veri("AYNI", "EU", kurlar=[(3, "EUR", EUR)])         # kursuz senaryo: test_teklif_excel_kuru_bulunamayan
    ws, b = _sayfa(cl, "/api/raporlar/hazir/donem-ozeti.xlsx", **Q)
    org, dig = _sutun(b, "Diğer orijinal"), _sutun(b, "Diğer")
    assert org == dig + 1                                   # ekranda Diğer hücresinin eki → Excel'de hemen yanında
    eu, ayni = (_satir(ws, b, "Ürün kodu", k) for k in ("EU", "AYNI"))
    assert eu[org] == "orijinal 8,10 EUR" and eu[dig] is not None
    assert ayni[org] in (None, "") and ayni[dig] is not None   # aynı para birimi: orijinal boş, Diğer dolu
    t = toplam_satiri(ws)
    if t is not None:                                       # metin sütunu toplanmaz: Toplam hücresi 0 yazmaz
        assert t[org] in (None, ""), f"Diğer orijinal Toplam hücresi boş olmalı: {t[org]!r}"
