"""Tur 79-A: dönem özeti Not sütununda önceki teklif durumu (uydurma veri). Tasarruf ölçüleri DEĞİŞMEZ: yeni bilgi yalnız
`urunler[].neden` ve `dayanak.onceki_durum_*`. İstisna (Tur 81): önceki siparişin çok tedarikçili seti olan peş peşe alım
tasarrufa girer (tests/test_t81_pes_pese_tasarruf.py); burada yalnız Not kalan peş peşe sınıfı sınanır."""
import copy
import io
import json
import re
import sqlite3
from datetime import date, timedelta

import pytest

from app.services.analytics import donem_ozeti as DO
from app.services.analytics import icgoru as I
from app.services.analytics import onceki_durum as OD
from tests.test_hazir_raporlar import VERI, _kul
from tests.test_tesis_yetki_detektor import _tesis_ver

SIP = date(2026, 10, 20)
Q = {"bas": (SIP - timedelta(days=2)).isoformat(), "bit": SIP.isoformat(), "n": 50}


def _g(n):
    return (SIP - timedelta(days=n)).isoformat()


def _t(n):
    return (SIP - timedelta(days=n)).strftime("%d.%m.%Y")


# Tur 93: dönem özeti Not'unun kısa biçimi — "Önceki GG.AA.YYYY: N teklif · …" (DO.kisa_not)
_ONCEKI = re.compile(r"Önceki \d{2}\.\d{2}\.\d{4}: ")


# ürün kodu → (sipariş talep no, birim, para birimi, sipariş fiyatı, teklifler)
# teklif: (firma, talep no, tedarikçi, fiyat, birim, para birimi, gün önce)
SENARYO = {
    # K1: sipariş eski talep nosunu taşır, talepte yalnız kazanan var; daha eski çok teklifli set tercih edilir
    "K1": ("T-K1", "AD", "TRY", 100.0, [(1, "T-K1", 1, 100.0, "AD", "TRY", 10), (1, "T-K1E", 1, 100.0, "AD", "TRY", 20),
                                        (1, "T-K1E", 2, 110.0, "AD", "TRY", 20), (1, "T-K1E", 3, 120.0, "AD", "TRY", 20)]),
    # K2: en yeni set (30 gün içinde) tek teklifli; eski çok teklifli set o tarihi de yazar
    "K2": ("T-K2", "AD", "TRY", 100.0, [(1, "T-K2Y", 1, 99.0, "AD", "TRY", 5), (1, "T-K2E", 1, 96.0, "AD", "TRY", 100),
                                        (1, "T-K2E", 2, 90.0, "AD", "TRY", 100)]),
    # K3: 30 günden eski, 365 içinde: mevcut kural hesap dışı bırakır
    "K3": ("T-K3", "AD", "TRY", 100.0, [(1, "T-K3E", 1, 100.2, "AD", "TRY", 60), (1, "T-K3E", 2, 115.0, "AD", "TRY", 60)]),
    # K4: yalnız başka firmada teklif var, ürün koduyla bulunur
    "BF": ("T-BF", "AD", "TRY", 100.0, [(2, "T-BF2", 1, 100.0, "AD", "TRY", 7), (2, "T-BF2", 2, 105.0, "AD", "TRY", 7),
                                        (2, "T-BF2", 3, 107.0, "AD", "TRY", 7)]),
    "BIRIM": ("T-B", "AD", "TRY", 100.0, [(1, "T-BE", 1, 100.0, "KG", "TRY", 12), (1, "T-BE", 2, 90.0, "KG", "TRY", 12)]),
    "PB": ("T-P", "AD", "TRY", 100.0, [(1, "T-PE", 1, 3.0, "AD", "USD", 12), (1, "T-PE", 2, 3.3, "AD", "USD", 12)]),
    "DUSUK": ("T-D", "AD", "TRY", 95.0, [(1, "T-DE", 1, 100.0, "AD", "TRY", 40), (1, "T-DE", 2, 104.0, "AD", "TRY", 40)]),
    "YOK": ("T-Y", "AD", "TRY", 100.0, []),
    "ESKI": ("T-E", "AD", "TRY", 100.0, [(1, "T-EE", 1, 100.0, "AD", "TRY", 400), (1, "T-EE", 2, 90.0, "AD", "TRY", 400)]),
    "SONRA": ("T-S", "AD", "TRY", 100.0, [(1, "T-SE", 1, 100.0, "AD", "TRY", -3), (1, "T-SE", 2, 90.0, "AD", "TRY", -3)]),
    # kıyaslı kalem: tasarruf hesaplanır, durum yazılmaz
    "KIYAS": ("T-KI", "AD", "TRY", 100.0, [(1, "T-KI", 1, 100.0, "AD", "TRY", 3), (1, "T-KI", 2, 110.0, "AD", "TRY", 3)]),
}
TEDARIKCI = [(1, "Alfa Ambalaj", "1001", "T1"), (2, "Beta Plastik", "1002", "T2"), (3, "Gama Kimya", "1003", "T3")]


