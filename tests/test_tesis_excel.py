"""Tur 77 (tasarım E): Excel'de tesis sütunları. Aynı kodlu iki firma ayrı etiket, kısıtlı kullanıcıda başka tesis yok,
kapı kapalıyken sütun yok, Dayanak kimlik değil etiket yazar, atanmamış ve karışık satır etiketi (kod hücresi boş), kendi
dosyamız geri yüklenince tesis kimliği bozulmaz, teklif tesis süzgeci teklifin kendi tesisine bakar. Yalnız uydurma fixture."""
import io
import json
import sqlite3

import openpyxl
import pytest

from app.services import hazir_raporlar as H
from app.services.kimlik import siparis_anahtari
from app.services.tesis import ATANMAMIS_ETIKET, KARISIK_ETIKET, gecerli_aciklama, gecerli_anahtar
from tests import excel_yardim as EY
from tests.test_tesis_hazir_rapor import E_A01, E_A02, GIZLI, _faturali, _p8_veri
from tests.test_tesis_hazir_rapor2 import _gecikmis, _yer_tutucu
from tests.test_tesis_yetki_detektor import (PO_A01, PO_A01_ATN, PO_KARISIK, T_A01, T_A02, T_B01, _excel_hucreleri,  # noqa: F401
                                             kur)

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
UCLAR = ("/api/export/orders.xlsx", "/api/export/order-items.xlsx", "/api/export/quotes.xlsx")


def _sutun(icerik, baslik):
    """Veri sayfalarında `baslik` sütununun hücreleri (başlık satırı sayfanın ilk satırı olmayabilir)."""
    wb = openpyxl.load_workbook(io.BytesIO(icerik))
    for ws in wb.worksheets:
        if ws.title in ("Dayanak", "Açıklamalar"):
            continue
        satirlar = list(ws.iter_rows(values_only=True))
        for i, s in enumerate(satirlar):
            if baslik in s:
                k = s.index(baslik)
                return [r[k] for r in satirlar[i + 1:] if any(v is not None for v in r)]
    return None


def _indir(c, url, **q):
    r = c.get(url, params=q)
    assert r.status_code == 200, r.text
    return r.content


def _kapat(db_path):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE settings SET value = 'kapali' WHERE key = 'tesis_boyutu'")
    c.commit()
    c.close()


@pytest.mark.parametrize("url", UCLAR)
def test_ayni_kod_iki_firma_iki_ayri_etiket(kur, url):
    """Yönetici değil, iki tesisi birden gören kullanıcı: aynı `01` kodu iki firmada iki ayrı etiket; kod hücresi çıplak kod."""
    _, c = kur("s2")
    icerik = _indir(c, url)
    etiket = [str(h) for h in _sutun(icerik, "Tesis")]
    assert any(h.startswith("A01 / 01") for h in etiket), etiket
    assert any(h.startswith("B02 / 01") for h in etiket), etiket
    assert "01" not in etiket                       # etiket sütununda çıplak kod yok
    assert "01" in [str(h) for h in _sutun(icerik, "Tesis Kodu")]


@pytest.mark.parametrize("url", UCLAR)
def test_kisitli_kullanici_baska_tesis_hucresi_gormez(kur, url):
    _, c = kur("s1")
    icerik = _indir(c, url)
    hucre = _excel_hucreleri(icerik)
    assert not [h for h in hucre if h.startswith(("B02 / ", "A01 / 02"))], hucre
    assert not [h for h in hucre if "GIZLI-T-" in h], hucre
    assert any(str(h).startswith("A01 / 01") for h in _sutun(icerik, "Tesis")), hucre


@pytest.mark.parametrize("url", UCLAR)
def test_kapi_kapaliyken_tesis_basligi_yok(kur, db_path, url):
    admin, _ = kur("s2")
    _kapat(db_path)
    icerik = _indir(admin, url)
    assert _sutun(icerik, "Tesis Kodu") is None
    assert _sutun(icerik, "Tesis") is None


@pytest.mark.parametrize("url", UCLAR)
def test_kapi_acikken_baslik_var_kapaliya_gorunur_fark(kur, url):
    """Kapalı testinin boş geçmediğinin karşı kanıtı: aynı veride kapı açıkken iki başlık da var."""
    admin, _ = kur("s2")
    icerik = _indir(admin, url)
    assert _sutun(icerik, "Tesis Kodu") and _sutun(icerik, "Tesis")


@pytest.mark.parametrize("url", UCLAR)
def test_dayanak_kimlik_degil_tesis_etiketi_yazar(kur, url):
    admin, _ = kur("s2")
    icerik = _indir(admin, url, f=f"tesis:{T_B01}")
    wb = openpyxl.load_workbook(io.BytesIO(icerik))
    satirlar = [[str(v) for v in r if v is not None] for r in wb["Dayanak"].iter_rows(values_only=True)]
    tesis_satiri = [s for s in satirlar if s and "süzgeç: Tesis" in s[0]]
    assert tesis_satiri, satirlar
    metin = " ".join(tesis_satiri[0][1:])
    assert metin.startswith("B02 / 01"), tesis_satiri
    assert str(T_B01) not in metin, tesis_satiri
    etiket = {str(h) for h in _sutun(icerik, "Tesis")}
    assert etiket and all(h.startswith("B02 / 01") for h in etiket), etiket   # süzgeç veriye de uygulanmış


