"""Tur 77 denetim paketi: panel Excel'i geri yüklenince kalem tesisi sessizce bozulmaz, korunamayan sayıyla söylenir ("korundu"
yalnız ölçüm doğrularsa yazılır); değiştirme (replace) dosyayı doğruluk kaynağı sayar ama kaybı sayar; yeniden eşleme aynı özet
korumasını alır; ekran Excel'inde karışık/atanmamış kod hücresi boş; etiket biçimli kod "boş" denmez; yer tutucular Türkçe
katlamalı. Yalnız uydurma fixture."""
import io
import json
import os
import re
import sqlite3

import openpyxl
import pytest

from app.routers.export import BOS_HUCRE, EkranTablosu, TesisHucre, _ekran_satirlari
from app.services import importer as IMP
from app.services.tesis import (ATANMAMIS_ETIKET, KARISIK_ETIKET, etiket_bicimi_mi, gecerli_aciklama, gecerli_anahtar,
                                karisik_etiketi_mi, yer_tutucu_mu)
from tests.test_t11d_yeniden_esleme import _esle, _xlsx, _yukle as _dosya_yukle
from tests.test_tesis_cekirdek import SIPARIS_BASLIK, SIPARIS_TESISLI_ESLEME, TESIS_BASLIK, _s, _sor, _yukle
from tests.test_tesis_excel import (XLSX, _durum, _gercek_anahtarlar, _geri_yukle, _hucreleri_degistir, _indir, _oneri,
                                    _sutun)
from tests.test_tesis_kirilim import _analiz_tohumu, _hucreler
from tests.test_tesis_yetki_cekirdek import _seed
from tests.test_tesis_yetki_detektor import PO_KARISIK, T_A01, T_A02, kur  # noqa: F401

SIPARISLER = "/api/export/orders.xlsx"


def _kalem(db_path):
    """Sipariş numarası → kalem tesisleri (değiştirmede sipariş kimliği değişir, numara kalır)."""
    out = {}
    for no, t in _sor(db_path, "SELECT po.order_no, oi.tesis_id FROM order_items oi JOIN purchase_orders po "
                               "ON po.id = oi.order_id ORDER BY po.id, oi.id"):
        out.setdefault(no, []).append(t)
    return out


def _no(db_path, sid):
    return _sor(db_path, f"SELECT order_no FROM purchase_orders WHERE id = {int(sid)}")[0][0]


def _panel_dosyasi(admin, db_path, **q):
    """Denk'in orders.xlsx'i + önerilen eşleme; `tesis_kodu` kod sütununa bağlı."""
    icerik = _indir(admin, SIPARISLER, **q)
    sayfa = openpyxl.load_workbook(io.BytesIO(icerik)).sheetnames[0]
    j = _oneri(admin, icerik, sayfa)
    m = j["suggested_mappings"]["orders"]
    assert m["tesis_kodu"] == j["headers"].index("Tesis Kodu"), m
    _gercek_anahtarlar(db_path)
    return icerik, sayfa, m


def _degistir(admin, icerik, sayfa, m):
    r = admin.post("/api/import/apply", files={"file": ("geri.xlsx", icerik, XLSX)},
                   data={"data_type": "orders", "mapping_json": json.dumps(m), "mode": "replace", "replace_onay": "true",
                         "match_key": "order_no", "dry_run": "false", "sheet": sayfa, "header_row": "0"})
    assert r.status_code == 200, r.text
    return r.json()


def _ornekler(j, kategori):
    return " | ".join(str(e["value"]) for e in j["quality"][kategori]["examples"])


# ── Madde 1: kod hücrelerinin tamamı boş panel Excel'i ─────────────────────────────────────────────────────────────

def test_tum_kod_hucreleri_bos_karisik_dosya_kalem_tesisini_korur(kur, db_path):
    admin, _ = kur("s2")
    icerik, sayfa, m = _panel_dosyasi(admin, db_path, secim=f"siparis:{PO_KARISIK}")
    assert set(_sutun(icerik, "Tesis")) == {KARISIK_ETIKET} and set(_sutun(icerik, "Tesis Kodu") or [None]) == {None}
    once = _durum(db_path)
    assert once[2][PO_KARISIK] == [T_A01, T_A02], once[2]              # tohum sınandı
    j = _geri_yukle(admin, icerik, sayfa, m)
    sonra = _durum(db_path)
    assert sonra[2] == once[2], sonra[2]                               # iki kalem iki tesis, tek kaleme inmedi
    assert sonra[1] == once[1], sonra[1]                               # karışık işareti durur
    assert "tesis_korunamadi" not in j["quality"]
    assert "2 kalemin tesisi korundu" in _ornekler(j, "tesis_kolonu_bos")


