"""DETEKTÖR (CI'da bloke edici) — kurallı sütun tanıma motoru, sentetik ERP döküm derlemi üzerinde (Tur 14A).

Ölçüt (TASARIM-AKILLI-ICE-AKTARMA.md, "Ölçüm"):
  1. KESİN kademede YANLIŞ = 0 (yanlış otomatik eşleme sessiz veri bozulmasıdır)
  2. altın eşlemedeki alanların ≥%85'i KESİN+ÖNERİ kademesinde DOĞRU sütunla
  3. miktar/birim fiyat yer değiştirmiş + başlıkları yanıltıcı dosyada kısıt DOĞRU eşler (başlığa rağmen)
  4. (Tur 16D) başlık satırı OLMAYAN dökümde (altında "basliksiz": true) K1 "başlık yok" der, okuma İLK SATIRI kayıt
     olarak verir (ilk satır kaybı 0); başlıklı dosyalar başlıklı tespit edilir (regresyon)
Derlem: tests/fixtures/erp_dokumleri/ (üretici: uret.py; her dosyanın yanında <ad>.altin.json).
Tabloyu görmek için: python tests/test_tanima_derlem.py"""
import glob
import json
import os
import time

import pytest

from app.services.importer import DATA_TYPES
from app.services.sources import ExcelKaynak
from app.services.tanima import ADAY_YOK, KESIN, ONERI, YOK, hazirla, tani
from app.services.tanima.profil import tckn_gecerli, vergi_no_gecerli, vkn_gecerli

DERLEM = os.path.join(os.path.dirname(__file__), "fixtures", "erp_dokumleri")
KAPSAM_HEDEF = 0.85


def _oku(ad):
    with open(os.path.join(DERLEM, ad + ".altin.json"), encoding="utf-8") as f:
        altin = json.load(f)
    headers, rows = ExcelKaynak(os.path.join(DERLEM, altin["dosya"])).oku(
        {"baslik_yok": True} if altin.get("basliksiz") else None)
    rows = list(rows)
    return altin, headers, rows


def _olc(ad):
    altin, headers, rows = _oku(ad)
    t0 = time.perf_counter()
    sonuc = tani(headers, rows, altin["veri_turu"])
    sure = time.perf_counter() - t0
    dogru = {f: headers.index(h) for f, h in altin["esleme"].items()}
    satir = {"ad": ad, "veri_turu": altin["veri_turu"], "satir": len(rows), "alan": len(dogru), "kesin_dogru": 0,
             "oneri_dogru": 0, "kesin_yanlis": [], "oneri_yanlis": [], "eksik": [], "sure": sure, "sonuc": sonuc,
             "dogru": dogru, "headers": headers}
    for f, r in sonuc.items():
        hedef = dogru.get(f)
        if r["kademe"] == KESIN:
            if r["sutun"] == hedef:
                satir["kesin_dogru"] += 1
            else:
                satir["kesin_yanlis"].append(f)
        elif r["kademe"] == ONERI:
            if r["sutun"] == hedef:
                satir["oneri_dogru"] += 1
            else:
                satir["oneri_yanlis"].append(f)
        if hedef is not None and not (r["kademe"] in (KESIN, ONERI) and r["sutun"] == hedef):
            satir["eksik"].append(f)
    # 16H: motorun HİÇ döndürmediği altın alanı da eksiktir (eski tür adı boş sonuç verdiğinde liste sessizce boş kalıyordu)
    satir["eksik"] += [f for f in dogru if f not in sonuc]
    return satir


def test_altin_veri_turu_guncel():
    """16H: derlem altınları yalnız güncel veri türü adını taşır (T16B: orders_sa / orders_sd → orders)."""
    eski = {}
    for ad in _dosyalar():
        with open(os.path.join(DERLEM, ad + ".altin.json"), encoding="utf-8") as f:
            t = json.load(f)["veri_turu"]
        if t not in DATA_TYPES:
            eski[ad] = t
    assert not eski, f"altında güncel olmayan veri türü: {eski}"