@pytest.mark.parametrize("url", ("/api/export/order-items.xlsx", "/api/export/quotes.xlsx"))
def test_atanmamis_kalem_etiketi(kur, url):
    """Etiket "Tesis" sütununda; kod yoktur, "Tesis Kodu" hücresi boş."""
    admin, _ = kur("s2")
    icerik = _indir(admin, url)
    etiket, kod = _sutun(icerik, "Tesis"), _sutun(icerik, "Tesis Kodu")
    assert ATANMAMIS_ETIKET in etiket, etiket
    assert [k for e, k in zip(etiket, kod) if e == ATANMAMIS_ETIKET] == [None] * etiket.count(ATANMAMIS_ETIKET), kod
    assert ATANMAMIS_ETIKET not in kod, kod


def test_karisik_siparis_satiri_etiketi(kur):
    admin, _ = kur("s2")
    icerik = _indir(admin, "/api/export/orders.xlsx")
    etiket, kod = _sutun(icerik, "Tesis"), _sutun(icerik, "Tesis Kodu")
    assert etiket.count("Karışık") == 2, etiket     # PO_KARISIK ve PO_A01_ATN
    assert "Tesis atanmamış" in etiket              # PO_ATN başlık düzeyinde de atanmamış
    bos = [k for e, k in zip(etiket, kod) if e in ("Karışık", "Tesis atanmamış")]
    assert bos == [None] * 3, kod                   # kod yok, hücre boş: geri yüklemede kod sanılmaz
    assert "Karışık" not in kod and "Tesis atanmamış" not in kod, kod


def _durum(db_path):
    """Tesis kimliği + adı, siparişin tesisi + durumu, sipariş başına kalem tesisleri."""
    c = sqlite3.connect(db_path)
    try:
        kalem = {}
        for sid, tid in c.execute("SELECT order_id, tesis_id FROM order_items ORDER BY order_id, id"):
            kalem.setdefault(sid, []).append(tid)
        return (c.execute("SELECT id, company_id, tesis_kodu, tesis_anahtari, aciklama, ad_panel FROM tesisler "
                          "ORDER BY id").fetchall(),
                c.execute("SELECT id, tesis_id, tesis_durumu FROM purchase_orders ORDER BY id").fetchall(), kalem)
    finally:
        c.close()


def _gercek_anahtarlar(db_path):
    """Tohum tipsiz anahtarlı: gerçek yükleme gibi firma + no + tip kimliği."""
    c = sqlite3.connect(db_path)
    for pid, no, tip in c.execute("SELECT id, order_no, order_type FROM purchase_orders").fetchall():
        c.execute("UPDATE purchase_orders SET order_key = ? WHERE id = ?", (siparis_anahtari(no, tip), pid))
    c.commit()
    c.close()


def _oneri(admin, icerik, sayfa):
    pre = admin.post("/api/import/preview", files={"file": ("geri.xlsx", icerik, XLSX)},
                     data={"sheet": sayfa, "baslik_yok": "false"})
    assert pre.status_code == 200, pre.text
    return pre.json()


def _geri_yukle(admin, icerik, sayfa, m):
    r = admin.post("/api/import/apply", files={"file": ("geri.xlsx", icerik, XLSX)},
                   data={"data_type": "orders", "mapping_json": json.dumps(m), "mode": "merge", "replace_onay": "false",
                         "match_key": "order_no", "dry_run": "false", "sheet": sayfa, "header_row": "0"})
    assert r.status_code == 200, r.text
    return r.json()


def _hucreleri_degistir(icerik, degistir):
    """Elle düzenlenmiş dosya: veri sayfasında her satır için `degistir(ilk hücre, Tesis Kodu hücresi, Tesis hücresi)`."""
    wb = openpyxl.load_workbook(io.BytesIO(icerik))
    ws = wb.worksheets[0]
    bas = next(r for r in ws.iter_rows(min_row=1, max_row=5) if any(h.value == "Tesis Kodu" for h in r))
    kol = {h.value: h.column for h in bas}
    for r in range(bas[0].row + 1, ws.max_row + 1):
        degistir(ws.cell(r, 1).value, ws.cell(r, kol["Tesis Kodu"]), ws.cell(r, kol["Tesis"]))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), wb.sheetnames[0]


