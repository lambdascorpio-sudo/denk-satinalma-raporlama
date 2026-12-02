"""U43 (karar 2026-10-07): hazır rapor Toplam satırı — toplanabilirlik TEK kaynak (raporlar.toplam_isaretle).

Ekran Toplam satırı yanıttaki `toplanir` işaretini okur; Excel'in formüllü Toplam'ı aynı işaretten beslenir.
Ortalama / fiyat / yüzde / gün / ayrık sayım (tedarikçi sayısı, HHI) toplanmaz; miktar ve kendi para birimindeki tutar
yalnız birim / para birimi tekse toplanır.
"""

import pytest

from app.routers import raporlar as RR
from tests import excel_yardim as EY
from tests.test_hazir_raporlar import _idler, _katalog, veri  # noqa: F401 (fikstür)


def _s(anahtar, baslik, tur, **ek):
    return {"anahtar": anahtar, "baslik": baslik, "tur": tur, **ek}


def _isaret(sutunlar):
    return {c["anahtar"]: (c["toplanir"], c["toplam_ayrac"]) for c in RR.toplam_isaretle(sutunlar)}


def test_kural_toplanir_toplanmaz():
    i = _isaret([
        _s("ad", "Tedarikçi", "text"), _s("harcama", "Harcama (TL)", "money"),
        _s("siparis", "Sipariş", "int", toplanir=True), _s("kalem", "Kalem", "int", toplanir=True),
        _s("siparis_urun", "Sipariş", "int"), _s("pay", "Pay %", "pct"), _s("son_fiyat", "Son birim fiyat", "num"),
        _s("dongu", "Talep → sipariş (gün)", "num"), _s("hhi", "HHI", "int"), _s("tedarikci", "Tedarikçi sayısı", "int"),
        _s("olasi_nakliye", "Olası nakliye (TL, toplama girmez)", "money"), _s("son_alim", "Son alım", "date"),
    ])
    assert i["harcama"] == (True, None) and i["siparis"] == (True, None) and i["kalem"] == (True, None)
    # S43 (KAPI 2): sayım sütunu YALNIZ rapor tanımındaki açık işaretle toplanır — varsayılan toplanmaz (ad yetmez)
    for k in ("ad", "siparis_urun", "pay", "son_fiyat", "dongu", "hhi", "tedarikci", "olasi_nakliye", "son_alim"):
        assert i[k][0] is False, k
    isaretsiz = _isaret([_s("siparis", "Sipariş", "int"), _s("kalem", "Kalem", "int"), _s("onay", "Onay", "int")])
    assert {k: v[0] for k, v in isaretsiz.items()} == {"siparis": False, "kalem": False, "onay": False}


def test_kural_birim_ve_para_birimi_ayraci():
    i = _isaret([_s("miktar", "Miktar", "num"), _s("birim", "Birim", "text"),
                 _s("tutar", "Sağlanan (para birimi)", "money"), _s("tl", "TL karşılığı", "money"),
                 _s("para_birimi", "Para birimi", "text")])
    assert i["miktar"] == (True, "birim")
    assert i["tutar"] == (True, "para_birimi")
    assert i["tl"] == (True, None)
    # birim sütunu yoksa miktar toplanmaz (birimi bilinmeyen miktar toplanmaz)
    assert _isaret([_s("miktar", "Miktar", "num")])["miktar"][0] is False


def _excel_toplam(c, rid):
    r = c.get(f"/api/raporlar/hazir/{rid}.xlsx")
    assert r.status_code == 200, r.text
    ws = EY.kitap(r.content)["Rapor"]
    return (EY.basliklar(ws), EY.veri_satirlari(ws), EY.toplam_satiri(ws),
            EY.toplam_satiri(EY.kitap(r.content, degerli=True)["Rapor"]))