def _etiket_basligini_kaldir(icerik):
    wb = openpyxl.load_workbook(io.BytesIO(icerik))
    ws = wb.worksheets[0]
    bas = next(r for r in ws.iter_rows(min_row=1, max_row=5) if any(h.value == "Tesis" for h in r))
    next(h for h in bas if h.value == "Tesis").value = "Notlar"
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_etiket_sutunu_yoksa_kayip_sayiyla_soylenir_korundu_yazilmaz(kur, db_path):
    """Dosya panel Excel'i olarak tanınamıyor: kalem tesisi korunamaz. Bu yalan söylenmez, kaç kalem olduğu yazılır."""
    admin, _ = kur("s2")
    icerik, sayfa, m = _panel_dosyasi(admin, db_path, secim=f"siparis:{PO_KARISIK}")
    j = _geri_yukle(admin, _etiket_basligini_kaldir(icerik), sayfa, m)
    assert _durum(db_path)[2][PO_KARISIK] == [None]
    assert j["quality"]["tesis_korunamadi"]["fields"] == {"order_items": 2}
    assert "korundu" not in _ornekler(j, "tesis_kolonu_bos")


def test_atanmamis_etiketli_tum_bos_dosya_kayip_yazmaz(kur, db_path):
    admin, _ = kur("s2")
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET tesis_id = NULL WHERE order_id = ?", (PO_KARISIK,))
    c.execute("UPDATE purchase_orders SET tesis_id = NULL, tesis_durumu = NULL WHERE id = ?", (PO_KARISIK,))
    c.commit()
    c.close()
    icerik, sayfa, m = _panel_dosyasi(admin, db_path, secim=f"siparis:{PO_KARISIK}")
    assert set(_sutun(icerik, "Tesis")) == {ATANMAMIS_ETIKET}
    j = _geri_yukle(admin, icerik, sayfa, m)
    assert "tesis_korunamadi" not in j["quality"]
    assert set(_durum(db_path)[2][PO_KARISIK]) == {None}


def test_ekran_metinleri_korundu_ve_kosulsuz_bos_demez():
    yol = os.path.join(os.path.dirname(__file__), "..", "web", "src", "pages", "iceriAktar", "veri.ts")
    with open(yol, encoding="utf-8") as f:
        metin = f.read()
    for k in ("tesis_kolonu_bos", "tesis_firma_bos"):
        satir = re.search(rf"^\s*{k}: '(.*)',$", metin, re.M).group(1)
        assert "korundu" not in satir and "boş" not in satir, satir


# ── Madde 2: değiştirme (replace) ─────────────────────────────────────────────────────────────────────────────────

def test_degistirme_dosyayi_kaynak_sayar_kaybi_sayar(kur, db_path):
    admin, _ = kur("s2")
    icerik, sayfa, m = _panel_dosyasi(admin, db_path)
    once = _kalem(db_path)
    no = _no(db_path, PO_KARISIK)
    assert once[no] == [T_A01, T_A02]
    j = _degistir(admin, icerik, sayfa, m)
    sonra = _kalem(db_path)
    assert sonra[no] == [None]                                         # davranış kalır: dosya doğruluk kaynağı
    beklenen = sum(1 for k, v in once.items() if k in sonra and not any(sonra[k]) for t in v if t is not None)
    assert beklenen >= 2 and j["quality"]["tesis_korunamadi"]["fields"] == {"order_items": beklenen}
    assert no in _ornekler(j, "tesis_korunamadi")


def test_degistirme_tum_kod_bos_karisikta_tesis_uydurmaz(kur, db_path):
    """Kodlar tamamen boş değiştirme: kalemler silinip açılır, özet satırı sırayla ilk kalemin tesisini ALMAZ; kayıp sayılır."""
    admin, _ = kur("s2")
    icerik, sayfa, m = _panel_dosyasi(admin, db_path, secim=f"siparis:{PO_KARISIK}")
    no = _no(db_path, PO_KARISIK)
    j = _degistir(admin, icerik, sayfa, m)
    assert _kalem(db_path)[no] == [None]
    assert j["quality"]["tesis_korunamadi"]["fields"] == {"order_items": 2}


# ── Madde 3: yeniden eşleme ────────────────────────────────────────────────────────────────────────────────────────