def _kur(db_path, teklif=True):
    from app.database import anahtar_tamamla
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Firma A')")
    c.execute("INSERT INTO companies(id, code, name) VALUES (2, 'B01', 'Firma B')")
    c.executemany("INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (?, ?, ?, ?)", TEDARIKCI)
    oid = 100
    for i, (kod, (talep, birim, pb, fiyat, teklifler)) in enumerate(SENARYO.items(), 1):
        c.execute("INSERT INTO products(id, code, name, unit) VALUES (?, ?, ?, ?)", (i, kod, f"Urun {kod}", birim))
        for firma, qt, ted, qf, qb, qpb, gun in (teklifler if teklif else []):
            c.execute("INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, "
                      "unit, currency, quote_date) VALUES (?, ?, ?, ?, ?, ?, 2, ?, ?, ?)",
                      (f"R-{qt}", qt, ted, firma, i, qf, qb, qpb, _g(gun)))
        oid += 1
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, "
                  "order_type, currency, exchange_rate, source) VALUES (?, ?, 1, 1, ?, ?, 'PO001', ?, 1.0, 'SA')",
                  (oid, f"S-{kod}", SIP.isoformat(), SIP.isoformat(), pb))
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, currency, "
                  "internal_req_no) VALUES (?, ?, 2, ?, ?, ?, ?, ?)", (oid, i, birim, fiyat, fiyat * 2, pb, talep))
    anahtar_tamamla(c)
    c.commit()
    c.close()
    I.onbellek_temizle()


@pytest.fixture
def c(admin_client, db_path):
    _kur(db_path)
    return admin_client


def _oz(cl, **p):
    r = cl.get("/api/quotes/donem-ozeti", params={**Q, **p})
    assert r.status_code == 200, r.text
    return r.json()


def _u(oz, kod):
    return next(u for u in oz["urunler"] if u["product_code"] == kod)


def test_k1_kendi_talebinde_yalniz_kazanan_eski_cok_teklifli_set(c):
    u = _u(_oz(c), "K1")
    assert u["diger_fiyat"] is None and u["ort_tasarruf_try"] is None
    assert f"Önceki {_t(20)}: 3 teklif · fiyat aynı · son {_t(10)} tek teklif" in u["neden"]
    assert DO.DIGER_YOK not in u["neden"]


def test_k2_en_yeni_set_tek_teklifli_yuzde_yuksek(c):
    u = _u(_oz(c), "K2")
    assert u["diger_fiyat"] is None
    assert f"Önceki {_t(100)}: 2 teklif · sipariş %4,2 yüksek · son {_t(5)} tek teklif" in u["neden"]


def test_k3_otuz_gunden_eski_set_esik_icinde_ayni(c):
    u = _u(_oz(c), "K3")
    assert u["diger_fiyat"] is None and f"Önceki {_t(60)}: 2 teklif · fiyat aynı" in u["neden"]


def test_dusuk_fiyat_yazilir(c):
    assert f"Önceki {_t(40)}: 2 teklif · sipariş %5,0 düşük" in _u(_oz(c), "DUSUK")["neden"]


def test_baska_firma_koda_gore_bulunur_tedarikci_adi_yazilmaz(c):
    n = _u(_oz(c), "BF")["neden"]
    assert f"Önceki {_t(7)}: 3 teklif · başka firmada · fiyat aynı" in n
    assert not any(ad in n for _, ad, _, _ in TEDARIKCI)


def test_yetkisiz_firma_gorulmez(c):
    kisitli = _kul(c, "u_t79a", VERI, firmalar=[1])
    oz = _oz(kisitli)
    n = _u(oz, "BF")["neden"]
    assert "başka firmada" not in n and "Teklif yok · 365 günde önceki teklif de yok" in n
    assert "T-BF2" not in json.dumps(oz, ensure_ascii=False)