def test_disa_aktarilan_orders_geri_yuklenince_tesis_kimligi_bozulmaz(kur, db_path):
    """Denk'in kendi orders.xlsx'i (yeni başlıklar + Açıklamalar) geri yüklenir: öneri `tesis_kodu`nu kod sütununa bağlar
    (etikete değil), etiket sütunu tesis adı sayılmaz, "Karışık"/"Tesis atanmamış" hücresi tesis açmaz; firma + kod kimliği,
    tesis adı, siparişin tesisi ve KALEM tesisleri aynen kalır (karışık özet satırı kalem tesisini silmez)."""
    admin, _ = kur("s2")
    icerik = _indir(admin, "/api/export/orders.xlsx")
    sayfa = openpyxl.load_workbook(io.BytesIO(icerik)).sheetnames[0]
    j = _oneri(admin, icerik, sayfa)
    m = j["suggested_mappings"]["orders"]
    assert m["tesis_kodu"] == j["headers"].index("Tesis Kodu"), m
    assert m["company_code"] == j["headers"].index("Firma Kodu"), m
    assert m["tesis_aciklamasi"] is None, m         # ölçüm: `A01 / 01 - Ad` tesis adına eşlenmez
    _gercek_anahtarlar(db_path)
    once = _durum(db_path)
    assert once[2][PO_KARISIK] == [T_A01, T_A02] and once[2][PO_A01_ATN] == [T_A01, None], once[2]   # tohum sınandı
    _geri_yukle(admin, icerik, sayfa, m)
    sonra = _durum(db_path)
    assert sonra[0] == once[0], sonra[0]            # yeni tesis açılmadı; firma + kod + açıklama + panel adı aynı
    assert sonra[1] == once[1], sonra[1]            # siparişin tesisi ve karışık/tek durumu aynı
    assert sonra[2] == once[2], sonra[2]            # kalem tesisleri korundu, karışık sipariş kalemleri tek kaleme inmedi


def test_elle_kod_hucresine_yazilan_etiket_tesis_acmaz(kur, db_path):
    """Kod hücresine elle yazılmış etiket (büyük harf, Türkçe İ dahil) boş muamelesi görür: tesis açılmaz, durum aynı."""
    for deger in (KARISIK_ETIKET, ATANMAMIS_ETIKET, "KARIŞIK", "karışık", "TESİS ATANMAMIŞ", "tesis atanmamış"):
        assert gecerli_anahtar(deger) is None, deger
        assert gecerli_aciklama(deger) is None, deger
    assert gecerli_anahtar("Karışık Tesis") is not None   # gerçek kod etiketi içerse de kod kalır
    admin, _ = kur("s2")
    ham = _indir(admin, "/api/export/orders.xlsx")
    m = _oneri(admin, ham, openpyxl.load_workbook(io.BytesIO(ham)).sheetnames[0])["suggested_mappings"]["orders"]

    def elle(_no, kod, ad):
        if ad.value in (KARISIK_ETIKET, ATANMAMIS_ETIKET):
            kod.value = "KARIŞIK" if ad.value == KARISIK_ETIKET else "TESİS ATANMAMIŞ"

    icerik, sayfa = _hucreleri_degistir(ham, elle)
    _gercek_anahtarlar(db_path)
    once = _durum(db_path)
    _geri_yukle(admin, icerik, sayfa, m)
    assert _durum(db_path) == once


def test_karisik_etiketi_veritabaninda_karisik_olmayan_siparisi_korumaz(kur, db_path):
    """Kalem koruması yalnız gerçekten karışık siparişte: tek tesisli sipariş satırına elle `Karışık` yazılıp kod silinirse
    kod boş kuralı işler (kalem atanmamış); öbür siparişler etkilenmez."""
    admin, _ = kur("s2")
    ham = _indir(admin, "/api/export/orders.xlsx")
    m = _oneri(admin, ham, openpyxl.load_workbook(io.BytesIO(ham)).sheetnames[0])["suggested_mappings"]["orders"]
    c = sqlite3.connect(db_path)
    hedef = c.execute("SELECT order_no FROM purchase_orders WHERE id = ?", (PO_A01,)).fetchone()[0]
    c.close()

    def elle(no, kod, ad):
        if no == hedef:
            kod.value, ad.value = None, KARISIK_ETIKET

    icerik, sayfa = _hucreleri_degistir(ham, elle)
    _gercek_anahtarlar(db_path)
    once = _durum(db_path)
    _geri_yukle(admin, icerik, sayfa, m)
    sonra = _durum(db_path)
    assert sonra[2][PO_A01] == [None], sonra[2]
    assert sonra[2][PO_KARISIK] == once[2][PO_KARISIK], sonra[2]
    assert sonra[0] == once[0], sonra[0]


# ── Teklif tesis süzgeci: teklifin kendi tesisi (Tur 77 KAPI) ─────────

def _teklif_ekrani(c, f):
    r = c.get("/api/quotes/comparisons", params={"f": f, "page_size": 200})
    assert r.status_code == 200, r.text
    return r.json()


