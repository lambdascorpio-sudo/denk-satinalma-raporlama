"""Tur 20A — eşleme sihirbazı (Mesaj 16 "Data") için önizleme yanıtına sütun kimlik kartı + sağlama verisi. UYDURMA veri.

Yeni alanlar (geriye uyumlu EK; mevcut alanlar aynen kalır):
- tanima.sutunlar[] başına: min, max, tarih_araligi, en_sik[{deger, adet}], desen[]
- ornek_satirlar{ilk[], dagitik[]} (≤200) · saglama{carpim, tarih, toplam} · kayit_karti[]
Hesap TÜM dosyadan (tanımanın tabakalı örneğinden değil). Dip toplam satırı işaretlenir, istatistikten dışlanır."""
import pytest

from app.routers import import_ as R

BASLIK = ["Sipariş No", "Kalem", "Onay Tarihi", "Tedarikçi", "Malzeme", "Miktar", "Birim", "Birim Fiyat",
          "Para Birimi", "Tutar (KDV Hariç)"]
PARALAR = ["TRY", "USD", "EUR"]


def _kayitlar(n=30, bozuk=(7,), yer_tutucu=(12,)):
    out = []
    for i in range(n):
        miktar = i + 1
        fiyat = 10 + (i % 4) * 2.5
        tutar = miktar * fiyat * (2 if i in bozuk else 1)
        tarih = "01.01.1975" if i in yer_tutucu else f"{1 + i % 28:02d}.03.2025"
        out.append([f"S-{1000 + i // 3}", str(1 + i % 3), tarih, "Uyd Tedarik A.Ş." if i % 2 else "Uyd Yapı Ltd. Şti.",
                    f"Uyd Malzeme {i}", str(miktar), "ADET", f"{fiyat:.2f}".replace(".", ","), PARALAR[i % 3],
                    f"{tutar:.2f}".replace(".", ",")])
    return out


def _csv(rows):
    return "\n".join(";".join(f'"{v}"' for v in r) for r in rows).encode("utf-8")


def _onizle(client, rows, **data):
    data = {k: ("true" if v is True else "false" if v is False else v) for k, v in data.items()}
    r = client.post("/api/import/preview", files={"file": ("u.csv", _csv(rows))}, data=data)
    assert r.status_code == 200, r.text
    return r.json()


def _sutun(res, baslik):
    return next(s for s in res["tanima"]["sutunlar"] if s["baslik"] == baslik)


@pytest.fixture(autouse=True)
def _bos_onbellek():
    R._ONBELLEK.bosalt()
    yield
    R._ONBELLEK.bosalt()


def _genel_toplam(rows):
    t = sum(float(r[9].replace(",", ".")) for r in rows)
    return ["Genel Toplam", "", "", "", "", "", "", "", "", f"{t:.2f}".replace(".", ",")]


@pytest.mark.parametrize("oto", [True, False])
def test_sutun_kimlik_karti_mevcut_alanlar_aynen_yeni_alanlar_ek(admin_client, oto):
    rows = _kayitlar()
    res = _onizle(admin_client, [BASLIK] + rows + [_genel_toplam(rows)], otomatik_baslik=oto)
    for s in res["tanima"]["sutunlar"]:
        for k in ("sutun", "baslik", "doluluk", "farkli", "tur", "ornek", "ortusme"):
            assert k in s, k
        for k in ("min", "max", "tarih_araligi", "en_sik", "desen"):
            assert k in s, k
    miktar = _sutun(res, "Miktar")
    assert (miktar["min"], miktar["max"]) == (1, 30)
    tutar = _sutun(res, "Tutar (KDV Hariç)")
    assert tutar["max"] < 1000                       # dip toplam satırı istatistiğe girmez
    para = _sutun(res, "Para Birimi")
    assert {"deger": "TRY", "adet": 10} in para["en_sik"]
    assert "para_birimi" in para["desen"]
    birim = _sutun(res, "Birim")
    assert "sabit" in birim["desen"] and "birim_metni" in birim["desen"]
    assert "sirali" in _sutun(res, "Kalem")["desen"]
    assert "tekrarsiz" in _sutun(res, "Malzeme")["desen"]
    tarih = _sutun(res, "Onay Tarihi")
    assert tarih["tarih_araligi"]["min"] == "2025-03-01" and tarih["tarih_araligi"]["max"] == "2025-03-28"
    assert tarih["min"] is None and tarih["max"] is None
    assert "yer_tutucu_tarih" in tarih["desen"]