def test_birim_farkli_kiyaslanmaz(c):
    # Tur 91-B (karar 2026-11-25): birim farkı Not'ta birimi söyler ("birim farklı (teklif KG, sipariş AD)")
    assert f"Önceki {_t(12)}: 2 teklif · birim farklı (" in _u(_oz(c), "BIRIM")["neden"]
    assert ", kıyas yok" in _u(_oz(c), "BIRIM")["neden"]


def test_para_birimi_farkli_kur_cevrilmez(c):
    # Tur 91-B (karar 2026-11-25): farklı para birimi TL karşılığıyla kıyaslanır; fikstürde ne teklif ne sipariş kuru var →
    # neden "para birimi farklı" değil "kur yok" (veri yok, kıyas yok)
    n = _u(_oz(c), "PB")["neden"]
    assert f"Önceki {_t(12)}: 2 teklif · kur yok (" in n and ", kıyas yok" in n
    assert "para birimi farklı" not in n


@pytest.mark.parametrize("kod", ["YOK", "ESKI", "SONRA"])
def test_hic_yok_365_disi_ve_siparisten_sonraki_teklif(c, kod):
    u = _u(_oz(c), kod)
    assert "Teklif yok · 365 günde önceki teklif de yok" in u["neden"] and "· sipariş" not in u["neden"]


def test_kiyasli_kaleme_durum_yazilmaz(c):
    u = _u(_oz(c), "KIYAS")
    assert u["diger_fiyat"] == 110.0 and u["ort_tasarruf_try"] == 20.0
    assert not _ONCEKI.search(u["neden"] or "")


def test_dayanak_notu_sayilir_hesaba_girmez(c):
    oz = _oz(c)
    # K1, K2, K3, BF, BIRIM, PB, DUSUK bulundu; YOK, ESKI, SONRA, KIYAS sayılmaz
    assert oz["dayanak"]["onceki_durum_kalem"] == 7
    assert oz["dayanak"]["onceki_durum_notu"] == "0 peş peşe alım, 7 önceki teklif, 0 tek teklif; tasarruf hesabına girmez"


def _sade(oz):
    x = copy.deepcopy(oz)
    for u in x["urunler"]:
        u.pop("neden", None)
    for k in ("onceki_durum_kalem", "onceki_durum_notu"):
        x["dayanak"].pop(k, None)
    return x


def test_tasarruf_degismedi_ayni_parametreli_yanit(c, monkeypatch):
    sonra = _oz(c)
    monkeypatch.setattr(OD, "durum_dizini", lambda conn: None)      # eski davranış: durum yazılmaz
    once = _oz(c)
    assert once["dayanak"]["onceki_durum_kalem"] == 0 and once["dayanak"]["onceki_durum_notu"] is None
    # Tur 42 notu ("Önceki teklif: tarih, talep") mevcut kuraldır, kalır; yeni cümle " · N teklif" / "günde yok" yazılmaz
    assert not any(" teklif · " in (u["neden"] or "") or "günde yok" in (u["neden"] or "") for u in once["urunler"])
    assert _sade(once) == _sade(sonra)
    for ad in ("tasarruf_tum", "tasarruf_ilk_n", "harcama_tum_try", "harcama_ilk_n_try"):
        assert once[ad] == sonra[ad]


def test_tasarruf_ucu_ve_kaynak_durumu_okumaz(c):
    """Tasarruf bulucunun yanıtı önceki durumdan habersiz: alan adı geçmez."""
    t = c.get("/api/quotes/savings", params={"bas": Q["bas"], "bit": Q["bit"]})
    assert t.status_code == 200, t.text
    assert "onceki_durum" not in t.text


def test_teklif_verisi_yoksa_durum_yazilmaz(admin_client, db_path):
    _kur(db_path, teklif=False)
    oz = _oz(admin_client)
    assert oz["dayanak"]["onceki_durum_kalem"] == 0
    assert not any(_ONCEKI.search(u["neden"] or "") for u in oz["urunler"])