def test_siparise_bagsiz_teklif_kendi_tesisiyle_gelir_ekran_excel_ayni(kur):
    """B01 teklifi hiçbir siparişe bağlı değil: eski kural düşürürdü. Ekran ucu ve Excel aynı sayı; öbür tesis gelmez."""
    admin, _ = kur("s2")
    j = _teklif_ekrani(admin, f"tesis:{T_B01}")
    assert j["total"] == 1, j["total"]
    g = j["data"][0]
    assert g["tesis_id"] == T_B01 and g["link_status"] == "no_order", g
    z = j["basis"]["alan_suzgeci"]
    assert z["uygulandi"] is True and z["dusen_grup"] > 0, z
    assert "kendi tesisine" in z["kural"], z
    etiket = _sutun(_indir(admin, "/api/export/quotes.xlsx", f=f"tesis:{T_B01}"), "Tesis")
    assert len(etiket) == j["total"], etiket
    assert all(str(h).startswith("B02 / 01") for h in etiket), etiket


def test_grupta_o_tesisten_bir_teklif_yeter(kur):
    """Grup kuralı: aynı grupta iki tesisin teklifi varsa grup iki süzgeçte de gelir; bağlı sipariş belirlemez."""
    def on(db_path):
        c = sqlite3.connect(db_path)
        c.execute("UPDATE quotes SET tesis_id = ? WHERE id = (SELECT MIN(id) FROM quotes WHERE rfq_no = 'A-RFQ')", (T_A02,))
        c.commit()
        c.close()

    admin, _ = kur("s2", on=on)
    no = "A-TALEP-1"
    a01 = [g for g in _teklif_ekrani(admin, f"tesis:{T_A01}")["data"] if g["internal_req_no"] == no]
    a02 = [g for g in _teklif_ekrani(admin, f"tesis:{T_A02}")["data"] if g["internal_req_no"] == no]
    assert len(a01) == 2, a01      # URUN_A grubu (bir satırı A01) + URUN_ORTAK grubu
    assert len(a02) == 1, a02      # yalnız URUN_A grubu, A02'de tek satırı var


def test_kisitli_kullanici_baska_tesisin_teklifini_almaz(kur):
    _, c = kur("s1")
    for url in ("/api/quotes/comparisons", "/api/export/quotes.xlsx"):
        for t in (T_B01, T_A02):
            assert c.get(url, params={"f": f"tesis:{t}"}).status_code == 403, (url, t)
    j = _teklif_ekrani(c, f"tesis:{T_A01}")
    assert j["total"] >= 1 and all(g["tesis_id"] == T_A01 for g in j["data"]), j["data"]
    assert "GIZLI-T-" not in json.dumps(j["data"], ensure_ascii=False)
    icerik = _indir(c, "/api/export/quotes.xlsx", f=f"tesis:{T_A01}")
    assert len(_sutun(icerik, "Tesis")) == j["total"]
    assert not [h for h in _excel_hucreleri(icerik) if "GIZLI-T-" in h]


def test_nakliye_teklif_dagilimi_teklifin_kendi_tesisine_bakar(kur, db_path):
    """B01 teklifi siparişe bağlı değil: eski kural düşürürdü. Süzgeç satır düzeyinde: aynı talepte A02'ye alınan satır yalnız
    A02 dağılımında sayılır. Süzgeçsiz kapsam değişmez."""
    def on(yol):
        c = sqlite3.connect(yol)
        c.execute("UPDATE quotes SET yukleme_tipi = CASE WHEN tesis_id = ? THEN 'EXW' ELSE 'CIF' END", (T_B01,))
        c.execute("UPDATE quotes SET tesis_id = ? WHERE id = (SELECT MIN(id) FROM quotes WHERE rfq_no = 'A-RFQ')", (T_A02,))
        c.commit()
        c.close()

    admin, _ = kur("s2", on=on)
    c = sqlite3.connect(db_path)
    adet = {t: c.execute("SELECT COUNT(*) FROM quotes WHERE tesis_id = ?", (t,)).fetchone()[0] for t in (T_A01, T_A02, T_B01)}
    toplam = c.execute("SELECT COUNT(*) FROM quotes").fetchone()[0]
    c.close()
    assert min(adet.values()) >= 1, adet

    def dagilim(**q):
        r = admin.get("/api/analytics/nakliye", params=q)
        assert r.status_code == 200, r.text
        return r.json()["teklif_yukleme"]

    for t, n in adet.items():
        ty = dagilim(f=f"tesis:{t}")
        assert ty["teklif"] == n, (t, ty)
        assert "kendi tesisine" in ty["kural"], ty["kural"]
    assert [d["yukleme_tipi"] for d in dagilim(f=f"tesis:{T_B01}")["dagilim"]] == ["EXW"]
    tum = dagilim()
    assert tum["teklif"] == toplam and "kendi tesisine" not in tum["kural"], tum


def _atanmamis_siparis(yol):
    c = sqlite3.connect(yol)
    c.execute("UPDATE order_items SET tesis_id = NULL WHERE order_id = ?", (PO_A01,))
    c.execute("UPDATE purchase_orders SET tesis_id = NULL, tesis_durumu = NULL WHERE id = ?", (PO_A01,))
    c.commit()
    c.close()