def _dosyalar():
    return sorted(os.path.basename(p)[:-len(".altin.json")] for p in glob.glob(os.path.join(DERLEM, "*.altin.json")))


@pytest.fixture(scope="module")
def olcum():
    return [_olc(ad) for ad in _dosyalar()]


def test_derlem_dort_veri_turu_ve_boyutlar():
    dts, satirlar = set(), []
    for ad in _dosyalar():
        with open(os.path.join(DERLEM, ad + ".altin.json"), encoding="utf-8") as f:
            a = json.load(f)
        dts.add(a["veri_turu"])
        satirlar.append(a["satir"])
    assert {"orders", "requisitions", "quotes", "ledger"} <= dts
    assert min(satirlar) <= 10 and max(satirlar) >= 5000


def test_baslik_tespiti_basliksiz_ve_baslikli_derlem():
    """Tur 16D: her derlem dosyasında 1. satır başlık mı veri mi — altındaki "basliksiz" ile BİREBİR (emin değil yok)."""
    from app.services.tanima.dosya import baslik_tespiti
    sonuc = {}
    for ad in _dosyalar():
        with open(os.path.join(DERLEM, ad + ".altin.json"), encoding="utf-8") as f:
            altin = json.load(f)
        ham = ExcelKaynak(os.path.join(DERLEM, altin["dosya"]))._ham({})
        sonuc[ad] = (baslik_tespiti(ham)["baslik_var"], not altin.get("basliksiz"))
    yanlis = {ad: v for ad, v in sonuc.items() if v[0] is not v[1]}
    assert not yanlis, f"başlık tespiti (bulunan, beklenen): {yanlis}"
    assert sum(1 for v in sonuc.values() if not v[1]) >= 2


def test_basliksiz_dosyada_ilk_satir_kaybi_sifir():
    n = 0
    for ad in _dosyalar():
        altin, headers, rows = _oku(ad)
        if not altin.get("basliksiz"):
            continue
        n += 1
        assert len(rows) == altin["satir"], (ad, len(rows), altin["satir"])
        ilk = [None if v is None else str(v) for v in rows[0]]
        beklenen = altin["ilk_satir"]
        # xlsx: tarih hücresi datetime, 600.0 → 600 döner; karşılaştırma sayıca / tarih önekiyle (kayıp/kayma yakalanır)
        def _ayni(x, y):
            if x is None or y is None:
                return x is y
            try:
                return float(x) == float(y)
            except ValueError:
                return x[:10] == y[:10]
        assert len(ilk) == len(beklenen) and all(_ayni(x, y) for x, y in zip(ilk, beklenen)), (ad, ilk, beklenen)
        assert headers == [f"Sütun {i + 1}" for i in range(len(headers))]
    assert n >= 2


def test_kesin_kademede_yanlis_sifir(olcum):
    yanlis = {s["ad"]: s["kesin_yanlis"] for s in olcum if s["kesin_yanlis"]}
    assert not yanlis, f"KESİN kademede yanlış eşleme: {yanlis}"


def test_kapsam_yuzde_85(olcum):
    toplam = sum(s["alan"] for s in olcum)
    dogru = sum(s["kesin_dogru"] + s["oneri_dogru"] for s in olcum)
    eksik = {s["ad"]: s["eksik"] for s in olcum if s["eksik"]}
    assert dogru / toplam >= KAPSAM_HEDEF, f"kapsam %{100 * dogru / toplam:.1f} < %85; eksik: {eksik}"


def test_yaniltici_basliklarda_kisit_dogru_esler(olcum):
    s = next(x for x in olcum if x["ad"] == "yaniltici_siparis")
    for f in ("quantity", "unit_price"):
        r = s["sonuc"][f]
        assert r["sutun"] == s["dogru"][f], f"{f}: {r}"
        assert r["kademe"] == ONERI, "başlık kısıtla çelişiyor: otomatik (KESİN) olamaz, kanıtla sorulur"
        assert "UYARI" in r["kanit"]


