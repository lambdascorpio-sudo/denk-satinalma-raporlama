"""Tur 63-K — DOGRULAMA-63-SON B2 + B3 GENEL ALTIN TESTİ: dışa aktarılan her liste Excel'i içe aktarmaya geri yüklenince
eşleme önerisi KISA BAŞLIK ÖNCESİYLE (main: başlık = tam ad) BİREBİR aynı.

Kâhin: aynı uç iki kez dışa aktarılır — (1) bugünkü hâli (kısa başlık + "Açıklamalar" sayfası), (2) kısaltma kapalı
(TF.Sutun.kisa = ad, liste/ekran kısaltıcısı kimlik) = main'in başlıkları. İkisi /api/import/preview'e veri sayfası
seçilerek yüklenir; `suggested_mappings` (tüm veri türleri) + `suspect_mappings` + tür önerisi aynı olmalı.
Tarama GENEL: katalogdaki her liste ucu sütun SEÇİMLİ (katalogdaki tüm sütunlar) ve SEÇİMSİZ; Risk (her sekme) ve
Keşfet seçimsiz. B3: seçimsiz Excel'in de başlıkları ≤ KISA_EN_COK ve kısaltılan her başlığın tam adı Açıklamalar'da.
Veriler UYDURMA (tohum test_t63f_haric_tutma)."""
import io

import openpyxl
import pytest

from app.services import kisaltmalar as KS
from tests import excel_yardim as EY
from tests.test_t63f_haric_tutma import _tohum

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
LISTE = {"orders.xlsx": "siparisler", "order-items.xlsx": "kalemler", "suppliers.xlsx": "tedarikciler",
         "products.xlsx": "urunler", "quotes.xlsx": "teklifler", "talepler.xlsx": "talepler",
         "savings.xlsx": "tasarruf"}


def _kip(prm) -> str:
    return "secimli" if "sutunlar" in prm else "secimsiz"


def _ekran_uclari():
    from app.routers.export import RISK_SEKMELERI
    return [("risk.xlsx", {"sekme": s}) for s in RISK_SEKMELERI] + [("kesfet.xlsx", {})]


@pytest.fixture
def a(admin_client, db_path):
    _tohum(db_path)
    return admin_client


def _main_kipi(monkeypatch):
    """Kısa başlık öncesi (main): katalog başlığı tam ad, liste/ekran kısaltıcısı kimlik."""
    from app.routers import export as ex
    from app.services import tablo_filtre as TF
    monkeypatch.setattr(TF.Sutun, "kisa", property(lambda self: self.ad))
    monkeypatch.setattr(ex, "kisa_basliklar", lambda cols: (list(cols), (ex.ACIKLAMALAR, [], [])), raising=False)


def _veri_sayfasi(wb):
    return EY.veri_sayfasi(wb).title                         # ilk sayfa veri (export._build, Tur 78-X)


def _oneri(a, icerik: bytes):
    wb = openpyxl.load_workbook(io.BytesIO(icerik))
    sayfa = _veri_sayfasi(wb)
    r = a.post("/api/import/preview", files={"file": ("geri.xlsx", icerik, XLSX)}, data={"sheet": sayfa, "baslik_yok": "false"})
    assert r.status_code == 200, r.text
    j = r.json()
    return {"oneri": j["suggested_mappings"], "supheli": j["suspect_mappings"],
            "tur": (j.get("tur_onerisi") or {}).get("tur")}, j["headers"], wb


def _ucler(a):
    out = []
    for uc, tablo in LISTE.items():
        out.append((uc, {}))
        r = a.get(f"/api/tablolar/{tablo}/sutunlar")
        assert r.status_code == 200, r.text
        out.append((uc, {"sutunlar": ",".join(s["anahtar"] for s in r.json()["sutunlar"])}))
    return out + _ekran_uclari()


def _indir(a, uc, prm) -> bytes:
    r = a.get(f"/api/export/{uc}", params=prm)
    assert r.status_code == 200, (uc, prm, r.text[:300])
    return r.content


def test_B2_her_liste_excel_geri_yuklenince_esleme_main_ile_birebir(a, monkeypatch):
    uclar = _ucler(a)
    bugun = {(u, tuple(p.items())): _indir(a, u, p) for u, p in uclar}
    with monkeypatch.context() as m:
        _main_kipi(m)
        eski = {(u, tuple(p.items())): _indir(a, u, p) for u, p in uclar}
    farklar, kisaltilan = [], 0
    for k in bugun:
        yeni_o, yeni_b, _ = _oneri(a, bugun[k])
        eski_o, eski_b, _ = _oneri(a, eski[k])
        assert len(yeni_b) == len(eski_b), (k, yeni_b, eski_b)
        kisaltilan += sum(1 for x, y in zip(yeni_b, eski_b) if x != y)
        for anahtar in ("oneri", "supheli", "tur"):
            if yeni_o[anahtar] != eski_o[anahtar]:
                fark = yeni_o[anahtar]
                if anahtar == "oneri":
                    fark = {dt: {f: (yeni_b[v] if v is not None else None,
                                     eski_b[eski_o["oneri"][dt][f]] if eski_o["oneri"][dt].get(f) is not None else None)
                                 for f, v in alanlar.items() if v != eski_o["oneri"][dt].get(f)}
                            for dt, alanlar in yeni_o["oneri"].items() if alanlar != eski_o["oneri"][dt]}
                farklar.append((k[0], _kip(dict(k[1])), anahtar, fark))
    assert kisaltilan > 20, f"kısaltılan başlık az ({kisaltilan}) — tarama kısa başlığı sınamıyor"
    assert not farklar, "geri yüklemede eşleme değişti:\n" + "\n".join(map(str, farklar))


def test_B3_secimsiz_liste_excel_kisa_baslik_ve_aciklamalar(a):
    eksik = []
    for uc, prm in _ucler(a):
        wb = openpyxl.load_workbook(io.BytesIO(_indir(a, uc, prm)))
        bas = list(EY.basliklar(wb[_veri_sayfasi(wb)]))
        uzun = [b for b in bas if len(str(b or "")) > KS.KISA_EN_COK]
        if uzun:
            eksik.append((uc, _kip(prm), "uzun başlık", uzun))
        ac = {r[0]: r[1] for r in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True)} \
            if "Açıklamalar" in wb.sheetnames else {}
        assert len(set(bas)) == len(bas), (uc, prm, bas)
        with pytest.MonkeyPatch.context() as m:
            _main_kipi(m)
            tam = list(EY.basliklar(openpyxl.load_workbook(io.BytesIO(_indir(a, uc, prm)))[_veri_sayfasi(wb)]))
        for b, t in zip(bas, tam):
            if b != t and ac.get(b) != t:
                eksik.append((uc, _kip(prm), "Açıklamalar'da tam ad yok", b, t))
    assert not eksik, "\n".join(map(str, eksik))