@pytest.mark.parametrize("deger", ("VERİ YOK", "veri yok", "A01 / 01", "A01 / 01 - Tesis A Bir"))
def test_veri_yok_ve_tesis_etiketi_kod_sayilmaz(kur, db_path, deger):
    """Dolu kodlarla aynı dosyada kod hücresine yazılan `VERİ YOK` ya da tesis etiketi tesis açmaz, satır atanmamış kalır."""
    assert gecerli_anahtar(deger) is None
    admin, _ = kur("s2", on=_atanmamis_siparis)
    ham = _indir(admin, "/api/export/orders.xlsx")
    m = _oneri(admin, ham, openpyxl.load_workbook(io.BytesIO(ham)).sheetnames[0])["suggested_mappings"]["orders"]
    yazilan = []

    def elle(no, kod, ad):
        if ad.value == ATANMAMIS_ETIKET:
            kod.value = deger
            yazilan.append(no)

    icerik, sayfa = _hucreleri_degistir(ham, elle)
    assert yazilan, "tohumda atanmamış satır yok"
    _gercek_anahtarlar(db_path)
    once = _durum(db_path)
    assert once[2][PO_A01] == [None], once[2]
    _geri_yukle(admin, icerik, sayfa, m)
    assert _durum(db_path) == once


def test_tesis_kodu_sutunu_silinmis_dosyada_etiket_hayalet_tesis_acmaz(kur, db_path):
    """Tesis Kodu sütunu yok, tesis_kodu Tesis (etiket) sütununa eşli: hiçbir hücre kod sayılmaz, tesis açılmaz, atanmamış kalem atanmamış kalır."""
    assert gecerli_anahtar("A1/01") is not None     # boşluksuz bölü gerçek kod olabilir, etiket biçimi değil
    assert gecerli_anahtar("VERİ YOK KOD") is not None
    admin, _ = kur("s2", on=_atanmamis_siparis)
    ham = _indir(admin, "/api/export/orders.xlsx")
    sayfa = openpyxl.load_workbook(io.BytesIO(ham)).sheetnames[0]
    j = _oneri(admin, ham, sayfa)
    m = dict(j["suggested_mappings"]["orders"], tesis_kodu=j["headers"].index("Tesis"))
    _gercek_anahtarlar(db_path)
    once = _durum(db_path)
    j = _geri_yukle(admin, ham, sayfa, m)
    sonra = _durum(db_path)
    assert sonra[0] == once[0], sonra[0]
    assert sonra[2][PO_A01] == [None], sonra[2]
    assert j["quality"]["tesis_kolonu_bos"]["fields"] == {"tesis_kodu": 1}


# ── Tur 77 P8: hazır rapor ve kurucu Excel'i (Firma · Tesis Kodu · Tesis; atanmamış/karışıkta kod boş) ─────────────

GENEL_TOPLAM = "Genel toplam (tüm kayıtlar, ekran)"


def _tablo(icerik, degerli=False):
    """Veri sayfası → (başlıklar, satırlar). Başlık: varsa bilgi satırından sonra ilk çok hücreli satır.
    `degerli`: Toplam formülünün metni değil hesaplanmış değeri."""
    wb = EY.kitap(icerik, degerli=degerli)
    ws = next(w for w in wb.worksheets if w.title not in ("Dayanak", "Açıklamalar"))
    satirlar = [list(s) for s in ws.iter_rows(values_only=True)]
    i = next(n for n, s in enumerate(satirlar) if sum(v is not None for v in s) >= 2)
    return satirlar[i], [s for s in satirlar[i + 1:] if any(v is not None for v in s)]


def _sizinti_yok(icerik):
    return not [h for h in _excel_hucreleri(icerik) if any(g in h for g in GIZLI)]


def _sutunlu(baslik, satirlar, *adlar):
    idx = [baslik.index(a) for a in adlar]
    return [tuple(s[i] for i in idx) for s in satirlar]


def _sutunsuz(baslik, satirlar, *adlar):
    disari = {baslik.index(a) for a in adlar}
    return [[v for i, v in enumerate(s) if i not in disari] for s in satirlar]


def _veri_satirlari(satirlar):
    return [s for s in satirlar if s[0] not in ("Toplam", GENEL_TOPLAM)]


def _hazir_tablo(c, rid):
    return _tablo(_indir(c, f"/api/raporlar/hazir/{rid}.xlsx"))


def _genis_veri(db_path):
    _faturali(db_path)
    _p8_veri(db_path)


# Firma sütunu taşıyan tüm tesisli hazır raporlar: yeni rapor buraya kendiliğinden girer
FIRMALI_RAPOR = sorted(rid for rid, r in H.RAPOR.items()
                       if r.tablo and {"firma", "tesis"} <= {s.anahtar for s in r.tablo.sutunlar})


def test_firmali_rapor_listesi_bos_degil():
    assert len(FIRMALI_RAPOR) >= 4, FIRMALI_RAPOR


@pytest.mark.parametrize("rid", FIRMALI_RAPOR)
def test_hazir_excel_firma_tesis_kodu_tesis_sirasi(kur, rid):
    admin, _ = kur("s1", on=_genis_veri)
    baslik, _satirlar = _hazir_tablo(admin, rid)
    i = baslik.index("Firma")
    assert baslik[i:i + 3] == ["Firma", "Tesis Kodu", "Tesis"], (rid, baslik)