@pytest.mark.parametrize("oto", [True, False])
def test_saglama_carpim_tarih_toplam(admin_client, oto):
    rows = _kayitlar()
    res = _onizle(admin_client, [BASLIK] + rows + [_genel_toplam(rows)], otomatik_baslik=oto)
    sg = res["saglama"]
    c = sg["carpim"]
    assert c["durum"] == "hesaplandi"
    assert (c["tutan"], c["toplam"]) == (29, 30)    # karışık para birimi satır satır: yalnız bozuk satır tutmaz
    assert 1 <= len(c["ornekler"]) <= 3
    assert c["ornekler"][0]["sira"] == 8 and c["ornekler"][0]["tutuyor"] is False
    t = sg["tarih"]
    assert (t["min"], t["max"]) == ("2025-03-01", "2025-03-28")
    yer = [s for s in t["supheli"] if s["neden"] == "yer_tutucu"]
    assert yer and yer[0]["adet"] == 1 and yer[0]["deger"] == "1975-01-01"
    top = sg["toplam"]
    assert top["yazilacak"] == 30
    assert top["dosya"] == 31
    d = top["dip_toplam_satiri"]
    assert d is not None and "Genel Toplam" in d["metin"] and d["genel"] is True


def test_tutar_yoksa_carpim_yapilamadi_hata_degil(admin_client):
    rows = [r[:9] for r in _kayitlar()]
    res = _onizle(admin_client, [BASLIK[:9]] + rows, otomatik_baslik=True)
    c = res["saglama"]["carpim"]
    assert c["durum"] == "yapilamadi" and c["neden"]
    assert c["tutan"] is None and c["toplam"] is None and c["ornekler"] == []
    assert res["saglama"]["toplam"]["dip_toplam_satiri"] is None
    assert res["saglama"]["toplam"]["yazilacak"] == 30


def test_tum_dosyadan_hesap_ornekten_degil_ve_ornek_satirlar(admin_client):
    rows = _kayitlar(n=5000, bozuk=(), yer_tutucu=(4321,))
    rows[1][5] = "99999"                              # tabakalı örnekte olmayan tek uç değer
    rows[1][9] = f"{99999 * 10:.2f}".replace(".", ",")
    res = _onizle(admin_client, [BASLIK] + rows, otomatik_baslik=True)
    assert res["tanima"].get("ornek")                 # tanıma örnekle çalıştı (dayanak açık)
    assert _sutun(res, "Miktar")["max"] == 99999
    yer = [s for s in res["saglama"]["tarih"]["supheli"] if s["neden"] == "yer_tutucu"]
    assert yer and yer[0]["adet"] == 1
    assert res["saglama"]["carpim"]["toplam"] == 5000
    o = res["ornek_satirlar"]
    assert len(o["ilk"]) + len(o["dagitik"]) <= 200
    assert [r["sira"] for r in o["ilk"][:3]] == [1, 2, 3]
    assert len(o["ilk"][0]["degerler"]) == len(BASLIK)
    siralar = {r["sira"] for r in o["dagitik"]}
    assert 5000 in siralar                            # son satır
    uc = [r for r in o["dagitik"] if r["sira"] == 2]
    assert uc and any(u["sutun"] == 5 and u["yon"] == "max" for u in uc[0]["uc"])


def test_kayit_karti_kaydedilecek_bicimde(admin_client):
    rows = _kayitlar()
    res = _onizle(admin_client, [BASLIK] + rows, otomatik_baslik=True)
    kk = res["kayit_karti"]
    assert 2 <= len(kk) <= 3
    k = kk[0]
    assert k["veri_turu"] == "orders"
    alan = {a["alan"]: a for a in k["alanlar"]}
    assert isinstance(alan["quantity"]["deger"], float)
    assert alan["approval_date"]["deger"] is None or len(alan["approval_date"]["deger"]) == 10
    satir = rows[k["sira"] - 1]
    assert alan["order_no"]["ham"] == satir[0]


def _sonuc(esleme):
    return {"headers": BASLIK, "suggested_mappings": {"orders": esleme}, "tanima": None,
            "tur_onerisi": {"veri_turleri": ["orders"]}}


ESLEME = {"order_no": 0, "approval_date": 2, "supplier_name": 3, "product_name": 4, "quantity": 5, "unit": 6,
          "unit_price": 7, "currency": 8, "amount_excl_tax": 9}


def test_yer_degistirme_miktar_kalem_ters_eslenmis():
    rows = _kayitlar(n=60, bozuk=(), yer_tutucu=())
    for i, r in enumerate(rows):                      # kalem sıra no 1..12 (tutar bununla tutmaz)
        r[1] = str(1 + i % 12)
    ters = {**ESLEME, "quantity": 1}                  # Miktar ← Kalem sütunu (B↔E benzeri)
    sg = R._sihirbaz_verisi(_sonuc(ters), rows, None)["saglama"]
    assert sg["carpim"]["tutan"] / sg["carpim"]["toplam"] < 0.5
    yd = sg["yer_degistirme"]
    assert yd is not None
    assert (yd["a_sutun"], yd["b_sutun"]) == (1, 5)
    assert yd["onceki_oran"] < 50 and yd["sonraki_oran"] > 90


