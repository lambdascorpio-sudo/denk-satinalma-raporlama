"""Mesaj 30 yayma (G2 eksikleri, Z1): indirmeler ekrandaki tablo filtresini izler.

- Hazır rapor Excel'i: ekranda süzülen rapor tablosu `tf` ile iner — sunucu AYNI kuralla (`tablo_filtre.tf_python`) süzer;
  Excel satırı = ekrandaki sonuç satırı. Dayanak'ta "N / M satır" notu.
- Fiyat Excel'i: açık şüphe/anomali listesi ek sayfası `liste_satir_suz=dahil` + `liste_satir=<kalem>` ile süzülür.
"""
import io

import openpyxl
import pytest

from app.services import tablo_filtre as TF
from tests import excel_yardim as EY
from tests.test_hazir_raporlar import veri  # noqa: F401  (fixture)


def _rapor_satirlari(r):
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    return wb, [list(s) for s in EY.veri_satirlari(wb["Rapor"])]     # Toplam / Genel toplam veri bloğunun dışında


def test_hazir_rapor_excel_tf_ile_ekrandaki_satirlar(veri):  # noqa: F811
    ekran = veri.get("/api/raporlar/hazir/tedarikci-harcama", params={"year": 2025}).json()
    t = ekran["tablo"]
    assert len(t["satirlar"]) >= 2
    ilk = t["sutunlar"][0]["anahtar"]
    hedef = t["satirlar"][0][ilk]
    tf = f"{ilk}:in:{hedef}"
    # beklenen = sunucu kuralı (istemci `tfSuz` ile eşitliği ortak fikstürle kanıtlı)
    kat = {c["anahtar"]: TF.Sutun(c["anahtar"], c["baslik"], "tablo", "metin") for c in t["sutunlar"][:1]}
    beklenen = TF.tf_python(t["satirlar"], TF.tf_coz(kat, [tf]))
    assert 1 <= len(beklenen) < len(t["satirlar"])
    r = veri.get("/api/raporlar/hazir/tedarikci-harcama.xlsx", params={"year": 2025, "tf": tf})
    assert r.status_code == 200, r.text
    wb, satirlar = _rapor_satirlari(r)
    assert len(satirlar) == len(beklenen)
    assert all(s[0] == hedef for s in satirlar)
    dayanak = " ".join(str(c) for row in wb["Dayanak"].iter_rows(values_only=True) for c in row if c)
    assert f"{len(beklenen)} / {len(t['satirlar'])} satır" in dayanak


def test_hazir_rapor_excel_tf_yoksa_tumu_bozuksa_400(veri):  # noqa: F811
    tum = veri.get("/api/raporlar/hazir/tedarikci-harcama.xlsx", params={"year": 2025})
    _, satirlar = _rapor_satirlari(tum)
    ekran = veri.get("/api/raporlar/hazir/tedarikci-harcama", params={"year": 2025}).json()
    assert len(satirlar) == len(ekran["tablo"]["satirlar"])
    assert veri.get("/api/raporlar/hazir/tedarikci-harcama.xlsx", params={"tf": "yok_boyle:in:x"}).status_code == 400


def test_fiyat_excel_acik_liste_filtreyi_izler(admin_client):
    from app.routers import export as EX
    t = EX._kalem_listesi("Fiyat anomalisi kalemleri", {"liste": [
        {"item_id": 1, "product_name": "a"}, {"item_id": 2, "product_name": "b"}, {"item_id": 3, "product_name": "c"}]})
    assert t.anahtar is not None
    assert [t.anahtar(r) for r in t.satirlar] == ["1", "2", "3"]

    class _Q:
        def __init__(self, d):
            self.d = d

        def get(self, k):
            v = self.d.get(k)
            return v[0] if isinstance(v, list) else v

        def getlist(self, k):
            v = self.d.get(k, [])
            return v if isinstance(v, list) else [v]

    class _R:
        def __init__(self, d):
            self.query_params = _Q(d)

    t2, notlar = EX.ekran_satir_suzgeci(_R({"liste_satir_suz": "dahil", "liste_satir": ["2"], "liste_filtre": ["Ürün içerir b"]}), t, onek="liste_")
    assert [r["product_name"] for r in t2.satirlar] == ["b"]
    assert "1 / 3 satır" in notlar[0] and "Ürün içerir b" in notlar[0]
    # ana tablonun parametresi ek listeyi süzmez (önek ayrı)
    t3, n3 = EX.ekran_satir_suzgeci(_R({"satir_suz": "dahil", "satir": ["2"]}), t, onek="liste_")
    assert len(list(t3.satirlar)) == 3 and n3 == []
    r = admin_client.get("/api/export/fiyat.xlsx", params={"liste": "anomali", "liste_satir_suz": "dahil", "liste_satir": ["999999"]})
    assert r.status_code == 200, r.text


