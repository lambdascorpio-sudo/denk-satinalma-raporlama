"""Tur 67-A H2/H4: rapor Excel'i ekrandaki satırları ekrandaki sırayla verir.

- Hazır rapor `.xlsx`: tablo araması (`ara`, görünen sütunlar `ara_sutun`) ortak arama kuralıyla (Tur 64-A
  `satir_degerleri` / `bicimler` / terim ayracı) süzer; `sirala=<sütun>:<asc|desc>` listenin tamamını sıralar
  (sayı sayısal, boş sonda, metin Türkçe harf sırası). Bozuk sıralama 400 (sessiz sırasız yok).
- Kendin-kur Excel'i (`/api/raporlar/excel`): aynı `ara` ve `sirala`; sıralıyken grup ara toplamı yazılmaz.
Uydurma veri (test_hazir_raporlar / test_rapor_motoru fikstürleri).
"""
import io
import json

import openpyxl

from app.routers import raporlar as RR
from app.services import arama as ARA
from tests import excel_yardim as EY
from tests.test_hazir_raporlar import veri  # noqa: F401  (fixture)
from tests.test_rapor_motoru import para  # noqa: F401  (fixture)

_URL = "/api/raporlar/hazir/tedarikci-harcama"


def _satirlar(r):
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    dayanak = " ".join(str(c) for row in wb["Dayanak"].iter_rows(values_only=True) for c in row if c)
    return [list(s) for s in EY.veri_satirlari(wb["Rapor"])], dayanak     # Toplam / Genel toplam veri bloğunun dışında


def test_hazir_excel_arama_ekrandaki_satirlar(veri):  # noqa: F811
    t = veri.get(_URL, params={"year": 2025}).json()["tablo"]
    ilk = t["sutunlar"][0]["anahtar"]
    hedef = str(t["satirlar"][0][ilk])
    terim = hedef[: max(3, len(hedef) // 2)]
    # beklenen = istemci kuralı (satirlariAra): terim bitişik biçimde görünen sütunun değerinde geçer
    beklenen = [s for s in t["satirlar"] if ARA.bitisik(terim) in ARA.bitisik(s[ilk])]
    assert 1 <= len(beklenen) < len(t["satirlar"])
    r = veri.get(_URL + ".xlsx", params={"year": 2025, "ara": terim, "ara_sutun": [ilk]})
    assert r.status_code == 200, r.text
    satirlar, dayanak = _satirlar(r)
    assert [s[0] for s in satirlar] == [s[ilk] for s in beklenen]
    assert f"ara “{terim}”" in dayanak and f"{len(beklenen)} / {len(t['satirlar'])} satır" in dayanak
    # eşleşmeyen arama: satır yok (tümü yazılmaz)
    bos, _ = _satirlar(veri.get(_URL + ".xlsx", params={"year": 2025, "ara": "zzqqxxyy"}))
    assert bos == []


def test_hazir_excel_siralama_tum_satirlarda(veri):  # noqa: F811
    t = veri.get(_URL, params={"year": 2025}).json()["tablo"]
    ilk = t["sutunlar"][0]["anahtar"]
    sayi = next(c["anahtar"] for c in t["sutunlar"] if c["tur"] in ("money", "int", "num")
                and len({s.get(c["anahtar"]) for s in t["satirlar"]}) > 1)
    for yon in ("desc", "asc"):
        dolu = [s for s in t["satirlar"] if isinstance(s.get(sayi), (int, float))]
        bos = [s for s in t["satirlar"] if not isinstance(s.get(sayi), (int, float))]
        beklenen = sorted(dolu, key=lambda s: s[sayi], reverse=(yon == "desc")) + bos
        r = veri.get(_URL + ".xlsx", params={"year": 2025, "sirala": f"{sayi}:{yon}"})
        assert r.status_code == 200, r.text
        satirlar, dayanak = _satirlar(r)
        assert [s[0] for s in satirlar] == [s[ilk] for s in beklenen], yon
        assert ("azalan" if yon == "desc" else "artan") in dayanak
    assert veri.get(_URL + ".xlsx", params={"sirala": "yok_boyle:desc"}).status_code == 400
    assert veri.get(_URL + ".xlsx", params={"sirala": f"{sayi}:yukari"}).status_code == 400


def test_siralama_turkce_harf_ve_bos_sonda():
    satirlar = [{"a": v} for v in ["şeker", "Çay", None, "sabun", "cam", "İnci", "ılık", "K-10", "K-9", "Zeytin", "üzüm", "uskumru"]]
    artan = [s["a"] for s in RR.tablo_sirala(satirlar, "a:asc", {"a"}, lambda r, k: r[k])]
    assert artan == ["cam", "Çay", "ılık", "İnci", "K-9", "K-10", "sabun", "şeker", "uskumru", "üzüm", "Zeytin", None]
    azalan = [s["a"] for s in RR.tablo_sirala(satirlar, "a:desc", {"a"}, lambda r, k: r[k])]
    assert azalan == list(reversed(artan[:-1])) + [None]


_KURUCU = {"taban": "tedarikci", "gruplar": ["firma"], "olculer": ["harcama", "otif"]}


def test_kurucu_excel_siralama_ve_arama(para):  # noqa: F811
    tum = para.get("/api/raporlar/calistir", params={"tanim": json.dumps(_KURUCU)}).json()
    yap = [s for s in tum["satirlar"] if s["tur"] == "satir"]
    r = para.get("/api/raporlar/excel", params={"tanim": json.dumps(_KURUCU), "sirala": "o_harcama:desc"})
    assert r.status_code == 200, r.text
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    yaprak = EY.veri_satirlari(wb["Rapor"])
    assert not [s for s in yaprak if isinstance(s[0], str) and ("ara toplam" in s[0] or s[0] == "Toplam")]
    assert EY.ara_toplamlar(wb) == []
    assert len(yaprak) == len(yap) and EY.toplam_satiri(wb["Rapor"])[0] == "Toplam"
    h = [s[2] for s in yaprak]
    dolu = [x for x in h if x is not None]
    assert dolu == sorted(dolu, reverse=True) and h[: len(dolu)] == dolu
    # grup sütunu satırın grubunu taşır (ara toplam satırı yok ama grup kaybolmaz)
    assert all(s[0] for s in yaprak)
    # arama: yalnız eşleşen taban satırları; Toplam süzülenlerden
    r = para.get("/api/raporlar/excel", params={"tanim": json.dumps(_KURUCU), "ara": "Ted Bir", "ara_sutun": ["s_tedarikci"]})
    assert r.status_code == 200, r.text
    yaprak = EY.veri_satirlari(openpyxl.load_workbook(io.BytesIO(r.content))["Rapor"])
    assert not [s for s in yaprak if isinstance(s[0], str) and ("ara toplam" in s[0] or s[0] == "Toplam")]
    assert yaprak and all(s[1] == "Ted Bir" for s in yaprak)
    assert len(yaprak) == sum(1 for s in yap if s["hucreler"]["tedarikci"] == "Ted Bir")
    assert para.get("/api/raporlar/excel", params={"tanim": json.dumps(_KURUCU), "sirala": "o_yok:asc"}).status_code == 400