@pytest.mark.parametrize("rid,on", [("geciken-acik", _gecikmis), ("onayi-eksik", _yer_tutucu), ("acik-gecikme", _gecikmis)])
def test_hazir_excel_kapi_kapaliyken_sutun_yok_satir_ayni(kur, db_path, rid, on):
    admin, _ = kur("s1", on=on)
    b_acik, s_acik = _hazir_tablo(admin, rid)
    assert b_acik.index("Tesis Kodu") + 1 == b_acik.index("Tesis"), b_acik
    assert s_acik
    _kapat(db_path)
    b_kapali, s_kapali = _hazir_tablo(admin, rid)
    assert "Tesis Kodu" not in b_kapali and "Tesis" not in b_kapali, b_kapali
    assert _sutunsuz(b_acik, [b_acik], "Tesis Kodu", "Tesis")[0] == b_kapali
    # Toplam formülünün harfi iki sütun kayar (beklenen): ayrı sınanır, `test_hazir_excel_toplam_satiri_kaymaz`
    assert _sutunsuz(b_acik, _veri_satirlari(s_acik), "Tesis Kodu", "Tesis") == _veri_satirlari(s_kapali)


def test_hazir_excel_kalem_raporu_kod_ve_etiket(kur):
    admin, _ = kur("s1", on=_gecikmis)
    baslik, satirlar = _hazir_tablo(admin, "geciken-acik")
    cift = {t: k for k, t in _sutunlu(baslik, _veri_satirlari(satirlar), "Tesis Kodu", "Tesis")}
    assert cift[E_A01] == "01" and cift[E_A02] == "02"
    assert cift[ATANMAMIS_ETIKET] is None


def test_hazir_excel_karisik_ve_atanmamis_baslikta_kod_bos(kur):
    admin, _ = kur("s1", on=_yer_tutucu)
    baslik, satirlar = _hazir_tablo(admin, "onayi-eksik")
    cift = {t: k for k, t in _sutunlu(baslik, _veri_satirlari(satirlar), "Tesis Kodu", "Tesis")}
    assert cift[KARISIK_ETIKET] is None and cift[ATANMAMIS_ETIKET] is None
    assert cift[E_A01] == "01"


def test_hazir_excel_cok_tesisli_hucrede_kod_bos(kur):
    admin, _ = kur("s1", on=_gecikmis)
    baslik, satirlar = _hazir_tablo(admin, "acik-gecikme")
    coklu = [k for k, t in _sutunlu(baslik, _veri_satirlari(satirlar), "Tesis Kodu", "Tesis") if t and " · " in t]
    assert coklu and set(coklu) == {None}


def test_hazir_excel_toplam_satiri_kaymaz(kur):
    """Toplam formülü iki yeni sütundan sonra da kendi sütununu toplar; Tesis hücreleri boş."""
    admin, _ = kur("s1", on=_gecikmis)
    icerik = _indir(admin, "/api/raporlar/hazir/acik-gecikme.xlsx")
    baslik, satirlar = _tablo(icerik)
    veri = _veri_satirlari(satirlar)
    toplam = next(s for s in satirlar if s[0] == "Toplam")
    harf = openpyxl.utils.get_column_letter(baslik.index("Kalem") + 1)
    kalem = baslik.index("Kalem")
    assert toplam[kalem] == f"=SUBTOTAL(109,{harf}2:{harf}{1 + len(veri)})"
    degerli = next(s for s in _tablo(icerik, degerli=True)[1] if s[0] == "Toplam")
    assert degerli[kalem] == sum(s[kalem] for s in veri)     # hesaplanmış değer kendi sütununun toplamı
    assert toplam[baslik.index("Tesis Kodu")] is None and toplam[baslik.index("Tesis")] is None
    genel = next(s for s in satirlar if s[0] == GENEL_TOPLAM)
    assert genel[baslik.index("Açık TL")] == pytest.approx(sum(s[baslik.index("Açık TL")] for s in veri))


@pytest.mark.parametrize("rid,on", [("geciken-acik", _gecikmis), ("acik-gecikme", _gecikmis), ("acik-yaklasan", None)])
def test_hazir_excel_kisitli_kullanicida_kapsam_disi_yok(kur, rid, on):
    _, izleyici = kur("s1", on=on)
    icerik = _indir(izleyici, f"/api/raporlar/hazir/{rid}.xlsx")
    assert _sizinti_yok(icerik), rid
    baslik, satirlar = _tablo(icerik)
    assert {k for k, _t in _sutunlu(baslik, satirlar, "Tesis Kodu", "Tesis")} <= {"01", None}, rid


@pytest.mark.parametrize("rid", ["aylik-harcama", "kategori-tedarikci", "talepci"])
def test_hazir_excel_motor_varyantli_rapor_kirilmaz(kur, rid):
    admin, _ = kur("s1")
    _indir(admin, f"/api/raporlar/hazir/{rid}.xlsx")


