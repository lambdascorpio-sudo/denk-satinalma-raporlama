"""Tur 63-E — kısa başlık kalıcı detektörü (karar 2026-10-18: "kısa başlık, üzerine gelince info… her tabloda").

- Rapor motorunun HER ölçüsü (tüm beyaz listeler + kilitli) kisa/ad/aciklama taşır; kisa ≤ KISA_EN_COK (15 — gerekçe
  app/services/kisaltmalar.py başında).
- Katalog ve çalıştırma yanıtı ölçü/sütun/grup için kisa/ad/aciklama döner; boş değer nedeni KOD + metin.
- Excel: başlık = kisa; ayrı "Açıklamalar" sayfası (kısa → tam ad → açıklama); neden ayrı sütun değil hücre NOTU.
- Sözlük tek kaynak: sunucu kisaltmalar.py ile web/src/lib/kisaltmalar.ts birebir; hazır rapor KISA_BASLIK'ı aynı tam ad
  için motorla aynı kısayı kullanır.
"""
import io
import json
import pathlib
import re

import openpyxl
import pytest

from tests import excel_yardim as EY
from app.services import kisaltmalar as KS
from app.services import rapor_motoru as R
from app.services import hazir_raporlar as HR

KOK = pathlib.Path(__file__).resolve().parent.parent


def _tum_olculer():
    return set(R._BD_MEASURES) | set(R.TEKLIF_OLCULER) | set(R.TALEP_OLCULER) | set(R.KILITLI_OLCULER)


def test_her_olcunun_kisa_ad_aciklamasi_var_ve_kisa_esigi_asmaz():
    eksik = _tum_olculer() - set(R.OLCU_BASLIK)
    assert not eksik, f"OLCU_BASLIK kaydı olmayan ölçü: {sorted(eksik)}"
    for k, b in R.OLCU_BASLIK.items():
        assert set(b) == {"kisa", "ad", "aciklama"}, k
        assert b["kisa"] and b["ad"], k
        assert len(b["kisa"]) <= KS.KISA_EN_COK, (k, b["kisa"])
        assert "(" not in b["kisa"], (k, b["kisa"])        # birim / kural başlığa değil açıklamaya


def test_ayni_kavram_ayni_kisaltma_hazir_raporla():
    """Aynı tam ad (ör. "Ortalama teklif birim fiyatı") hazır raporda ve motorda AYNI kısa başlığı alır."""
    motor = {b["ad"]: b["kisa"] for b in R.OLCU_BASLIK.values()}
    celisen = {ad: (k, motor[ad]) for ad, k in HR.KISA_BASLIK.items() if ad in motor and motor[ad] != k}
    assert not celisen, celisen
    # motorun kendi içinde: aynı tam ad tek kısa
    gor = {}
    for b in R.OLCU_BASLIK.values():
        assert gor.setdefault(b["ad"], b["kisa"]) == b["kisa"], b


def test_hazir_kisa_basliklar_esigi_asmaz():
    uzun = {ad: k for ad, k in HR.KISA_BASLIK.items() if len(k) > KS.KISA_EN_COK}
    assert not uzun, uzun


def test_baslik_bol_parantez_aciklamaya():
    assert KS.baslik_bol("Ay (teklif tarihi)") == {"kisa": "Ay", "ad": "Ay", "aciklama": "teklif tarihi"}
    assert KS.baslik_bol("Tutar (kendi para biriminde)")["kisa"] == "Tutar"
    b = KS.baslik_bol("Teklif veren tedarikçi sayısı")
    assert b["kisa"] == "Tklf veren ted." and len(b["kisa"]) <= KS.KISA_EN_COK
    with pytest.raises(ValueError):
        KS.baslik("Çok uzun bir kısa başlık", "x")


def test_web_sozlugu_sunucuyla_birebir():
    ts = (KOK / "web" / "src" / "lib" / "kisaltmalar.ts").read_text(encoding="utf-8")
    esik = int(re.search(r"export const KISA_EN_COK = (\d+)", ts).group(1))
    assert esik == KS.KISA_EN_COK
    blok = re.search(r"export const KELIMELER[^{]*\{(.*?)\n\}", ts, re.S).group(1)
    web = dict(re.findall(r"^\s*([^\s:]+): '([^']*)',?$", blok, re.M))
    assert web == KS.KELIMELER
    assert re.search(r"export const VERI_YOK = '([^']*)'", ts).group(1) == KS.VERI_YOK