def test_yer_degistirme_dogru_eslemede_ve_tutarsizda_null():
    rows = _kayitlar(n=60, bozuk=(), yer_tutucu=())
    sg = R._sihirbaz_verisi(_sonuc(ESLEME), rows, None)["saglama"]
    assert sg["carpim"]["tutan"] == 60 and sg["yer_degistirme"] is None
    yok = {k: v for k, v in ESLEME.items() if k != "amount_excl_tax"}
    sg = R._sihirbaz_verisi(_sonuc(yok), rows, None)["saglama"]
    assert sg["carpim"]["durum"] == "yapilamadi" and sg["yer_degistirme"] is None
    bozuk = _kayitlar(n=60, bozuk=tuple(range(60)), yer_tutucu=())   # hiçbir sütunla tutmuyor: öneri yok
    sg = R._sihirbaz_verisi(_sonuc(ESLEME), bozuk, None)["saglama"]
    assert sg["carpim"]["tutan"] == 0 and sg["yer_degistirme"] is None


def _sayi(v: float) -> str:
    return f"{v:.2f}".replace(".", ",")


def test_t20c_carpim_kdv_dahil_tutar_kdv_carpaniyla_tutar():
    """DENETIM-20 bulgu 1: KDV dahil yol (import_._carpim_say, KDV_CARPANLARI). KDV hariç eşlemede aynı satırlar
    tutmaz; KDV dahil eşlemede %20 çarpanla tutar — KDV_CARPANLARI boşaltılırsa kırmızı."""
    rows = _kayitlar(n=60, bozuk=(), yer_tutucu=())
    for r in rows:
        r[9] = _sayi(float(r[5]) * float(r[7].replace(",", ".")) * 1.20)
    haric = R._sihirbaz_verisi(_sonuc(ESLEME), rows, None)["saglama"]["carpim"]
    assert haric["kdv_dahil"] is False and (haric["tutan"], haric["toplam"]) == (0, 60)
    dahil_esleme = {**{k: v for k, v in ESLEME.items() if k != "amount_excl_tax"}, "amount_incl_tax": 9}
    c = R._sihirbaz_verisi(_sonuc(dahil_esleme), rows, None)["saglama"]["carpim"]
    assert c["durum"] == "hesaplandi" and c["kdv_dahil"] is True
    assert (c["tutan"], c["toplam"]) == (60, 60)


def test_t20c_carpimda_fiyati_dolu_toplam_satiri_dislanir():
    """DENETIM-20 bulgu 2: miktar/fiyat/tutarı DOLU 'Genel Toplam' satırı çarpım sağlamasına girmez
    (import_._carpim_say `disla`) — dışlama kapatılırsa sınanan 31'e, tutan oranı düşer."""
    rows = _kayitlar(n=30, bozuk=(), yer_tutucu=())
    miktar = sum(float(r[5]) for r in rows)
    toplam = sum(float(r[9].replace(",", ".")) for r in rows)
    genel = ["Genel Toplam", "", "", "", "", _sayi(miktar), "", "10,00", "", _sayi(toplam)]
    assert abs(miktar * 10 - toplam) > 1                # satır kendi içinde çarpımı TUTMAZ (girerse görünür)
    sg = R._sihirbaz_verisi(_sonuc(ESLEME), rows + [genel], None)["saglama"]
    assert sg["toplam"]["toplam_satiri"] == 1 and sg["toplam"]["yazilacak"] == 30
    c = sg["carpim"]
    assert (c["tutan"], c["toplam"], c["atlanan"]) == (30, 30, 0)


def test_t20c_yer_degistirme_fatura_tutarini_satir_tutarina_tasimaz():
    """DENETIM-20 şüphe 2: yalnız Fatura Tutarı eşli (satır tutarı sütunu eşsiz) iken 'tutar' rolünde yer değiştirme
    önerilmez — 'Değiştir' satır tutarını fatura_tutari ALANINA yazardı (doğrusu amount_excl_tax eşlemek)."""
    rows = _kayitlar(n=60, bozuk=(), yer_tutucu=())
    fatura = {}
    for r in rows:
        fatura[r[0]] = fatura.get(r[0], 0.0) + float(r[9].replace(",", "."))
    rows = [r + [_sayi(fatura[r[0]] + 1000)] for r in rows]
    esleme = {**{k: v for k, v in ESLEME.items() if k != "amount_excl_tax"}, "fatura_tutari": 10}
    sonuc = {**_sonuc(esleme), "headers": BASLIK + ["Fatura Tutarı"]}
    sg = R._sihirbaz_verisi(sonuc, rows, None)["saglama"]
    assert sg["carpim"]["durum"] == "hesaplandi" and sg["carpim"]["tutan"] == 0
    assert sg["yer_degistirme"] is None


def test_kayit_kartinda_yer_tutucu_tarih_bos_yazilir(admin_client):
    rows = _kayitlar(n=3, bozuk=(), yer_tutucu=(0, 1, 2))
    res = _onizle(admin_client, [BASLIK] + rows, otomatik_baslik=True)
    for k in res["kayit_karti"]:
        a = next(a for a in k["alanlar"] if a["alan"] == "approval_date")
        assert a["ham"] == "01.01.1975" and a["deger"] is None and a["not"]