def test_teklif_kapsam_disiyken_durum_yazilmaz(c, monkeypatch):
    from app.services.analytics import tasarruf as T
    monkeypatch.setattr(T, "kapsam_disi_durumu", lambda tur: {"tur": tur, "neden": "kural gizliyor"})
    I.onbellek_temizle()
    oz = _oz(c)
    assert oz["dayanak"]["onceki_durum_kalem"] is None and oz["dayanak"]["onceki_durum_notu"] is None
    assert not any(_ONCEKI.search(u["neden"] or "") for u in oz["urunler"])


def test_hazir_rapor_ve_excel_ayni_metin_kesilmeden(c):
    import openpyxl
    bek = f"Önceki {_t(20)}: 3 teklif · fiyat aynı · son {_t(10)} tek teklif"
    r = c.get("/api/raporlar/hazir/donem-ozeti", params=Q)
    assert r.status_code == 200, r.text
    assert bek in r.text and "0 peş peşe alım, 7 önceki teklif, 0 tek teklif" in r.text
    x = c.get("/api/raporlar/hazir/donem-ozeti.xlsx", params=Q)
    assert x.status_code == 200
    kitap = openpyxl.load_workbook(io.BytesIO(x.content))
    hucre = [str(h.value) for s in kitap.worksheets for sat in s.iter_rows() for h in sat if h.value is not None]
    assert any(bek in h for h in hucre)
    assert any("0 peş peşe alım, 7 önceki teklif, 0 tek teklif" in h for h in hucre)


def test_satir_notu_kismi_ve_farkli_durum():
    ks = [{"item_id": 1, "donem_tarihi": "2026-10-01", "onceki_durum": {"metin": "A", "bulundu": True, "teklif": 2}},
          {"item_id": 2, "donem_tarihi": "2026-10-05", "onceki_durum": {"metin": "B", "bulundu": True, "teklif": 1}},
          {"item_id": 3, "donem_tarihi": "2026-10-09", "onceki_durum": None}]
    assert DO._durum_notu(ks) == ["2 kalem: B (+1 farklı durum)"]
    assert DO._durum_notu(ks[:2]) == ["B (+1 farklı durum)"]
    assert DO._durum_notu(ks[2:]) == []


def test_belirsiz_urun_anahtari_baglanmaz():
    q = {"id": 1, "company_id": 1, "product_id": 9, "code": "X", "qkey": "X", "internal_req_key": "T", "rfq_no": None,
         "supplier_id": 1, "supplier_vkn": None, "price": 5.0, "unit": "AD", "currency": "TRY", "quote_date": "2026-10-01"}
    dz = OD.teklif_dizini([q], {(1, 2, "X"), (1, 3, "X")}, set())
    k = {"company_id": 1, "product_id": 2, "product_code": "X", "donem_tarihi": "2026-10-20", "unit": "AD",
         "currency": "TRY", "unit_price": 5.0, "supplier_id": 1, "supplier_vkn": None}
    assert OD.onceki_teklif_durumu(k, dz, 365) is None


def test_saf_fonksiyon_dizin_yoksa_none():
    k = {"company_id": 1, "product_id": 1, "product_code": "X", "donem_tarihi": "2026-10-20", "unit": "AD",
         "currency": "TRY", "unit_price": 1.0, "supplier_id": 1, "supplier_vkn": None}
    assert OD.onceki_teklif_durumu(k, None, 365) is None
    assert OD.onceki_teklif_durumu({**k, "donem_tarihi": None}, {"firma": {}, "kod": {}, "belirsiz": set(), "kazanan": {}}, 365) is None


# ═══ Sınıflar: peş peşe alım · önceki teklif · tek teklif · kendi setinde kıyassız · yok ═══════════════════════════