# ── Z5: rapor oluşturucu Excel'i filtreyi izler; göreli tarih veri tarihine göre ─────────────────────────────────

from tests.test_rapor_motoru import para  # noqa: E402,F401  (fixture)

_KURUCU = {"taban": "tedarikci", "gruplar": ["firma"], "olculer": ["harcama", "otif"]}


def _kurucu_excel(c, tf=None):
    import json
    p = {"tanim": json.dumps(_KURUCU)}
    if tf:
        p["tf"] = tf
    r = c.get("/api/raporlar/excel", params=p)
    assert r.status_code == 200, r.text
    wb = openpyxl.load_workbook(io.BytesIO(r.content), data_only=True)    # Toplam formül: hesaplanmış değeri okunur
    ws = wb["Rapor"]
    satirlar = [*EY.veri_satirlari(ws), *EY.ara_toplamlar(wb), EY.toplam_satiri(ws)]
    dayanak = " ".join(str(v) for row in wb["Dayanak"].iter_rows(values_only=True) for v in row if v)
    return satirlar, dayanak


def test_rapor_kurucu_excel_filtreyi_izler_ara_toplam_suzulenden(para):  # noqa: F811
    """KAPI Z5-1: tablo filtresi açıkken Excel yalnız süzülen satırları taşır; grup ara toplamları ve Toplam SÜZÜLEN
    satırlardan yeniden hesaplanır (oran ölçüsü kalemlerden — satırların ortalaması değil); tümün toplamı yok."""
    import json
    tum = para.get("/api/raporlar/calistir", params={"tanim": json.dumps(_KURUCU)}).json()
    yap = [s for s in tum["satirlar"] if s["tur"] == "satir"]
    bir = [s for s in yap if s["hucreler"]["tedarikci"] == "Ted Bir"]
    assert 1 <= len(bir) < len(yap)
    tf = "s_tedarikci:in:Ted Bir"
    satirlar, dayanak = _kurucu_excel(para, tf)
    gruplar = [s for s in satirlar if isinstance(s[0], str) and "ara toplam" in s[0]]
    toplam = [s for s in satirlar if s[0] == "Toplam"]
    yapraklar = [s for s in satirlar if s not in gruplar and s not in toplam]
    assert len(yapraklar) == len(bir) and all(s[1] == "Ted Bir" for s in yapraklar)
    assert len(toplam) == 1
    h_sut, otif_sut, n_sut = 2, 3, 4
    assert toplam[0][h_sut] == pytest.approx(sum(s["degerler"]["harcama"] or 0 for s in bir))
    assert toplam[0][h_sut] != pytest.approx(tum["toplam"]["degerler"]["harcama"])
    assert toplam[0][n_sut] == sum(s["kalem"] for s in bir)
    g1 = next(s for s in gruplar if s[0].startswith("Firma Bir"))
    grup, f1 = None, []
    for x in tum["satirlar"]:
        grup = x["etiket"] if x["tur"] == "grup" else grup
        if x["tur"] == "satir" and grup == "Firma Bir" and x["hucreler"]["tedarikci"] == "Ted Bir":
            f1.append(x)
    assert g1[h_sut] == pytest.approx(sum(x["degerler"]["harcama"] or 0 for x in f1))
    # OTIF kalemlerden: Firma Bir · Ted Bir kalemleri OK, Hiç, OK → 2/3 (süzülmemiş grup 3/4 = 75)
    assert g1[otif_sut] == pytest.approx(200 / 3)
    assert f"Filtreli: {len(bir)} / {len(yap)} satır" in dayanak and "Tedarikçi" in dayanak
    # ekran aynı kuralla yeniden hesaplanmış grupları sunucudan alır (calistir + tf)
    s = para.get("/api/raporlar/calistir", params={"tanim": json.dumps(_KURUCU), "tf": tf}).json()
    assert [x["hucreler"]["tedarikci"] for x in s["satirlar"] if x["tur"] == "satir"] == ["Ted Bir"] * len(bir)
    assert s["toplam"]["degerler"]["harcama"] == pytest.approx(toplam[0][h_sut])
    assert s["dayanak"]["tablo_filtresi"]["satir"] == len(bir) and s["dayanak"]["tablo_filtresi"]["tum_satir"] == len(yap)