def test_neden_kodu_metne_bilinmeyen_kod_veri_yok():
    assert R.neden_metni("para_birimi_karisik") == "birden çok para birimi — fiyat ortalanmaz (kur çevrilmez)"
    assert R.neden_metni("yeni_kod") == "veri yok"
    assert R.neden_metni(None) is None


def test_excel_baslik_kisa_neden_notta_aciklamalar_sayfasi():
    from app.routers.export import Notlu
    from app.routers.raporlar import _excel_satirlari, excel_aciklamalari
    olc = [{"key": "ortalama_tasarruf", "title": R.olcu_tanimi("ortalama_tasarruf")["title"], "bicim": "para",
            **R.olcu_basligi("ortalama_tasarruf")},
           {"key": "ort_birim_fiyat", "title": "Ortalama birim fiyat (…)", "bicim": "birim_fiyat",
            **R.olcu_basligi("ort_birim_fiyat")}]
    out = {"olculer": olc, "gruplar": [{"dim": "ay", "title": "Ay (teklif tarihi)", **KS.baslik_bol("Ay (teklif tarihi)")}],
           "sutunlar": [{"key": "tutar", "title": "Tutar (kendi para biriminde)", "tur": "money",
                         **KS.baslik_bol("Tutar (kendi para biriminde)")}],
           "satirlar": [{"tur": "satir", "hucreler": {"tutar": 5}, "degerler": {"ortalama_tasarruf": 3,
                         "ort_birim_fiyat": None}, "kalem": 1,
                         "olcu_birimleri": {"ort_birim_fiyat": {"neden": "para_birimi_karisik"}}}],
           "toplam": {"degerler": {"ortalama_tasarruf": 3, "ort_birim_fiyat": None}, "kalem": 1}}
    cols, rows = _excel_satirlari(out)
    basliklar = [c[0] for c in cols]
    assert basliklar[:4] == ["Ay", "Tutar", "Ort. tasarruf", "Ort. fiyat"]
    assert all("(" not in b for b in basliklar[:-1])            # kural/birim başlıkta değil
    hucre = rows[0][3]
    assert isinstance(hucre, Notlu) and hucre.deger is None and "para birimi" in hucre.not_
    assert rows[0][4] is None                                    # birim sütununa neden YAZILMAZ
    assert all(c[2] <= 40 for c in cols)                         # genişlik içerik kadar (sınırlı)
    ad, _c, ar = excel_aciklamalari(out)
    assert ad == "Açıklamalar"
    satir = {r[0]: r for r in ar}
    assert satir["Ort. tasarruf"][1] == "Ortalamaya göre tasarruf" and "kur çevrimli" in satir["Ort. tasarruf"][2]
    assert satir["Ay"][2] == "teklif tarihi"


def test_api_katalog_ve_excel(admin_client):
    k = admin_client.get("/api/raporlar/katalog")
    assert k.status_code == 200, k.text
    for o in k.json()["olculer"]:
        assert o["kisa"] and len(o["kisa"]) <= KS.KISA_EN_COK and o["ad"], o
    t = {"taban": "kalem", "olculer": ["harcama", "ort_birim_fiyat"], "gruplar": [], "suzgec": {"yil": None, "f": []}}
    y = admin_client.get("/api/raporlar/excel", params={"tanim": json.dumps(t)})
    assert y.status_code == 200, y.text
    wb = openpyxl.load_workbook(io.BytesIO(y.content))
    assert "Açıklamalar" in wb.sheetnames
    rap = next(iter(wb["Rapor"].iter_rows(values_only=True)))
    assert "Ort. fiyat" in rap and "Harcama" in rap and not any(str(h or "").startswith("Harcama (") for h in rap)
    ac = {r[0]: r for r in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True)}
    assert ac["Ort. fiyat"][1] == "Ortalama birim fiyat" and "kur çevrilmez" in ac["Ort. fiyat"][2]
    assert "TRY" in ac["Harcama"][2]