_YE_BASLIK = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Ödeme Koşulu", "Tesis Kodu", "Tesis"]
_YE_ILK = {"order_no": 0, "company_code": 1, "supplier_name": 2, "tesis_kodu": 4}


@pytest.mark.parametrize("ek_satir", ([], [["S-2", "A01", "Uyd Ted", "60 gün", "01", "A01 / 01"]]),
                         ids=("tum_kod_bos", "baska_satir_kodlu"))
def test_yeniden_esleme_karisik_ozet_satirini_korur(admin_client, db_path, ek_satir):
    _yukle(admin_client, [_s("S-1", "A01", "U1", "01", ""), _s("S-1", "A01", "U2", "02", ""), _s("S-2", "A01", "U9", "01", "")],
           SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    once = _kalem(db_path)
    assert len(set(once["S-1"])) == 2 and None not in once["S-1"]
    veri = _xlsx(_YE_BASLIK, [["S-1", "A01", "Uyd Ted", "30 gün", None, KARISIK_ETIKET], *ek_satir])
    rid = _dosya_yukle(admin_client, veri, _YE_ILK)["import_run_id"]
    assert _kalem(db_path)["S-1"] == once["S-1"]                       # birleştirme korudu
    r = _esle(admin_client, rid, dict(_YE_ILK, payment_terms=3), dry_run=False)
    assert r.status_code == 200, r.text
    assert _sor(db_path, "SELECT payment_terms, tesis_durumu FROM purchase_orders WHERE order_no = 'S-1'") == [("30 gün", "karisik")]
    assert _kalem(db_path)["S-1"] == once["S-1"]                       # yeniden eşleme de


# ── Madde 6: ekran Excel'i ─────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("yol,q", (("/api/export/mali-isler.xlsx", {}), ("/api/export/portfoy.xlsx", {}),
                                   ("/api/export/risk.xlsx", {"sekme": "yogunlasma"})))
def test_ekran_excelinde_karisik_kod_hucresi_bos(admin_client, db_path, yol, q):
    _seed(db_path)
    _analiz_tohumu(db_path, doviz=True)
    karisik = 0
    for satirlar in _hucreler(admin_client.get(yol, params=q)).values():
        bas = next((s for s in satirlar if "Tesis Kodu" in s), None)
        if bas is None:
            continue
        k = bas.index("Tesis Kodu")
        for s in satirlar[satirlar.index(bas) + 1:]:
            assert s[k + 1] != BOS_HUCRE or s[k] == BOS_HUCRE, s       # "veri yok" yalnız tesis bilgisi hiç yoksa, ikisi birden
            if s[k + 1] in (KARISIK_ETIKET, ATANMAMIS_ETIKET):
                karisik += 1
                assert s[k] is None, s
    assert karisik                                                     # açık kapı ve karışık satır sınandı


def test_ekran_tablosu_atanmamis_ve_karisik_tek_tek():
    T = TesisHucre.__new__(TesisHucre)
    T.acik, T.etiket, T.kod, T.etiket_kod = True, {7: "A01 / 01"}, {7: "01"}, {"A01 / 01": "01"}
    tablo = T.tablo(EkranTablosu("S", [("Firma", "text", 10, lambda r: r["firma"])], [
        {"firma": "F", "tesis_id": 7},
        {"firma": "F", "tesis_id": None, "tesis_durumu": "karisik"},
        {"firma": "F", "tesis_id": None},
        {"firma": "F", "tesis_kirilimi": [{"tesis_id": None}]},
        {"firma": "F", "tesis_kirilimi": [{"tesis_id": 7}, {"tesis_id": None}]},
        {"firma": "F"}]))
    assert [s[1:] for s in _ekran_satirlari(tablo)] == [
        ["01", "A01 / 01"], [None, KARISIK_ETIKET], [None, ATANMAMIS_ETIKET], [None, ATANMAMIS_ETIKET],
        [None, KARISIK_ETIKET], [BOS_HUCRE, BOS_HUCRE]]


# ── Madde 7: etiket biçimli kod ────────────────────────────────────────────────────────────────────────────────────