# ürün kodu → (talep no, sipariş fiyatı, teklifler, önceki siparişler)
# teklif: (firma, talep no, tedarikçi, fiyat, birim, para birimi, gün önce)
# önceki sipariş: (firma, tedarikçi, fiyat, birim, para birimi, gün önce, kalem durumu)
SINIF = {
    "PP": ("T-PP", 100.0, [], [(1, 1, 100.4, "AD", "TRY", 30, None), (1, 1, 100.0, "AD", "TRY", 50, None)]),
    "PPT": ("T-PPT", 100.0, [(1, "T-PPTE", 1, 100.0, "AD", "TRY", 40), (1, "T-PPTE", 2, 110.0, "AD", "TRY", 40),
                             (1, "T-PPTE", 3, 120.0, "AD", "TRY", 40)], [(1, 1, 100.0, "AD", "TRY", 30, None)]),
    "PPK": ("T-PPK", 100.0, [(1, "T-PPK", 1, 100.0, "AD", "TRY", 5)], [(1, 1, 100.0, "AD", "TRY", 30, None)]),
    "PPB": ("T-PPB", 100.0, [(2, "T-PPB2", 1, 100.0, "AD", "TRY", 9), (2, "T-PPB2", 2, 105.0, "AD", "TRY", 9)],
            [(1, 1, 100.0, "AD", "TRY", 30, None)]),
    "TEK": ("T-TEK", 100.0, [(1, "T-TEK", 1, 100.0, "AD", "TRY", 5)], []),
    "TEKS": ("T-TEKS", 100.0, [(1, "T-TEKS", 1, 100.0, "AD", "TRY", -2)], []),
    "KB": ("T-KB", 100.0, [(1, "T-KB", 1, 100.0, "KG", "TRY", 5), (1, "T-KB", 2, 90.0, "KG", "TRY", 5)], []),
    "KP": ("T-KP", 100.0, [(1, "T-KP", 1, 3.0, "AD", "USD", 5), (1, "T-KP", 2, 3.3, "AD", "USD", 5)], []),
    "DT": ("T-DT", 100.0, [], [(1, 2, 100.0, "AD", "TRY", 30, None)]),
    "FF": ("T-FF", 100.0, [], [(1, 1, 101.0, "AD", "TRY", 30, None)]),
    "FB": ("T-FB", 100.0, [], [(2, 1, 100.0, "AD", "TRY", 30, None)]),
    "UB": ("T-UB", 100.0, [], [(1, 1, 100.0, "KG", "TRY", 30, None)]),
    "UP": ("T-UP", 100.0, [], [(1, 1, 100.0, "AD", "USD", 30, None)]),
    "IP": ("T-IP", 100.0, [], [(1, 1, 100.0, "AD", "TRY", 30, "iptal")]),
    "PD": ("T-PD", 100.0, [], [(1, 1, 100.0, "AD", "TRY", 400, None)]),
    "AG": ("T-AG", 100.0, [], [(1, 1, 100.0, "AD", "TRY", 0, None)]),
    "SO": ("T-SO", 100.0, [], [(1, 1, 100.0, "AD", "TRY", -30, None)]),
}
YOK_METNI = "Teklif yok · 365 günde önceki teklif de yok"


def _kur_sinif(db_path):
    from app.database import anahtar_tamamla
    c = sqlite3.connect(db_path)
    oid, pid = 1000, 100
    for kod, (talep, fiyat, teklifler, gecmis) in SINIF.items():
        pid += 1
        c.execute("INSERT INTO products(id, code, name, unit) VALUES (?, ?, ?, 'AD')", (pid, kod, f"Urun {kod}"))
        for firma, qt, ted, qf, qb, qpb, gun in teklifler:
            c.execute("INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, "
                      "unit, currency, quote_date) VALUES (?, ?, ?, ?, ?, ?, 2, ?, ?, ?)",
                      (f"R-{qt}", qt, ted, firma, pid, qf, qb, qpb, _g(gun)))
        satirlar = [(1, 1, fiyat, "AD", "TRY", 0, None, talep, f"S-{kod}")]
        satirlar += [(*g, f"T-{kod}-{i}", f"S-{kod}-{i}") for i, g in enumerate(gecmis)]
        for firma, ted, sf, sb, spb, gun, durum, st, sno in satirlar:
            oid += 1
            c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, "
                      "order_type, currency, exchange_rate, source) VALUES (?, ?, ?, ?, ?, ?, 'PO001', ?, 1.0, 'SA')",
                      (oid, sno, firma, ted, _g(gun), _g(gun), spb))
            c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, currency, "
                      "internal_req_no, line_status) VALUES (?, ?, 2, ?, ?, ?, ?, ?, ?)",
                      (oid, pid, sb, sf, sf * 2, spb, st, durum))
    anahtar_tamamla(c)
    c.commit()
    c.close()
    I.onbellek_temizle()


@pytest.fixture
def cs(admin_client, db_path):
    _kur(db_path)
    _kur_sinif(db_path)
    return admin_client


def _not(oz, kod):
    return _u(oz, kod)["neden"] or ""


