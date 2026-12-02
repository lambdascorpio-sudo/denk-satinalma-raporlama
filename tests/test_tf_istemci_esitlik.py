"""Mesaj 30 yayma (G2) — ekran Excel'i ekrandaki istemci filtresini izler.

Koşul kuralı eşitliği (sunucu `tablo_filtre` = istemci `ui/tabloKurali`) TEK yerde:
`tests/test_tablo_filtre_istemci_esitlik.py` + vitest `m30y3-istemci-kural.test.ts`, ortak fikstür
`web/src/test/tf-esitlik.json` (G2 vakaları orada "G2" kümesi). Bu dosya aynı fikstürün `anahtar_ornekleri`ni okur.
"""
import json
from pathlib import Path

import pytest

FIKSTUR = Path(__file__).resolve().parents[1] / "web" / "src" / "test" / "tf-esitlik.json"
VERI = json.loads(FIKSTUR.read_text(encoding="utf-8"))


# ── Ekran Excel'i ekrandaki istemci filtresini izler (`satir_suz=dahil` + `satir=<anahtar>`) ────────────────────────
from tests.test_t19a1_ekran_excel import RISK_BASLIK, _dayanak, _dayanak_notlari, _risk_api, _veri, _wb, ortam  # noqa: E402,F401


def _risk_anahtar(sekme, r):
    from app.routers.export import _RISK_ANAHTAR
    return _RISK_ANAHTAR[sekme](r)


@pytest.mark.parametrize("sekme", list(RISK_BASLIK))
def test_risk_excel_ekran_filtresi_satir_esitligi(ortam, sekme):
    """Ekranda filtre → kalan satırların anahtarları Excel'e; Excel satırları = o satırlar (sayı + kimlik), Dayanak'ta
    filtre okunuşu. Boş anahtar kümesi = 0 satır (tüm tablo DEĞİL)."""
    admin, _ = ortam
    api = _risk_api(admin, sekme, {})
    hepsi = _veri(_wb(admin.get("/api/export/risk.xlsx", params={"sekme": sekme})))[1]
    assert len(hepsi) == len(api)
    secili = api[::2]                                         # "ekranda filtre": her iki satırdan biri
    r = admin.get("/api/export/risk.xlsx", params={"sekme": sekme, "satir_suz": "dahil", "filtre": ["Ad: x"],
                                                   "satir": [_risk_anahtar(sekme, x) for x in secili]})
    wb = _wb(r)
    _, satir = _veri(wb)
    assert len(satir) == len(secili)
    assert _dayanak(wb)["Satır sayısı"] == len(secili)
    assert any(f"{len(secili)} / {len(api)} satır" in n and "Ad: x" in n for n in _dayanak_notlari(wb))
    bos = _veri(_wb(admin.get("/api/export/risk.xlsx", params={"sekme": sekme, "satir_suz": "dahil"})))[1]
    assert bos == []


def test_risk_excel_filtre_satirlari_kimlikle_ayni(ortam):
    admin, _ = ortam
    api = _risk_api(admin, "gecikmis", {})
    assert len(api) >= 2, "tohumda en az iki gecikmiş sipariş olmalı — karşılaştırma kör"
    hedef = api[-1]
    _, satir = _veri(_wb(admin.get("/api/export/risk.xlsx", params={
        "sekme": "gecikmis", "satir_suz": "dahil", "satir": [_risk_anahtar("gecikmis", hedef)]})))
    assert [s[0] for s in satir] == [hedef["order_no"]]


@pytest.mark.parametrize("uc,params,api_uc,anahtar", [
    ("/api/export/performans.xlsx", {}, "/api/analytics/supplier-scorecard", lambda r: str(r["supplier_id"])),
    ("/api/export/uyum.xlsx", {}, None, lambda r: str(r["order_id"])),
    ("/api/export/harcama.xlsx", {}, "/api/analytics/pareto", lambda r: "" if r.get("product_id") is None else str(r["product_id"])),
])
def test_pano_excel_ana_tablo_ekran_filtresi(ortam, uc, params, api_uc, anahtar):
    admin, _ = ortam
    if api_uc is None:
        api = admin.get("/api/analytics/uyum").json()["onaysiz"]["rows"]
    else:
        d = admin.get(api_uc, params=params).json()
        api = d["data"] if isinstance(d, dict) and "data" in d else d
    hepsi = _veri(_wb(admin.get(uc, params=params)))[1]
    assert len(hepsi) == len(api)
    if not api:
        pytest.skip("tohumda satır yok")
    secili = api[:1]
    wb = _wb(admin.get(uc, params={**params, "satir_suz": "dahil", "satir": [anahtar(x) for x in secili]}))
    assert len(_veri(wb)[1]) == 1
    assert len(wb.sheetnames) == len(_wb(admin.get(uc, params=params)).sheetnames), "kart sayfaları yerinde (yalnız ana tablo daralır)"


def test_kesfet_excel_ekran_filtresi(ortam):
    admin, _ = ortam
    q = {"dim": "tedarikci", "measure": "harcama"}
    rows = admin.get("/api/analytics/breakdown", params={**q, "limit": 50}).json()["rows"]
    assert rows
    from app.routers.export import _kesfet_anahtari
    _, satir = _veri(_wb(admin.get("/api/export/kesfet.xlsx", params={**q, "satir_suz": "dahil",
                                                                       "satir": [_kesfet_anahtari(rows[0])]})))
    assert len(satir) == 1


def test_ekran_filtresi_gecersiz_400(ortam):
    admin, _ = ortam
    assert admin.get("/api/export/risk.xlsx", params={"sekme": "tek", "satir_suz": "haric"}).status_code == 400
    # anahtarı tanımlı olmayan tablo: sessizce tüm tabloyu vermez
    assert admin.get("/api/export/mali-isler.xlsx", params={"satir_suz": "dahil", "satir": ["1"]}).status_code == 400


def test_satir_anahtari_istemciyle_ayni_bicim():
    """Ekran `satirAnahtari` (ui/tabloKurali.ts) ile aynı: `|` ile birleşir, None boş; vitest aynı örnekleri sınar."""
    from app.routers.export import satir_anahtari
    for parcalar, beklenen in VERI["anahtar_ornekleri"]:
        assert satir_anahtari(*parcalar) == beklenen