def test_sutunun_tamami_etiket_bicimi_bos_denmez_sayi_soylenir(kur, db_path):
    admin, _ = kur("s2")
    icerik, sayfa, m = _panel_dosyasi(admin, db_path)
    degisen, _ = _hucreleri_degistir(icerik, lambda _ilk, kod, _t: setattr(kod, "value", "ANK / 01"))
    n = len(_sutun(degisen, "Tesis Kodu"))
    once = _durum(db_path)
    j = _geri_yukle(admin, degisen, sayfa, m)
    assert _durum(db_path)[0] == once[0]                               # kural kalır: panel etiketi kod sanılmaz, tesis açılmaz
    assert j["quality"]["tesis_kolonu_bos"]["fields"] == {"tesis_kodu": 1}
    gerekce = j["quality"]["tesis_kolonu_bos"]["examples"][0]["value"]
    assert gerekce.startswith(f"{n} satır tesis etiketi biçiminde") and "boş" not in gerekce, gerekce


def test_kolon_gerekcesi_turleri_ayri_sayar():
    satirlar = [["A / 1"], ["B / 2"], ["N/A"], [None], [""], [None]]
    assert IMP._tesis_kolon_gerekcesi([*satirlar[:3], ["x"]], 0).startswith("2 satır tesis etiketi")
    # tamamen boş satır sayılmaz; öbür sütunu dolu, kodu boş satır sayılır
    assert IMP._tesis_kolon_gerekcesi([["", "dolu"], [None, "dolu"], ["", ""]], 0) == "2 satır boş"
    assert IMP._tesis_kolon_gerekcesi(satirlar, 0).endswith("1 satır yer tutucu ya da geçersiz kod")
    assert etiket_bicimi_mi("A / 1") and not etiket_bicimi_mi("A/1") and not etiket_bicimi_mi(None)


# ── Madde 8: Türkçe katlama ────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("deger", ("Karisik", "KARISIK", "karışık ", "KARIŞIK", "Karışık", "Tesis atanmamis", "TESIS ATANMAMIS",
                                   "Tesis  atanmamış", "Atanmamış", "ATANMAMIS", "atanmamis", "Veri yok", "VERI YOK", "BOŞ", "BOS"))
def test_yer_tutucu_turkce_katlamali_reddedilir(deger):
    assert yer_tutucu_mu(deger), deger
    assert gecerli_anahtar(deger) is None, deger
    assert gecerli_aciklama(deger) is None, deger


@pytest.mark.parametrize("deger", ("01", "A1/01", "Fabrika", "KARS", "Kaşık", "ATANMIS", "Veri", "Tesis"))
def test_gercek_kod_yer_tutucu_sayilmaz(deger):
    assert gecerli_anahtar(deger) is not None, deger


@pytest.mark.parametrize("deger,beklenen", (("Karisik", True), ("KARISIK", True), ("karışık ", True), (KARISIK_ETIKET, True),
                                            ("Kaşık", False), (None, False), ("", False), (ATANMAMIS_ETIKET, False)))
def test_karisik_etiketi_ayni_katlamayla(deger, beklenen):
    assert karisik_etiketi_mi(deger) is beklenen


@pytest.mark.parametrize("deger", ("Karisik", "KARISIK", "Tesis atanmamis", "Atanmamış"))
def test_kod_hucresindeki_etiket_yazimlari_hayalet_tesis_acmaz(kur, db_path, deger):
    admin, _ = kur("s2")
    icerik, sayfa, m = _panel_dosyasi(admin, db_path)
    once = _durum(db_path)[0]
    degisen, _ = _hucreleri_degistir(icerik, lambda _ilk, kod, _t: setattr(kod, "value", deger) if kod.value is None else None)
    _geri_yukle(admin, degisen, sayfa, m)
    assert _durum(db_path)[0] == once


# ── Ölçüm kuralı ───────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("once,sonra,beklenen", (
    ([1, 2], [None], 2),         # karışık özet satırıyla silindi
    ([1, 2], [1, 2], 0),
    ([1, 1], [1], 0),            # kapsam dışı: tek tesisli özet satırı, tesis duruyor
    ([1, 2], [1], 0),            # dosya kalemi kaldırdı, atanmamış yok
    ([1, 2], [1, None], 1),
    ([1, None], [None], 1),
    ([1, 1], [1, None], 1),      # tesis siparişte duruyor ama bir kalem boşaldı
    ([1], [1, None], 0),         # yeni kalem boş geldi, eski kalem duruyor
    ([1, 2], [None, None, None], 2),     # kalem arttı ama iki tesis de gitti
    ([1], [2], 0),               # kod değişti: atanmamış kalmadı, veri dosyadan
))
def test_kayip_kurali(once, sonra, beklenen):
    assert IMP.SiparisTesisOlcumu._kayip(once, sonra) == beklenen