def test_pes_pese_en_yeni_ayni_fiyatli_siparis_esik_icinde(cs):
    n = _not(_oz(cs), "PP")
    assert f"Peş peşe alım · önceki sipariş {_t(30)}, aynı fiyat" in n
    assert "Önceki teklif" not in n and "önceki teklif" not in n and "Teklif yok" not in n


def test_pes_pese_once_gelir_baska_talep_seti_hesaba_girer(cs):
    """Tur 81: PPT'nin 3 tedarikçili seti önceki siparişten önce: artık yalnız ek bilgi değil, tasarruf ondan hesaplanır."""
    u = _u(_oz(cs), "PPT")
    assert u["diger_fiyat"] == 115.0 and u["ort_tasarruf_try"] == 30.0
    n = u["neden"]
    assert f"Peş peşe alım · önceki sipariş {_t(30)}, aynı fiyat · {_t(40)} teklif setiyle hesaplandı (3 teklif)" in n
    assert "Önceki teklif" not in n and "önceki teklif" not in n


def test_pes_pese_kendi_tek_teklifinin_onunde_kendi_teklif_ek_olmaz(cs):
    n = _not(_oz(cs), "PPK")
    assert f"Peş peşe alım · önceki sipariş {_t(30)}, aynı fiyat" in n
    assert "Tek teklif" not in n and "önceki teklif" not in n


def test_pes_pese_ek_baska_firmadaysa_soylenir_kisitliya_gorunmez(cs):
    assert f"önceki teklif {_t(9)}, 2 teklif, başka firmada" in _not(_oz(cs), "PPB")
    kisitli = _kul(cs, "u_t79b", VERI, firmalar=[1])
    oz = _oz(kisitli)
    n = _not(oz, "PPB")
    assert f"Peş peşe alım · önceki sipariş {_t(30)}, aynı fiyat" in n
    assert "başka firmada" not in n and "önceki teklif" not in n and "T-PPB2" not in json.dumps(oz, ensure_ascii=False)


def test_kisitli_kullanici_baska_firmanin_siparisini_gormez(cs):
    oz = _oz(_kul(cs, "u_t79c", VERI, firmalar=[1]))
    assert YOK_METNI in _not(oz, "FB") and "S-FB-0" not in json.dumps(oz, ensure_ascii=False)


def test_tek_teklif_onceki_denmez(cs):
    n = _not(_oz(cs), "TEK")
    assert f"Tek teklif alınmış · {_t(5)} · kıyas yok" in n
    assert "Önceki teklif" not in n and "önceki teklif" not in n


def test_kendi_tek_teklifi_siparisten_sonra_tarihli_teklif_yok_denmez(cs):
    n = _not(_oz(cs), "TEKS")
    assert f"Tek teklif alınmış · {_t(-2)} · kıyas yok" in n and "Teklif yok" not in n


@pytest.mark.parametrize("kod", ["KB", "KP"])
def test_kendi_setinde_cok_teklif_birim_para_farkli(cs, kod):
    u = _u(_oz(cs), kod)
    assert u["diger_fiyat"] is None
    # Tur 91-B (karar 2026-11-25): BIRIM_FARKLI ikiye ayrıldı — birim farkı birimi söyler, para birimi farkı (kur yoksa)
    # "kur yok" der; fikstürde kur yok
    bek = "Teklif var, birim farklı (" if kod == "KB" else "Teklif var, kur yok ("
    assert bek in u["neden"] and ", kıyas yok" in u["neden"] and not _ONCEKI.search(u["neden"])


@pytest.mark.parametrize("kod", ["DT", "FF", "FB", "UB", "UP", "IP", "PD", "AG", "SO"])
def test_pes_pese_sayilmaz(cs, kod):
    """Başka tedarikçi · fiyat farklı · başka firma · birim farklı · para birimi farklı · iptal · pencere dışı · aynı gün ·
    sonraki sipariş: hiçbiri peş peşe değil."""
    n = _not(_oz(cs), kod)
    assert "Peş peşe" not in n and YOK_METNI in n