def test_ekran_isareti_ile_excel_toplami_ayni_sutunlar(veri):  # noqa: F811
    bakilan = 0
    for rid in _idler(_katalog(veri)):
        j = veri.get(f"/api/raporlar/hazir/{rid}")
        assert j.status_code == 200, j.text
        t = j.json()["tablo"]
        if not t or not t["satirlar"]:
            continue
        _bas, govde, toplam, degerli = _excel_toplam(veri, rid)
        # Etiket ilk METİN sütununda; metin sütunu ve toplanır sütun yoksa (onay kademesi) alt satır yazılacak hiçbir şey taşımaz
        etiket_i = next((i for i, c in enumerate(t["sutunlar"]) if c["tur"] == "text"), None)
        if toplam is None:
            assert etiket_i is None and not any(c["toplanir"] for c in t["sutunlar"]), rid
            continue
        for i, c in enumerate(t["sutunlar"]):
            assert isinstance(c["toplanir"], bool), (rid, c)
            v = toplam[i]
            if i == etiket_i:
                assert v == "Toplam"
            elif not c["toplanir"]:
                assert v is None, (rid, c["anahtar"], v)
            elif c["toplam_ayrac"] and len({s.get(c["toplam_ayrac"]) for s in t["satirlar"]}) > 1:
                assert v == c["toplam_karisik"], (rid, c["anahtar"], v)
            else:
                sayilar = [s[c["anahtar"]] for s in t["satirlar"] if isinstance(s.get(c["anahtar"]), (int, float))]
                if not sayilar:                  # sütunda sayı yoksa Toplam boş: "veri yok" 0 diye gösterilmez
                    assert v is None, (rid, c["anahtar"], v)
                    continue
                assert str(v).startswith("=SUBTOTAL(109,"), (rid, c["anahtar"], v)
                # Excel'in hesaplanmış toplamı = veri satırları toplamı = ekranın topladığı yanıt satırları
                ekran = sum(sayilar)
                excel = sum(r[i] for r in govde if isinstance(r[i], (int, float)))
                assert excel == pytest.approx(ekran), (rid, c["anahtar"])
                assert degerli[i] == pytest.approx(ekran), (rid, c["anahtar"])
                bakilan += 1
    assert bakilan > 0