def test_az_satirda_kisit_kesin_yapmaz(olcum):
    s = next(x for x in olcum if x["ad"] == "az_satir_siparis")
    assert s["satir"] < 20
    for f, r in s["sonuc"].items():
        if r["kademe"] == KESIN:
            assert f in ("supplier_vkn", "currency", "unit"), f"{f}: <20 satırda KESİN yalnız başlık+içerik: {r}"


def test_her_eslemede_kanit_metni(olcum):
    for s in olcum:
        for f, r in s["sonuc"].items():
            assert r["kanit"] and "\n" not in r["kanit"], (s["ad"], f)
            assert r["kademe"] in (KESIN, ONERI, ADAY_YOK, YOK)
            if r["kademe"] == ONERI:
                assert r["oneri_nedeni"], (s["ad"], f)
            for k in r["kanitlar"]:
                assert set(k) >= {"tur", "metin", "sayi", "toplam", "gecti", "alanlar"} and f in k["alanlar"], (s["ad"], f, k)


def test_tek_sutun_tek_alan(olcum):
    for s in olcum:
        sutunlar = [r["sutun"] for r in s["sonuc"].values() if r["sutun"] is not None]
        assert len(sutunlar) == len(set(sutunlar)), s["ad"]


# ─── Tur 16E: başlıksız dökümde içerikten tanıma ──────────────────────────────
BASLIKSIZ_HEDEF = 0.70
SEZGI_ALANLARI = ("company_code", "company_name", "malzeme_grubu", "internal_req_no", "request_date",
                  "approval_date", "termin_tarihi", "invoice_date")


def test_basliksiz_icerikten_kapsam_yuzde_70(olcum):
    """Başlık puanı 0: her başlıksız dosyada KESİN+ÖNERİ doğru ≥ %70 (Tur 16D sonunda %43 / %55 idi)."""
    bs = [s for s in olcum if s["headers"][0] == "Sütun 1"]
    assert len(bs) >= 3
    for s in bs:
        oran = (s["kesin_dogru"] + s["oneri_dogru"]) / s["alan"]
        assert oran >= BASLIKSIZ_HEDEF, f"{s['ad']}: %{100 * oran:.0f}; eksik {s['eksik']}"
        assert not s["kesin_yanlis"], (s["ad"], s["kesin_yanlis"])


def test_basliksiz_sezgi_alanlari_kesin_olmaz(olcum):
    """Firma adı/kodu, kategori, dahili no, tarih rolleri tek bağımsız kanıta dayanır → en çok ÖNERİ (onay sorulur)."""
    s = next(x for x in olcum if x["ad"] == "basliksiz_erp_benzeri")
    for f in SEZGI_ALANLARI:
        r = s["sonuc"][f]
        assert r["kademe"] == ONERI and r["sutun"] == s["dogru"][f], (f, r["kademe"], r["kanit"])
    for f in ("order_no", "supplier_name", "product_code", "product_name"):     # ≥2 bağımsız kanıt
        assert s["sonuc"][f]["kademe"] == KESIN, (f, s["sonuc"][f]["kanit"])


def test_kalem_sira_no_alana_onerilmez():
    """1, 2, 3 … sipariş içinde ardışık sütun: hiçbir alana (miktar, sipariş no, firma kodu) önerilmez; özet rolü taşır."""
    altin, headers, rows = _oku("basliksiz_erp_benzeri")
    bg = hazirla(headers, rows)
    c = headers.index("Sütun 17")
    assert bg.sira_no == {c}
    from app.services.tanima import sutun_ozeti
    assert sutun_ozeti(bg)[c]["icerik_rolu"] == "kalem_sira_no"
    assert all(r["sutun"] != c for r in tani(headers, rows, "orders_sa", bg).values())
    # firma kodu (sipariş başına sabit '1'/'2') sıra no SANILMAZ
    assert headers.index("Sütun 1") not in bg.sira_no


