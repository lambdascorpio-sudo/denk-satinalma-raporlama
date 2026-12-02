"""Mesaj 30 — istemci kuralı = sunucu kuralı (eşitlik testi, sunucu yarısı). TEK fikstür (G3 + G2 birleşik).

`web/src/test/tf-esitlik.json`: kümeler (her biri UYDURMA satırlar + sütunlar + tf vakaları + değer listesi vakaları ve
`beklenen` satır kimlikleri / değer listesi). Bu test sunucuyu (`tablo_filtre.tf_coz` + `tf_python` + `deger_listesi`),
vitest `web/src/test/m30y3-istemci-kural.test.ts` istemciyi (`web/src/ui/tabloKurali.ts`, tek istemci kuralı) AYNI
beklenene bağlar → aynı veri + aynı tf ile iki taraf aynı satırları döndürür. Biri değişirse en az bir taraf kırmızı olur.
"""
import json
from pathlib import Path

import pytest

from app.services import tablo_filtre as TF

FX = json.loads((Path(__file__).resolve().parent.parent / "web" / "src" / "test" / "tf-esitlik.json").read_text("utf-8"))
KUMELER = FX["kumeler"]


def _katalog(k):
    return {s["anahtar"]: TF.Sutun(s["anahtar"], s["anahtar"], "diger", s["tur"], kur_yok=s.get("kur_yok"))
            for s in k["sutunlar"]}


VAKALAR = [(k, v) for k in KUMELER for v in k["vakalar"]]
DEGERLER = [(k, v) for k in KUMELER for v in k["degerler"]]


@pytest.mark.parametrize("kume,vaka", VAKALAR, ids=[f'{k["ad"]}:{" & ".join(v["tf"]) or "bos"}' for k, v in VAKALAR])
def test_satirlar_sunucu(kume, vaka):
    k = TF.tf_coz(_katalog(kume), vaka["tf"], kume["ref"])
    assert [r["id"] for r in TF.tf_python(kume["satirlar"], k)] == vaka["beklenen"]


@pytest.mark.parametrize("kume,vaka", DEGERLER,
                         ids=[f'{k["ad"]}:{v["sutun"]}|{v["ara"]}|{"&".join(v["tf"])}' for k, v in DEGERLER])
def test_deger_listesi_sunucu(kume, vaka):
    kat = _katalog(kume)
    s = kat[vaka["sutun"]]
    rows = TF.tf_python(kume["satirlar"], TF.tf_coz(kat, vaka["tf"], kume["ref"]), haric=s.anahtar)
    out = TF.deger_listesi(s, [(r.get(s.anahtar), r.get(s.kur_yok) if s.kur_yok else None) for r in rows], vaka["ara"])
    assert json.loads(json.dumps(out)) == vaka["beklenen"]


def test_vakalar_her_turu_ve_operatoru_kapsar():
    turler = {s["tur"] for k in KUMELER for s in k["sutunlar"]}
    assert turler == {"metin", "durum", "sayi", "para", "tarih", "evet_hayir"}
    oplar = {TF.tf_parcala(h)[1] for k in KUMELER for v in k["vakalar"] for h in v["tf"]}
    # Tur 46-D: `termin_gecmis` = gecikmiş AÇIK kalem (satırın teslim/iptal durumu gerekir) — yalnız sunucuda, yalnız
    # termin sütununda (promised_date; tests/test_t46d_eslesen_termin.py). İstemci kümelerinde termin sütunu yok.
    assert set(TF.OPLAR) - {"termin_gecmis"} <= oplar
    with pytest.raises(ValueError):
        TF.tf_coz(_katalog(KUMELER[0]), ["tarih:termin_gecmis:"], KUMELER[0]["ref"])


REDLER = [(k, tf) for k in KUMELER for tf in k.get("redler", [])]


@pytest.mark.parametrize("kume,tf", REDLER, ids=[f'{k["ad"]}:red:{tf[0][:24]}' for k, tf in REDLER])
def test_red_sunucu(kume, tf):
    """Sunucunun reddettiği tf (400) — istemci de uygulamaz (vitest aynı listeyi `parseTf`/`tfKosullari` ile sınar)."""
    with pytest.raises(ValueError):
        TF.tf_coz(_katalog(kume), tf, kume["ref"])


def test_fikstur_kumeleri_kayipsiz():
    """Birleşik fikstür: G3 (57 vaka, 10 değer listesi) + G2 (42 vaka, 4 değer listesi) + Z3 ayrışmaları (13 vaka,
    4 değer listesi, 3 red) + Z4 tf sınırları (2 vaka: 30 tf, BMP dışı karakterle 8000 kod noktası; 2 red: 31 tf,
    8001 kod noktası); küme içinde yineleme yok."""
    say = {k["ad"]: (len(k["vakalar"]), len(k["degerler"]), len(k.get("redler", []))) for k in KUMELER}
    # Tur 46-D: G3/G2'deki `tarih:termin_gecmis:` vakaları çıktı (eski tanım: yalnız tarih < veri tarihi) → 57 / 42
    assert say == {"G3": (57, 10, 0), "G2": (42, 4, 0), "Z3": (13, 4, 3), "Z4": (2, 0, 2)}
    for k in KUMELER:
        tf = [json.dumps(v["tf"]) for v in k["vakalar"]]
        assert len(tf) == len(set(tf)), k["ad"]