def _kurucu(c, sirala=None, **tanim):
    q = {"tanim": json.dumps(tanim)}
    if sirala:
        q["sirala"] = sirala
    return _indir(c, "/api/raporlar/excel", **q)


TESISLI_TANIM = [
    {"taban": "siparis", "olculer": ["harcama"]},
    {"taban": "teklif", "olculer": ["teklif_tutari"]},
    {"taban": "talep", "olculer": ["talep_sayisi"]},
    {"taban": "kalem", "gruplar": ["firma"], "olculer": ["harcama"]},
    {"taban": "tesis", "olculer": ["harcama"]},
]


@pytest.mark.parametrize("tanim", TESISLI_TANIM, ids=lambda t: t["taban"])
def test_kurucu_excel_firma_tesis_kodu_tesis_sirasi(kur, tanim):
    admin, _ = kur("s1")
    baslik, satirlar = _tablo(_kurucu(admin, **tanim))
    i = baslik.index("Firma")
    assert baslik[i:i + 3] == ["Firma", "Tesis Kodu", "Tesis"], baslik
    assert all(len(s) == len(baslik) for s in satirlar)


@pytest.mark.parametrize("tanim", [t for t in TESISLI_TANIM if t["taban"] != "tesis"], ids=lambda t: t["taban"])
def test_kurucu_excel_kapi_kapaliyken_sutun_yok_satir_ayni(kur, db_path, tanim):
    admin, _ = kur("s1")
    # Toplam formülünün harfi Tesis sütunlarıyla kayar: karşılaştırılan hesaplanmış DEĞERDİR (sayılar aynı kalmalı)
    b_acik, s_acik = _tablo(_kurucu(admin, **tanim), degerli=True)
    _kapat(db_path)
    b_kapali, s_kapali = _tablo(_kurucu(admin, **tanim), degerli=True)
    assert "Tesis Kodu" not in b_kapali and "Tesis" not in b_kapali, b_kapali
    assert _sutunsuz(b_acik, s_acik, "Tesis Kodu", "Tesis") == s_kapali


@pytest.mark.parametrize("tanim", TESISLI_TANIM, ids=lambda t: t["taban"])
def test_kurucu_excel_kisitli_kullanicida_kapsam_disi_yok(kur, tanim):
    _, izleyici = kur("s1")
    icerik = _kurucu(izleyici, **tanim)
    assert _sizinti_yok(icerik), tanim
    baslik, satirlar = _tablo(icerik)
    hucre = _sutunlu(baslik, satirlar, "Tesis Kodu", "Tesis")
    assert {k for k, _t in hucre} <= {"01", None}, hucre
    assert {t for _k, t in hucre} <= {E_A01, KARISIK_ETIKET, None}, hucre       # Toplam ve grup satırında None


def _satirin_tesisi(baslik, satirlar, isaret, etiket="Tesis"):
    """`isaret` hücresini taşıyan satırların (Tesis Kodu, etiket) çiftleri."""
    return {c for s, c in zip(satirlar, _sutunlu(baslik, satirlar, "Tesis Kodu", etiket)) if isaret in s}


def test_kurucu_excel_siparis_tek_karisik_atanmamis(kur):
    admin, _ = kur("s1")
    baslik, satirlar = _tablo(_kurucu(admin, taban="siparis", olculer=["harcama"]))
    assert _satirin_tesisi(baslik, satirlar, "A-SIPARIS-1") == {("01", E_A01)}
    assert _satirin_tesisi(baslik, satirlar, "A-SIPARIS-KARISIK") == {(None, KARISIK_ETIKET)}
    assert _satirin_tesisi(baslik, satirlar, "GIZLI-T-ATN-SIP") == {(None, ATANMAMIS_ETIKET)}


def test_kurucu_excel_kalem_kendi_tesisinde_karisik_yok(kur):
    admin, _ = kur("s1")
    baslik, satirlar = _tablo(_kurucu(admin, taban="kalem", gruplar=["firma"], olculer=["harcama"]))
    assert _satirin_tesisi(baslik, satirlar, "A-SIPARIS-KARISIK") == {("01", E_A01), ("02", E_A02)}
    assert _satirin_tesisi(baslik, satirlar, "GIZLI-T-ATN-SIP") == {(None, ATANMAMIS_ETIKET)}
    assert KARISIK_ETIKET not in {t for _k, t in _sutunlu(baslik, satirlar, "Tesis Kodu", "Tesis")}


def test_kurucu_excel_teklif_tek_ve_atanmamis(kur):
    admin, _ = kur("s1")
    baslik, satirlar = _tablo(_kurucu(admin, taban="teklif", olculer=["teklif_tutari"]))
    assert _satirin_tesisi(baslik, satirlar, "A-TALEP-1") == {("01", E_A01)}
    assert _satirin_tesisi(baslik, satirlar, "GIZLI-T-A02-TALEP") == {("02", E_A02)}
    assert _satirin_tesisi(baslik, satirlar, "GIZLI-T-ATN-TALEP") == {(None, ATANMAMIS_ETIKET)}