def test_az_cesitli_tedarikci_firma_adi_kesin_olmaz():
    """Tedarikçi adı ≤20 farklı değere inerse (küçük tedarikçi tabanı) içerik onu firma adı sanabilir — ama KESİN
    DEĞİL: yanlış otomatik eşleme yerine onay sorulur."""
    altin, headers, rows = _oku("basliksiz_erp_benzeri")
    t = headers.index("Sütun 15")
    adlar = sorted({r[t] for r in rows})[:8]
    rows = [r[:t] + [adlar[i % 8]] + r[t + 1:] for i, r in enumerate(rows)]
    sonuc = tani(headers, rows, "orders_sa")
    for f, r in sonuc.items():
        if r["sutun"] == t:
            assert f == "supplier_name" or r["kademe"] != KESIN, (f, r)
    assert sonuc["company_name"]["kademe"] != KESIN


# ─── Birim kurallar ───────────────────────────────────────────────────────────

def test_vkn_tckn_saglama():
    assert tckn_gecerli("10000000146")
    assert not tckn_gecerli("10000000147") and not tckn_gecerli("01000000146")
    gecerli = [s for s in (f"{i:010d}" for i in range(1000000000, 1000000200)) if vkn_gecerli(s)]
    assert 10 <= len(gecerli) <= 30                       # ~%10'u sağlamayı rastgele geçer
    assert vergi_no_gecerli(int(gecerli[0])) == "vkn"
    bas_sifir = next(s for s in (f"0{i:09d}" for i in range(123456700, 123456800)) if vkn_gecerli(s))
    assert vergi_no_gecerli(int(bas_sifir)) == "vkn"      # Excel'in düşürdüğü baştaki sıfır tamamlanır
    assert vergi_no_gecerli(bas_sifir[1:]) is None        # metinde 9 hane 9 hanedir


def test_esit_uygun_iki_sutun_aday_yok():
    """Bugünkü kural korunur: iki sütun eşit derecede uygunsa hiçbiri seçilmez (ADAY_YOK), aday tablosu döner."""
    headers = ["Döviz", "Currency", "Miktar"]
    rows = [["TRY", "USD", "5"], ["EUR", "TRY", "3"]] * 15
    r = tani(headers, rows, "requisitions")["currency"]
    assert r["kademe"] == ADAY_YOK and r["sutun"] is None
    assert [a["sutun"] for a in r["adaylar"]] == [0, 1]
    assert set(r["adaylar"][0]) >= {"sutun", "baslik", "doluluk", "farkli", "ortusme", "puan"}
    assert r["fark"] == 0 and r["kesin_fark_esigi"] > 0


def test_carpim_kaniti_uc_alana_bagli(olcum):
    s = next(x for x in olcum if x["ad"] == "logo_siparis")
    k = next(k for k in s["sonuc"]["quantity"]["kanitlar"] if "×" in k["metin"])
    assert set(k["alanlar"]) == {"quantity", "unit_price", "amount_excl_tax"} and k["sayi"] == k["toplam"] == 800


def test_kesin_fark_esigi_uygulanir(olcum):
    for s in olcum:
        for r in s["sonuc"].values():
            if r["kademe"] == KESIN:
                assert r["fark"] >= r["kesin_fark_esigi"]


def test_esitlikte_keyfi_secim_dogrulanmaz(olcum):
    """Başlıksız borç/alacak: denklem ikisini ayırmaz → keyfi seçim 2. geçişte 'bakiye grubu' kanıtı almaz."""
    s = next(x for x in olcum if x["ad"] == "kolon_cari")
    assert s["sonuc"]["balance"]["sutun"] == s["dogru"]["balance"]
    for f in ("debt", "credit"):
        assert s["sonuc"][f]["kademe"] == ADAY_YOK, s["sonuc"][f]


def test_belirsiz_takma_ad_firma_onerilmez():
    headers = ["Firma", "Tutar"]
    rows = [["Deneme Ltd", "10,00"]] * 25
    r = tani(headers, rows, "orders")["supplier_name"]
    assert r["kademe"] == YOK and r["sutun"] is None