def test_api_calistir_kisa_ve_neden_kodu_metni(admin_client):
    t = {"taban": "kalem", "olculer": ["ort_birim_fiyat"], "gruplar": [], "suzgec": {"yil": None, "f": []}}
    r = admin_client.post("/api/raporlar/calistir", json={"tanim": t})
    if r.status_code == 405:
        r = admin_client.get("/api/raporlar/calistir", params={"tanim": json.dumps(t)})
    assert r.status_code == 200, r.text
    o = r.json()
    assert o["olculer"][0]["kisa"] == "Ort. fiyat" and o["olculer"][0]["aciklama"]
    assert all(c["kisa"] and len(c["kisa"]) <= KS.KISA_EN_COK for c in o["sutunlar"])
    # neden makinece KOD (olcu_birimleri[..].neden), metni sözlükte (dayanak.miktar_nedenleri) — kod + metin birlikte
    sozluk = o["dayanak"]["miktar_nedenleri"]
    assert sozluk["para_birimi_karisik"] == R.MIKTAR_NEDENLERI["para_birimi_karisik"]
    for b in (o["toplam"].get("olcu_birimleri") or {}).values():
        assert b["neden"] is None or b["neden"] in sozluk


# ── EK-2: liste kataloğu (TF.Sutun), rapor Excel'i yardımcı sütunları, Dayanak ─────────────────────────────────────────

def test_liste_katalogu_her_baslik_kisa_ya_da_sozlukte_kayitli():
    """GENEL tarama: tablo_filtre.STANDART'taki HER sütun (tüm tablolar). Başlık (`kisa`) ≤ 15; adı eşiği aşan standart
    sütun sözlükte (KS.KATALOG_KISA) KAYITLI olmalı (otomatik kesme yalnız dosyadan gelen serbest alana); aynı tabloda
    iki sütun aynı başlığı taşımaz; sözlükte kullanılmayan (bayat) kayıt yok."""
    from app.services import tablo_filtre as TF
    ihlal, kayitsiz, cakisan, kullanilan = [], [], [], set()
    for tablo, sutunlar in TF.STANDART.items():
        gor = {}
        for s in sutunlar:
            j = s.json(False)
            if not j.get("kisa") or len(j["kisa"]) > KS.KISA_EN_COK:
                ihlal.append((tablo, s.anahtar, j.get("kisa")))
            if len(s.ad) > KS.KISA_EN_COK:
                kullanilan.add(s.ad)
                if s.ad not in KS.KATALOG_KISA:
                    kayitsiz.append((tablo, s.anahtar, s.ad))
            if j["kisa"] in gor and gor[j["kisa"]] != s.anahtar:
                cakisan.append((tablo, j["kisa"], gor[j["kisa"]], s.anahtar))
            gor.setdefault(j["kisa"], s.anahtar)
            assert j["ad"] == s.ad                          # tam ad yanıtta kalır (sütun seçici, filtre, ipucu)
    assert not ihlal, f"başlık {KS.KISA_EN_COK} karakteri aşıyor: {ihlal}"
    assert not kayitsiz, f"uzun ad sözlükte kayıtlı değil (KS.KATALOG_KISA): {kayitsiz}"
    assert not cakisan, f"aynı tabloda aynı başlık: {cakisan}"
    bayat = set(KS.KATALOG_KISA) - kullanilan
    assert not bayat, f"sözlükte kullanılmayan kayıt: {bayat}"
    for ad, k in KS.KATALOG_KISA.items():
        assert len(ad) > KS.KISA_EN_COK and 0 < len(k) <= KS.KISA_EN_COK and "(" not in k, (ad, k)


def test_serbest_alan_basligi_kisalir_tam_ad_korunur():
    from app.services import tablo_filtre as TF
    s = TF.Sutun("alan:x", "Teslimat sorumlusu adı soyadı (depo)", "diger", "metin", kaynak_baslik="x")
    j = s.json(False)
    assert len(j["kisa"]) <= KS.KISA_EN_COK and j["ad"] == "Teslimat sorumlusu adı soyadı (depo)"
    assert KS.katalog_kisa("Gecikme (gün)") == "Gecikme (gün)"          # eşiğe sığan ad olduğu gibi


def test_api_liste_kataloglari_kisa_doner(admin_client):
    from app.services import tablo_filtre as TF
    for tablo in TF.TABLOLAR:
        r = admin_client.get(f"/api/tablolar/{tablo}/sutunlar")
        assert r.status_code == 200, (tablo, r.text)
        for s in r.json()["sutunlar"]:
            assert s["kisa"] and len(s["kisa"]) <= KS.KISA_EN_COK and s["ad"], (tablo, s)


