"""Tur 48-B (Mesaj 37, SOZLESME-48A): hazır rapor sütun meta'sı — ekran türü (`sutun_turu`), kısa ad (`kisa_ad`) ve
grup. Veri biçimi `tur` (text/int/money…) değişmez; eski istemci kırılmaz."""
from app.services import hazir_raporlar as H


def _kelime(b: str) -> int:
    """Birim işareti (TL, %) kelime sayılmaz: "Önceki tam %" = 2 kelime. Tur 63-E (karar 2026-10-18: "≤2 kısa kelime
    ya da yerleşik kısaltma"): sözlükteki kısaltmalar (app/services/kisaltmalar.KELIMELER — tklf, ort., ted.…) da
    sayılmaz: "En düşük tklf" = 2 kelime."""
    from app.services.kisaltmalar import KELIMELER
    kisa = {v.lower() for v in KELIMELER.values()}
    return len([w for w in b.split() if w not in ("TL", "%") and w.lower() not in kisa])


def _tablolar():
    return [(r.id, r.tablo) for r in H.RAPORLAR if r.tablo is not None]


def test_her_sutunun_ekran_turu_gecerli():
    kotu = [(rid, x["anahtar"], x["sutun_turu"]) for rid, t in _tablolar() for x in H.tablo_sutunlari(t)
            if x["sutun_turu"] not in H.SUTUN_TURLERI]
    assert not kotu, kotu
    assert set(H.SUTUN_TURLERI) == {"metin", "kod", "sayi", "tutar", "tarih", "durum", "not"}


def test_kisa_ad_iki_kelime_ve_tam_ad_ipucunda():
    uzun = []
    for rid, t in _tablolar():
        for c in t.sutunlar:
            if not c.kisa_ad or _kelime(c.kisa_ad) > 2 or len(c.kisa_ad) > 15:
                uzun.append((rid, c.anahtar, c.kisa_ad))
            # kısaltılan başlığın tam adı kaybolmaz: ipucunda
            if c.kisa_ad != c.baslik:
                assert c.aciklama, (rid, c.anahtar)
    assert not uzun, uzun


def test_grubu_olan_raporda_grupsuz_sutun_yok_ve_gruplar_bitisik():
    gruplu = 0
    for rid, t in _tablolar():
        sut = H.tablo_sutunlari(t)
        if not any(x["grup"] for x in sut):
            continue
        gruplu += 1
        assert all(x["grup"] is not None for x in sut), [(rid, x["anahtar"]) for x in sut if x["grup"] is None]
        # her grup tek bitişik blok (başlıksız "" ilk ve son ayrı bloklar olabilir)
        adli = [x["grup"] for x in sut if x["grup"]]
        assert adli == sorted(adli, key=adli.index), rid
    assert gruplu >= 1


def test_donem_ozeti_urun_kod_not_basliksiz_ilk_ve_son():
    t = next(r.tablo for r in H.RAPORLAR if r.id == "donem-ozeti")
    sut = H.tablo_sutunlari(t)
    s = {x["anahtar"]: x for x in sut}
    assert [x["anahtar"] for x in sut[:2]] == ["urun", "kod"] and sut[-1]["anahtar"] == "neden"
    assert [s[k]["grup"] for k in ("urun", "kod", "neden")] == [H.BASLIKSIZ] * 3 == [""] * 3
    assert {x["grup"] for x in sut} == {"", "Tüm alım", "Kıyas", "Kapsam"}
    assert [s[k]["sutun_turu"] for k in ("urun", "kod", "neden", "para_birimi", "tasarruf", "miktar")] == \
        ["metin", "kod", "not", "kod", "tutar", "sayi"]


def test_ekran_turu_turetme_ve_acik_deger():
    S = H.Sutun
    assert S("tarih", "Termin", "date", None).sutun_turu == "tarih"
    assert S("harcama", "Harcama (TL)", "money", None).sutun_turu == "tutar"
    assert S("tutar", "Tutar (kendi para biriminde)", "num", None).sutun_turu == "tutar"
    assert S("pay", "Pay %", "pct", None).sutun_turu == "sayi"
    assert S("segment", "Segment", "text", None).sutun_turu == "durum"
    assert S("x", "Serbest", "text", None).sutun_turu == "metin"
    assert S("x", "Serbest", "text", None, sutun_turu="kod").sutun_turu == "kod"
    # veri biçimi değişmez (Excel ve eski istemci `tur`u okur)
    assert S("harcama", "Harcama (TL)", "money", None).tur == "money"


def test_kisa_ad_turetme_ve_acik_deger():
    s = H.Sutun("tasarruf", "Ortalamaya göre tasarruf (TL)", "money", None)
    assert (s.baslik, s.kisa_ad, s.aciklama) == ("Tasarruf TL", "Tasarruf TL", "Ortalamaya göre tasarruf (TL)")
    assert H.Sutun("x", "Ürün", "text", None, kisa_ad="Ad").kisa_ad == "Ad"


def test_yanit_eski_alanlari_korur():
    t = next(r.tablo for r in H.RAPORLAR if r.id == "donem-ozeti")
    x = H.tablo_sutunlari(t)[0]
    assert {"anahtar", "baslik", "tur", "toplanir", "toplanmaz", "aciklama", "grup", "icinde", "dikkat_ust",
            "sutun_turu", "kisa_ad"} <= set(x)