def test_rapor_kurucu_excel_tf_yoksa_tumu_bozuksa_400(para):  # noqa: F811
    import json
    satirlar, dayanak = _kurucu_excel(para)
    assert satirlar[-1][0] == "Toplam" and satirlar[-1][2] == pytest.approx(690) and "Filtreli" not in dayanak
    for kotu in ("yok_boyle:in:x", "s_tedarikci:gt:3"):
        assert para.get("/api/raporlar/excel", params={"tanim": json.dumps(_KURUCU), "tf": kotu}).status_code == 400
    # eşleşen satır yok: Toplam boş küme üzerinden (tümün toplamı yazılmaz)
    satirlar, dayanak = _kurucu_excel(para, "s_tedarikci:in:Hic Yok")
    assert [s for s in satirlar if s[0] != "Toplam"] == [] and "Filtreli: 0 / " in dayanak
    assert satirlar[-1][2] in (None, 0)


def test_hazir_rapor_veri_tarihi_ve_excel_goreli_tf(veri, db_path):  # noqa: F811
    """KAPI Z5-2: hazır rapor yanıtı `reference_date` taşır (firma kapsamı, yıla uymaz); Excel göreli tarihi AYNI veri
    tarihine göre süzer (ekran `refTarih`)."""
    import sqlite3
    c = sqlite3.connect(db_path)
    beklenen = c.execute("SELECT MAX(donem_tarihi) FROM purchase_orders WHERE donem_tarihi IS NOT NULL").fetchone()[0][:10]
    c.close()
    for p in ({}, {"year": int(beklenen[:4]) - 1}):
        assert veri.get("/api/raporlar/hazir/tedarikci-harcama", params=p).json()["reference_date"] == beklenen, p
    from app.routers import raporlar as RR

    class _Q:
        def getlist(self, k):
            return ["t:son_30:"] if k == "tf" else []

    class _R:
        query_params = _Q()

    out = {"tablo": {"sutunlar": [{"anahtar": "t", "baslik": "Tarih", "tur": "date"}],
                     "satirlar": [{"t": "2020-01-15"}, {"t": "2019-05-01"}]}, "reference_date": "2020-01-31"}
    kalan, notu = RR._hazir_tf(_R(), out)
    assert [r["t"] for r in kalan["tablo"]["satirlar"]] == ["2020-01-15"] and "1 / 2" in notu


def test_z5_hazir_excel_filtreliyken_genel_toplam_yok(veri):  # noqa: F811
    """KAPI Z5 ek: filtreli hazır rapor Excel'inde tümün toplamı ("Genel toplam (tüm kayıtlar)") süzülmüş satırların
    yanında DURMAZ; Toplam yalnız süzülen satırların formülü. Filtresizde genel toplam satırı yerinde."""
    ekran = veri.get("/api/raporlar/hazir/tedarikci-harcama", params={"year": 2025}).json()
    t = ekran["tablo"]
    ilk = t["sutunlar"][0]["anahtar"]
    tf = f"{ilk}:in:{t['satirlar'][0][ilk]}"
    tum = openpyxl.load_workbook(io.BytesIO(veri.get("/api/raporlar/hazir/tedarikci-harcama.xlsx",
                                                     params={"year": 2025}).content))["Rapor"]
    assert any(str(r[0]).startswith("Genel toplam") for r in tum.iter_rows(values_only=True) if r and r[0])
    r = veri.get("/api/raporlar/hazir/tedarikci-harcama.xlsx", params={"year": 2025, "tf": tf})
    ws = openpyxl.load_workbook(io.BytesIO(r.content))["Rapor"]
    satirlar = [row for row in ws.iter_rows(values_only=True) if row and row[0] is not None]
    assert not any(str(x[0]).startswith("Genel toplam") for x in satirlar)
    _, veri_satirlari = _rapor_satirlari(r)
    toplam = next(x for x in satirlar if str(x[0]).startswith("Toplam"))
    son = 1 + len(veri_satirlari)
    formuller = [(j, v) for j, v in enumerate(toplam) if isinstance(v, str) and v.startswith("=")]
    assert formuller
    degerli = EY.toplam_satiri(EY.kitap(r.content, degerli=True)["Rapor"])
    for j, v in formuller:
        harf = openpyxl.utils.get_column_letter(j + 1)
        assert v == f"=SUBTOTAL(109,{harf}2:{harf}{son})"       # yalnız süzülen satırların aralığı
        assert degerli[j] == pytest.approx(sum(s[j] for s in veri_satirlari if isinstance(s[j], (int, float))))