# ─── S43 (KAPI kararı 2): sipariş sayımı yalnız satırlar siparişleri PAYLAŞTIRIYORSA toplanır ─────────────────────
# Tedarikçi / kişi / firma / ay / bant bazlı raporda evet; ürün / kategori / ürün×firma bazlı raporda HAYIR (bir sipariş
# birden çok ürün satırında sayılır). Kalem sayısı her kırılımda toplanır (kalem tek satıra düşer). İşaret rapor
# tanımında SÜTUN düzeyinde (Sutun.toplanir); bu tablo tanımdan bağımsız beklentidir — yeni sayım sütunu eklenince
# bilerek güncellenir.
BEKLENEN_SAYIM_TOPLAMI = {
    "tedarikci-harcama": {"siparis"}, "aylik-harcama": {"siparis", "kalem", "iptal"}, "tek-kaynak": set(),
    "firma-harcama": set(), "doviz": {"kalem", "kur_yok"}, "yeni-tedarikci": {"kalem"}, "urun-aralik": set(),
    "en-cok-urun": set(), "uzun-suredir": set(), "tasarruf": {"kalem"}, "teklifsiz-siparis": {"siparis"},
    "nakliye-tedarikci": {"kesin", "olasi"}, "nakliye-ayri-odenen": {"dahil", "haric"}, "satinalmaci": {"siparis"},
    "onayci": {"onay"}, "talepci": {"talep"}, "talep-siparis-gun": {"kalem"},
    "onay-bekleyen": set(),            # kademe satırı: bir sipariş birden çok kademede sayılır
    "bulgular": set(),                 # bulgular aynı kalemi paylaşabilir
    "faturasiz": {"kalem", "siparis"}, "kural-disi": {"siparis"}, "birlestirme": {"siparis"},
    "donem-ozeti": {"kalem", "teklifli", "olasi", "onceki", "ek_siparis"},
    "donem-ozeti-kisi": {"siparis", "kalem", "kur_yok"}, "teslim-sozu": {"kalem", "gec_kalem"},
    "parcali-alim": set(),             # ürün × tedarikçi satırı
    "otif": {"otif_n"}, "fatura-farki": {"fazla_kalem", "eksik_kalem", "pb_dokumden", "kdv_dahil"},   # 48-L: kalem sayısı toplanır
    # sayım ama paylaştırmayan / sayım olmayan tam sayı (tedarikçi sayısı, HHI, puan, gün, risk türü sayısı, adım)
    "kategori-tedarikci": set(), "kacan-tasarruf": set(), "onayi-eksik": set(), "geciken-acik": set(),
    "karne": set(), "acik-riskler": set(),
    "tesis-harcama": set(),                                          # Tur 77: aynı kategori iki tesiste olabilir, kategori sayısı toplanmaz
    # Tur 77: açık firma ile aynı sütunlar; sayımlar kalem düzeyinde, toplam iki kez saymaz
    "acik-tesis": {"gecikmis", "gelecek", "ileri", "termin_yok", "fiyat", "faturasiz", "baglanti"},
    # Tur 48-R: kırılım satırları (tedarikçi / firma / satınalmacı / ay) kalemleri paylaştırır → kalem sayımları toplanır;
    # ürün (× tedarikçi) alışkanlık satırında bir sipariş birden çok satırda → sipariş toplanmaz; termine gün sayım değil
    # Tur 48-U: kırılımlarda ileri termin + termin yok kalem sayımları da kalemleri paylaştırır → toplanır
    **{r: {"gecikmis", "gelecek", "faturasiz", "fiyat", "baglanti", "ileri", "termin_yok"}
       for r in ("acik-tedarikci", "acik-firma", "acik-satinalmaci")},
    "acik-gecikme": {"kalem", "g_1_7", "g_8_30", "g_31_90", "g_90"}, "acik-yaklasan": set(),
    **{r: {"kalem", "tam", "eksik", "fazla", "gelmedi", "suruyor", "kismen_miktarsiz", "siniflanmaz"}   # 48-S: miktarsız
       for r in ("teslim-durumu", "teslim-durumu-ay")},
    "siparis-aliskanligi": set(), "siparis-aliskanligi-tedarikci": set(),
}


def test_s43_sayim_toplami_rapor_taniminda_sutun_duzeyinde():
    from app.services import hazir_raporlar as H
    sayimli = set()
    for r in H.RAPORLAR:
        if not r.tablo:
            continue
        sut = RR.toplam_isaretle(H.tablo_sutunlari(r.tablo))
        ints = {c["anahtar"] for c in sut if c["tur"] == "int"}
        if not ints:
            continue
        sayimli.add(r.id)
        assert r.id in BEKLENEN_SAYIM_TOPLAMI, f"{r.id}: yeni sayım sütunlu rapor — toplanırlığı bilerek sınıflandır"
        assert {c["anahtar"] for c in sut if c["tur"] == "int" and c["toplanir"]} == BEKLENEN_SAYIM_TOPLAMI[r.id], r.id
    assert sayimli == set(BEKLENEN_SAYIM_TOPLAMI)


def test_s43_urun_bazli_raporda_siparis_toplami_yok_ekran_ve_excel(veri):  # noqa: F811
    for rid, beklenen in (("en-cok-urun", False), ("tedarikci-harcama", True)):
        t = veri.get(f"/api/raporlar/hazir/{rid}").json()["tablo"]
        i = next(i for i, c in enumerate(t["sutunlar"]) if c["anahtar"] == "siparis")
        assert t["sutunlar"][i]["toplanir"] is beklenen, rid
        if t["satirlar"]:
            _bas, _govde, toplam, _degerli = _excel_toplam(veri, rid)
            assert (toplam[i] is not None) is beklenen, (rid, toplam[i])