def test_rapor_excel_yardimci_sutunlar_kisa_benzersiz():
    """"Kayıt sayısı (n)" ve "<kısa> · birimi" 15'i aşıyordu: başlık ≤ 15, benzersiz; tam adı Açıklamalar'da."""
    from app.routers.raporlar import KAYIT_SUTUNU, _excel_satirlari, excel_aciklamalari
    olc = [{"key": k, "title": R.olcu_tanimi(k)["title"], "bicim": b, **R.olcu_basligi(k)}
           for k, b in (("miktar", "miktar"), ("ort_birim_fiyat", "birim_fiyat"), ("diger_teklif_fiyat", "birim_fiyat"))]
    out = {"olculer": olc, "gruplar": [],
           "sutunlar": [{"key": "birim", "title": "Birim", "tur": "text", **KS.baslik_bol("Birim")}],
           "satirlar": [], "toplam": {"degerler": {k["key"]: None for k in olc}, "kalem": 0}}
    cols, _rows = _excel_satirlari(out)
    bas = [c[0] for c in cols]
    assert all(len(b) <= KS.KISA_EN_COK for b in bas), bas
    assert len(set(bas)) == len(bas), bas
    assert bas[-1] == KAYIT_SUTUNU == "Kayıt sayısı"
    assert "Miktar · birimi" in bas
    _ad, _c, ar = excel_aciklamalari(out)
    ac = {r[0]: r for r in ar}
    assert ac["Kayıt sayısı"][1] == "Kayıt sayısı (n)"
    birim_sutunlari = [b for b in bas if b.startswith("Birim ") or b.endswith("· birimi")]
    assert len(birim_sutunlari) == 3 and all(b in ac for b in birim_sutunlari), (birim_sutunlari, list(ac))


def test_dayanak_aciklamalar_satir_sayisi_yazmaz(admin_client):
    t = {"taban": "kalem", "olculer": ["harcama", "ort_birim_fiyat"], "gruplar": [], "suzgec": {"yil": None, "f": []}}
    y = admin_client.get("/api/raporlar/excel", params={"tanim": json.dumps(t)})
    assert y.status_code == 200, y.text
    wb = openpyxl.load_workbook(io.BytesIO(y.content))
    anahtarlar = [r[0] for r in wb["Dayanak"].iter_rows(values_only=True)]
    assert "Açıklamalar" in wb.sheetnames and "Satır sayısı" in anahtarlar
    assert not any(str(k or "").startswith("Satır sayısı: Açıklamalar") for k in anahtarlar), anahtarlar


def test_liste_excel_basligi_kisa_tam_ad_aciklamalarda(admin_client):
    sec = "order_no,amount_incl_tax,promised_date"
    y = admin_client.get("/api/export/order-items.xlsx", params={"sutunlar": sec})
    assert y.status_code == 200, y.text
    wb = openpyxl.load_workbook(io.BytesIO(y.content))
    bas = list(EY.basliklar(EY.veri_sayfasi(wb)))
    assert bas == ["Sipariş No", "KDV dahil tutar", "Termin"], bas
    ac = {r[0]: r for r in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True)}
    assert ac["KDV dahil tutar"][1] == "Tutar (KDV dahil)" and ac["Termin"][1] == "Teslim tarihi (termin)"
    assert not any(str(r[0] or "").startswith("Satır sayısı: Açıklamalar") for r in wb["Dayanak"].iter_rows(values_only=True))


def test_tesis_excel_basliklari_kisa_esigi_asmaz_firma_yaninda(admin_client, db_path):
    """Tur 77: "Tesis Kodu" ve "Tesis" başlığı kısaltılmaz, eşiği aşmaz, firma sütunlarının hemen sağında."""
    from app.routers.export import TESIS_SUTUNLARI
    from tests.test_tesis_yetki_detektor import _seed_tesis
    assert [c[0] for c in TESIS_SUTUNLARI] == ["Tesis Kodu", "Tesis"]
    for baslik in ("Tesis Kodu", "Tesis"):
        assert len(baslik) <= KS.KISA_EN_COK and "(" not in baslik
        assert KS.baslik_bol(baslik)["kisa"] == baslik
    _seed_tesis(db_path)
    y = admin_client.get("/api/export/orders.xlsx")
    assert y.status_code == 200, y.text
    wb = openpyxl.load_workbook(io.BytesIO(y.content))
    basliklar = EY.basliklar(EY.veri_sayfasi(wb))
    i = basliklar.index("Tesis Kodu")
    assert basliklar[i + 1] == "Tesis" and basliklar[i - 1] == "Firma"
    assert sum(1 for b in basliklar if str(b or "").startswith("Tesis")) == 2