def test_rapor_kurucu_filtre_limitten_once_tum_satirlarda(para):  # noqa: F811
    """DENETIM-FILTRE B2: tablo filtresi limit'ten ÖNCE tüm satırlarda uygulanır. limit=5 iken filtreye uyan satır 6.
    sıradan sonra da varsa: sonuç/Excel onları SAYAR (satır sayısı, Toplam), görünen = süzülenin ilk 5'i, kesilen =
    süzülen − görünen, tablo_filtresi {satir: süzülen, tum_satir: tümü}."""
    import json
    tanim = {"taban": "kalem", "gruplar": [], "olculer": ["harcama"]}   # fikstür 7 kalem
    tum = para.get("/api/raporlar/calistir", params={"tanim": json.dumps({**tanim, "limit": 5000})}).json()
    yap = [s for s in tum["satirlar"] if s["tur"] == "satir"]
    limit = 5
    assert len(yap) > limit, f"fikstür {len(yap)} satır — limit ötesi satır yok"
    v = yap[-1]["hucreler"]["tedarikci"]                       # son satırın değeri → en az biri limit ötesinde
    uyan = [s for s in yap if s["hucreler"]["tedarikci"] == v]
    assert any(i >= limit for i, s in enumerate(yap) if s["hucreler"]["tedarikci"] == v)
    tf = f"s_tedarikci:in:{v}"
    p = {"tanim": json.dumps({**tanim, "limit": limit}), "tf": tf}
    s = para.get("/api/raporlar/calistir", params=p).json()
    gorunen = [x for x in s["satirlar"] if x["tur"] == "satir"]
    d = s["dayanak"]
    assert len(gorunen) == min(limit, len(uyan)) and all(x["hucreler"]["tedarikci"] == v for x in gorunen)
    assert d["satir"] == len(uyan) and s["toplam"]["satir"] == len(uyan)
    assert d["gosterilen_satir"] == len(gorunen) and d["kesilen_satir"] == len(uyan) - len(gorunen)
    assert d["tablo_filtresi"]["satir"] == len(uyan) and d["tablo_filtresi"]["tum_satir"] == len(yap)
    beklenen = sum(x["degerler"]["harcama"] or 0 for x in uyan)
    assert s["toplam"]["degerler"]["harcama"] == pytest.approx(beklenen)
    assert s["toplam"]["kalem"] == sum(x["kalem"] for x in uyan)
    # Excel aynı: Toplam süzülen TÜM satırlardan, Dayanak notu süzülen/tümü
    r = para.get("/api/raporlar/excel", params=p)
    assert r.status_code == 200, r.text
    wb = openpyxl.load_workbook(io.BytesIO(r.content), data_only=True)    # Toplam formül: hesaplanmış değeri okunur
    satirlar = list(wb["Rapor"].iter_rows(values_only=True))[1:]
    toplam = [x for x in satirlar if x[0] == "Toplam"]
    assert len(toplam) == 1 and toplam[0][len(s["sutunlar"])] == pytest.approx(beklenen)
    dayanak = " ".join(str(c) for row in wb["Dayanak"].iter_rows(values_only=True) for c in row if c)
    assert f"Filtreli: {len(uyan)} / {len(yap)} satır" in dayanak


def test_rapor_kurucu_filtre_tavan_asilinca_sessiz_kalmaz(para, monkeypatch):  # noqa: F811
    """KAPI (D2 eki): tablo filtresi SATIR_EN_COK tavanıyla süzer; satır sayısı tavanı aşarsa sessiz kalmaz —
    tablo_filtresi.tavan_asildi=true + tavan, Excel Dayanak'ta "Filtre yalnız ilk N satırda uygulandı — raporu daralt".
    Tavan aşılmayınca tavan_asildi=false ve Dayanak'ta bu satır yok."""
    import json
    from app.services import rapor_motoru as R
    tanim = {"taban": "kalem", "gruplar": [], "olculer": ["harcama"], "limit": 2}   # fikstür 7 kalem
    tf = "kalem:gt:0"
    p = {"tanim": json.dumps(tanim), "tf": tf}
    d = para.get("/api/raporlar/calistir", params=p).json()["dayanak"]["tablo_filtresi"]
    assert d["tavan_asildi"] is False and d["tavan"] == R.FILTRE_SATIR_EN_COK
    monkeypatch.setattr(R, "FILTRE_SATIR_EN_COK", 3)
    d = para.get("/api/raporlar/calistir", params=p).json()["dayanak"]["tablo_filtresi"]
    assert d["tavan_asildi"] is True and d["tavan"] == 3 and d["tum_satir"] > 3
    r = para.get("/api/raporlar/excel", params=p)
    assert r.status_code == 200, r.text
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    hucreler = [str(c) for row in wb["Dayanak"].iter_rows(values_only=True) for c in row if c]
    assert "Filtre yalnız ilk 3 satırda uygulandı — raporu daralt" in hucreler     # ayrı satır