def test_bos_girdi():
    out = tani([], [], "orders")
    assert all(r["kademe"] == YOK for r in out.values())


def test_buyuk_dosya_tabakali_ornek():
    headers = ["Miktar"]
    rows = [[str(i)] for i in range(10000)]
    bg = hazirla(headers, rows)
    assert bg.n == 2000
    assert bg.ornek[0][0] != "0" and int(bg.ornek[-1][0]) > 9990   # başı da sonu da temsil edilir


def test_onizleme_yaniti_tanima_anahtari(admin_client):
    """Geriye uyum: suggested_mappings biçimi değişmez, yanına `tanima` eklenir (dosya ve pano önizlemesi)."""
    with open(os.path.join(DERLEM, "az_satir_siparis.csv"), "rb") as f:
        r = admin_client.post("/api/import/preview", files={"file": ("a.csv", f, "text/csv")})
    assert r.status_code == 200, r.text
    j = r.json()
    assert set(j["suggested_mappings"]) == set(DATA_TYPES)
    assert all(v is None or isinstance(v, int) for v in j["suggested_mappings"]["orders"].values())
    assert "tanima_hata" not in j
    t = j["tanima"]["turler"]["orders"]
    assert t["quantity"]["sutun"] == 6 and t["quantity"]["kademe"] in (KESIN, ONERI)
    assert set(t["quantity"]) >= {"sutun", "kademe", "puan", "kanit", "kanitlar", "fark", "kesin_fark_esigi"}
    assert j["tanima"]["sutunlar"][6]["doluluk"] == 100 and j["tanima"]["sutunlar"][6]["ornek"]
    satirlar = ["Miktar\tBirim Fiyat\tTutar KDV Hariç"] + [
        f"{i}\t{i},50\t" + f"{i * (i + 0.5):.2f}".replace(".", ",") for i in range(1, 30)]
    metin = "\n".join(satirlar)
    r = admin_client.post("/api/import/paste/preview", json={"metin": metin})
    assert r.status_code == 200, r.text
    assert r.json()["tanima"]["turler"]["orders"]["quantity"]["sutun"] == 0


if __name__ == "__main__":                                  # doğruluk tablosu (rapor için)
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    satirlar = [_olc(ad) for ad in _dosyalar()]
    print("| Dosya | Tür | Satır | Alan | KESİN doğru | ÖNERİ doğru | KESİN yanlış | ÖNERİ yanlış | Kapsam | Süre |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    T = [0] * 6
    for s in satirlar:
        kd, od = s["kesin_dogru"], s["oneri_dogru"]
        print(f"| {s['ad']} | {s['veri_turu']} | {s['satir']} | {s['alan']} | {kd} | {od} | {len(s['kesin_yanlis'])} | "
              f"{len(s['oneri_yanlis'])} | %{100 * (kd + od) / s['alan']:.0f} | {s['sure']:.2f} sn |")
        for i, v in enumerate((s["alan"], kd, od, len(s["kesin_yanlis"]), len(s["oneri_yanlis"]), s["sure"])):
            T[i] += v
    print(f"| **TOPLAM** | | | {T[0]} | {T[1]} | {T[2]} | {T[3]} | {T[4]} | %{100 * (T[1] + T[2]) / T[0]:.1f} | "
          f"{T[5]:.1f} sn |")
    if "-v" in sys.argv:
        for s in satirlar:
            print(f"\n## {s['ad']}  eksik={s['eksik']}  kesin_yanlis={s['kesin_yanlis']}  oneri_yanlis={s['oneri_yanlis']}")
            for f, r in s["sonuc"].items():
                if r["kademe"] != YOK or f in s["dogru"]:
                    h = s["headers"][r["sutun"]] if r["sutun"] is not None else "-"
                    ok = "OK " if r["sutun"] == s["dogru"].get(f) else "XX "
                    print(f"  {ok}{f:18} {r['kademe']:6} {h:22} {r['kanit'][:150]}")