def _kalemsiz_talep(db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO requisitions(id, req_no, company_id, product_id, quantity, unit, request_date, requestor, dept, req_type, "
              "tesis_id, tesis_durumu, tesis_kaynak) VALUES (5, 'UYD-KALEMSIZ', 1, 1, 1, 'AD', '2025-02-25', 'Ali', 'Uretim', 'Normal', "
              f"{T_A01}, 'tek', 'dosya')")
    c.commit()
    c.close()


def test_kurucu_excel_talep_kalemli_kalemsiz_atanmamis(kur):
    admin, _ = kur("s1", on=_kalemsiz_talep)
    baslik, satirlar = _tablo(_kurucu(admin, taban="talep", olculer=["talep_sayisi"]))
    assert _satirin_tesisi(baslik, satirlar, "A-TALEP-1") == {("01", E_A01)}
    assert _satirin_tesisi(baslik, satirlar, "UYD-KALEMSIZ") == {("01", E_A01)}
    assert _satirin_tesisi(baslik, satirlar, "GIZLI-T-ATN-TALEP") == {(None, ATANMAMIS_ETIKET)}


def test_kurucu_excel_tesis_tabani_yalniz_kod_eklenir(kur):
    admin, _ = kur("s1")
    baslik, satirlar = _tablo(_kurucu(admin, taban="tesis", olculer=["harcama"]))
    assert baslik.count("Tesis") == 1
    cift = {t: k for k, t in _sutunlu(baslik, _veri_satirlari(satirlar), "Tesis Kodu", "Tesis")}
    assert cift[E_A01] == "01" and cift[E_A02] == "02" and cift[ATANMAMIS_ETIKET] is None


def test_kurucu_excel_grup_ve_toplam_satiri_kaymaz(kur):
    admin, _ = kur("s1")
    icerik = _kurucu(admin, taban="siparis", gruplar=["tedarikci"], olculer=["harcama"])
    baslik, satirlar = _tablo(icerik, degerli=True)
    assert all(len(s) == len(baslik) for s in satirlar)
    f, k, t = baslik.index("Firma"), baslik.index("Tesis Kodu"), baslik.index("Tesis")
    wb = EY.kitap(icerik, degerli=True)
    assert list(EY.basliklar(wb["Ara toplamlar"])) == baslik           # ara toplam aynı sütunlarla ayrı sayfada
    gruplar = [list(s) for s in EY.ara_toplamlar(wb)]
    toplam = next(s for s in satirlar if s[0] == "Toplam")
    assert gruplar and all("ara toplam" in str(s[0]) for s in gruplar)
    assert not [s for s in satirlar if "ara toplam" in str(s[0])], "ara toplam veri sayfasında kalmamalı"
    for s in [*gruplar, toplam]:
        assert s[f] is None and s[k] is None and s[t] is None, s
    veri = [s for s in satirlar if s not in gruplar and s is not toplam]
    assert {s[f] for s in veri} <= {"Firma A", "GIZLI-T-B01-FIRMA"} and all(s[t] for s in veri)
    assert toplam[-1] == sum(s[-1] for s in veri)           # kayıt sayısı son sütunda kaldı


def test_kurucu_excel_tesis_grubu_ayni_baslik_iki_kez_olmaz(kur):
    admin, _ = kur("s1")
    baslik, satirlar = _tablo(_kurucu(admin, taban="kalem", gruplar=["firma", "tesis"], olculer=["harcama"]))
    assert baslik.count("Tesis") == 1 and "Tesis (satır)" in baslik and "Tesis Kodu" in baslik
    assert all(len(s) == len(baslik) for s in satirlar)
    assert _satirin_tesisi(baslik, satirlar, "GIZLI-T-ATN-SIP", "Tesis (satır)") == {(None, ATANMAMIS_ETIKET)}


def test_kurucu_excel_sirali_listede_tesis_kendi_satirinda(kur):
    """Sıralı Excel (grup satırı yok, liste yeniden dizilir): hücre yine satırın kaydına aittir."""
    admin, _ = kur("s1")
    baslik, satirlar = _tablo(_kurucu(admin, sirala="s_siparis_no:desc", taban="siparis", gruplar=["tedarikci"], olculer=["harcama"]))
    assert not [s for s in satirlar if "ara toplam" in str(s[0])]
    assert _satirin_tesisi(baslik, satirlar, "A-SIPARIS-1") == {("01", E_A01)}
    assert _satirin_tesisi(baslik, satirlar, "A-SIPARIS-KARISIK") == {(None, KARISIK_ETIKET)}


def test_kurucu_excel_firma_sutunsuz_ya_da_firma_tabani_degismez(kur):
    """Firma tabanı satırı tek tesise inmez, kalem tabanında firma sütunu yok: Tesis sütunu eklenmez."""
    admin, _ = kur("s1")
    for tanim in ({"taban": "firma", "olculer": ["harcama"]}, {"taban": "kalem", "olculer": ["harcama"]}):
        baslik, _satirlar = _tablo(_kurucu(admin, **tanim))
        assert "Tesis Kodu" not in baslik and "Tesis" not in baslik, (tanim, baslik)