def test_sayimlar_ayri_ek_sayilir_tek_teklif_sayilmaz(cs):
    d = _oz(cs)["dayanak"]
    # peş peşe (yalnız Not): PP, PPK, PPB · önceki teklif: K1, K2, K3, BF, BIRIM, PB, DUSUK + PPB eki · tek: TEK, TEKS
    # Tur 81: PPT seti çok tedarikçili, hesaba girer: "girmez" cümlesinde sayılmaz, ayrı söylenir
    assert d["onceki_durum_kalem"] == 8 and d["pes_pese_hesapli_kalem"] == 1
    assert d["onceki_durum_notu"] == ("3 peş peşe alım, 8 önceki teklif, 2 tek teklif; tasarruf hesabına girmez · "
                                      "1 peş peşe alım önceki sipariş teklif setiyle hesaplandı, tasarrufa girer")


def test_siniflar_tasarrufu_degistirmez(cs, monkeypatch):
    """Bilgi cümleleri tasarrufu değiştirmez. Tur 81: dizin yokken peş peşe hesabı da yoktur; farkın TEK kaynağı PPT'dir."""
    sonra = _oz(cs)
    assert sonra["dayanak"]["pes_pese_hesapli_kalem"] == 1 and _u(sonra, "PPT")["pes_pese_kalem"] == 1
    monkeypatch.setattr(OD, "durum_dizini", lambda conn: None)
    I.onbellek_temizle()
    once = _oz(cs)
    assert once["dayanak"]["pes_pese_hesapli_kalem"] == 0 and _u(once, "PPT")["diger_fiyat"] is None
    # Beklenen elle: PPT 100 × 2, seti {100, 110, 120}. Diğer ortalama (110 + 120) / 2 = 115; (115 − 100) × 2 = 30 TL.
    # Yanıtın geri kalanı birebir aynı kalmalı; PPT'nin vadesi yok (dosyada ödeme koşulu yok), kıyas vadesi değişmez.
    bek = _sade(once)
    _u(bek, "PPT").update(teklifli_birim_fiyat=100.0, diger_fiyat=115.0, ort_tasarruf=30.0, ort_tasarruf_try=30.0,
                          tasarruf_kalem=1, teklifli_kalem=1, pes_pese_kalem=1,
                          olasi_kalem=0)          # pencere eşleşmesiydi, artık peş peşe: olası sayılmaz
    d = bek["dayanak"]
    d["pes_pese_hesapli_kalem"] = 1
    d["diger_teklifli_kalem"] += 1
    d["diger_teklif"] += 2                        # kalemin tedarikçisi dışında 2 tedarikçi
    d["olasi_bag_kalem"] -= 1
    for ad in ("tasarruf_tum", "tasarruf_ilk_n"):
        t = bek[ad]
        # Tur 88-P oranı: pay ve payda aynı küme. Dizinsiz durumda tabanlı küme = hesaplı küme (pay = tl); PPT ikisine de
        # girer: pay +30 TL, taban + diğer ortalama × miktar = 115 × 2 = 230 TL (TL kalem, kur 1).
        assert t["oran_kalem"] == t["kalem"]
        pay = round(t["tl"] + 30.0, 2)
        t["oran_kalem"] += 1
        t["oran_taban_tl"] = round(t["oran_taban_tl"] + 115.0 * 2, 2)
        t["oran_pct"] = round(pay / t["oran_taban_tl"] * 100, 1)
        t["tl"] = round(t["tl"] + 30.0, 2)
        t["kalem"] += 1
        t["urun"] += 1                            # Tur 87: PPT ürünü kıyaslı ürüne girer (tek kıyas kalemi bu)
        p = next(x for x in t["para_birimleri"] if x["para_birimi"] == "TL")
        p["tutar"] = round(p["tutar"] + 30.0, 2)
        p["kalem"] += 1
    assert _sade(sonra) == bek


def test_kendi_setinde_birim_ve_para_uyuyorsa_neden_uydurulmaz():
    qs = [{"id": i, "company_id": 1, "product_id": 2, "code": "X", "qkey": "X", "internal_req_key": "T", "rfq_no": None,
           "supplier_id": i, "supplier_vkn": None, "price": 5.0, "unit": "AD", "currency": "TRY", "quote_date": "2026-10-01"}
          for i in (1, 2)]
    sk = [{"item_id": 7, "order_id": 8, "company_id": 1, "product_id": 2, "supplier_id": 1, "supplier_vkn": None,
           "talep": "T", "iptal_disi": 1, "donem_tarihi": "2026-10-20", "unit": "AD", "unit_price": 5.0, "currency": "TL"}]
    dz = OD.teklif_dizini(qs, {(1, 2, "X")}, set(), sk)
    k = {"item_id": 7, "company_id": 1, "product_id": 2, "product_code": "X", "donem_tarihi": "2026-10-20", "unit": "AD",
         "currency": "TL", "unit_price": 5.0, "supplier_id": 1, "supplier_vkn": None}
    d = OD.onceki_teklif_durumu(k, dz, 365)
    assert d == {"bulundu": False, "metin": "Teklif var, kıyaslanmadı", "teklif": 2, "sinif": "kiyassiz"}


def test_belirsiz_anahtarda_kimlikle_bulunan_pes_pese_yazilir_teklif_eki_baglanmaz():
    q = {"id": 1, "company_id": 1, "product_id": 9, "code": "X", "qkey": "X", "internal_req_key": "T", "rfq_no": None,
         "supplier_id": 1, "supplier_vkn": None, "price": 5.0, "unit": "AD", "currency": "TRY", "quote_date": "2026-10-01"}
    o = {"item_id": 7, "order_id": 8, "company_id": 1, "product_id": 2, "supplier_id": 1, "supplier_vkn": None, "talep": None,
         "iptal_disi": 1, "donem_tarihi": "2026-10-10", "unit": "AD", "unit_price": 5.0, "currency": "TL"}
    dz = OD.teklif_dizini([q], {(1, 2, "X"), (1, 3, "X")}, set(), [o])
    k = {"item_id": 70, "company_id": 1, "product_id": 2, "product_code": "X", "donem_tarihi": "2026-10-20", "unit": "AD",
         "currency": "TL", "unit_price": 5.0, "supplier_id": 1, "supplier_vkn": None}
    assert OD.onceki_teklif_durumu(k, dz, 365)["metin"] == ("Peş peşe alım · önceki sipariş 10.10.2026, aynı fiyat"
                                                       " · kıyaslanmadı: ürün kodu birden çok ürüne bağlı")


# Tesis: dönem özeti tesis süzgeciyle açılır, ürünün önceki teklifi başka tesiste kalmış olabilir
T_A, T_B = 501, 502


def _kur_tesisli(db_path):
    _kur(db_path)
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO tesisler(id, company_id, tesis_kodu, tesis_anahtari, aciklama) VALUES "
              "(?, 1, '01', '01', 'Tesis A'), (?, 1, '02', '02', 'Tesis B')", (T_A, T_B))
    c.execute("UPDATE purchase_orders SET tesis_id = ?, tesis_durumu = 'tek'", (T_A,))
    c.execute("UPDATE order_items SET tesis_id = ?", (T_A,))
    c.execute("UPDATE quotes SET tesis_id = ?, tesis_kaynak = 'dosya' WHERE company_id = 1", (T_A,))
    c.execute("UPDATE quotes SET tesis_id = ? WHERE product_id = (SELECT id FROM products WHERE code = 'K3')", (T_B,))
    c.execute("UPDATE settings SET value = 'acik' WHERE key = 'tesis_boyutu'")
    c.commit()
    c.close()
    I.onbellek_temizle()


@pytest.fixture
def ct(admin_client, db_path):
    _kur_tesisli(db_path)
    return admin_client


def test_tesis_suzgeci_baska_tesisteki_onceki_teklifi_gizlemez(ct):
    n = _u(_oz(ct, f=f"tesis:{T_A}"), "K3")["neden"]
    assert "Teklif yok" not in n
    assert f"Önceki {_t(60)}: 2 teklif · fiyat aynı" in n


def test_kisitli_kullanici_yetkisiz_tesis_teklifi_aday_olmaz(ct):
    kisitli = _kul(ct, "u_t79t", VERI, firmalar=[1])
    uid = next(u["id"] for u in ct.get("/api/auth/users").json() if u["username"] == "u_t79t")
    _tesis_ver(ct, uid, tesisler=[T_A])
    for p in ({}, {"f": f"tesis:{T_A}"}):
        oz = _oz(kisitli, **p)
        n = _u(oz, "K3")["neden"]
        assert not _ONCEKI.search(n) and "Teklif yok · 365 günde önceki teklif de yok" in n, p
        assert "T-K3E" not in json.dumps(oz, ensure_ascii=False), p
        assert _ONCEKI.search(_u(oz, "K1")["neden"]), p       # yetkili tesisin teklifi aday kalır
