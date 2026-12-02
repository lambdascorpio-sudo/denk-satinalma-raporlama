"""Tur 77: GET /api/karsilastir/tesis ve .xlsx. Tohum tesis yetki detektörünün tohumudur (kesin tutarlar orada)."""
import io
import sqlite3

import openpyxl
import pytest

from tests.test_firma_yetki_detektor import A, B, _get_rotalari, _sorgu_varyantlari
from tests.test_tesis_yetki_detektor import (  # noqa: F401 (kur: fixture)
    A01_TOPLAM, GIZLI, KUCUK, SENARYOLAR, T_A01, T_A02, T_B01, T_YOK, _harcama, _seed_tesis, kur)

URL = "/api/karsilastir/tesis"
XLSX = "/api/karsilastir/tesis.xlsx"
YETKISIZ = "Bu tesisin verisini görme yetkiniz yok"
T_BOS = 900      # kalemi olmayan tesis
OLCULER = ["harcama", "siparis", "kalem", "tedarikci", "ort_teslim", "zamaninda", "gecikmis", "acik_tutar"]


def _al(c, *ids, url=URL, **q):
    return c.get(url, params={"tesis": list(ids), **q})


def _json(c, *ids, **q):
    r = _al(c, *ids, **q)
    assert r.status_code == 200, r.text
    return r.json()


def _satir(d, anahtar):
    return next(s for s in d["satirlar"] if s.get("anahtar") == anahtar)


def _degerler(d, anahtar):
    return [h["deger"] for h in _satir(d, anahtar)["degerler"]]


def _sql(db_path, *komutlar):
    c = sqlite3.connect(db_path)
    for k, p in komutlar:
        c.execute(k, p)
    c.commit()
    c.close()


def _bos_tesis(db_path):
    _sql(db_path, ("INSERT INTO tesisler(id, company_id, tesis_kodu, tesis_anahtari, aciklama) VALUES(?, ?, '09', '09', 'Bos')",
                   (T_BOS, A)))


def _teslim_tohumu(db_path):
    """A-01: kalem 1 zamanında ve tam (9 gün), kalem 2 geç (19 gün), kalem 9 termin boş, stok girişi yer tutucu 1975, açık.
    A-02: üç kalem 60 gün."""
    guncelle = ("UPDATE order_items SET delivery_status = ?, received_qty = ?, stock_entry_date = ?, promised_date = ? "
                "WHERE id = ?")
    _sql(db_path,
         (guncelle, ("OK", 10, "2025-03-10", "2025-03-15", 1)),
         (guncelle, ("OK", 5, "2025-03-20", "2025-03-15", 2)),
         (guncelle, ("Kısmen", 0, "1975-01-01", None, 9)),
         ("UPDATE order_items SET stock_entry_date = '2025-04-30' WHERE id IN (3, 4, 8)", ()))


def _sayfa_satirlari(icerik):
    wb = openpyxl.load_workbook(io.BytesIO(icerik))
    return [list(s) for s in wb["Tesis karşılaştırma"].iter_rows(values_only=True)]


# ── Kapı, sayı sınırı, yetki ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("url", [URL, XLSX])
@pytest.mark.parametrize("ids", [[], [T_A01], [T_A01, T_A01], [T_A01, T_A02, T_B01, 1, 2, 3, 4]])
def test_sayi_siniri_400(admin_client, db_path, url, ids):
    _seed_tesis(db_path)
    r = _al(admin_client, *ids, url=url)
    assert r.status_code == 400, r.text


@pytest.mark.parametrize("url", [URL, XLSX])
def test_kapi_kapali_400(admin_client, db_path, url):
    _seed_tesis(db_path)
    _sql(db_path, ("UPDATE settings SET value = 'kapali' WHERE key = 'tesis_boyutu'", ()))
    r = _al(admin_client, T_A01, T_A02, url=url)
    assert r.status_code == 400, r.text
    assert "kapalı" in r.json()["detail"]


@pytest.mark.parametrize("url", [URL, XLSX])
def test_yoneticide_olmayan_kimlik_403(admin_client, db_path, url):
    _seed_tesis(db_path)
    r = _al(admin_client, T_A01, T_YOK, url=url)
    assert r.status_code == 403, r.text
    assert YETKISIZ in r.text


@pytest.mark.parametrize("url", [URL, XLSX])
def test_kisitli_kapsam_disi_403_var_olmayanla_birebir(kur, url):  # noqa: F811
    _, c = kur("s1")
    yok = _al(c, T_A01, T_YOK, url=url)
    assert yok.status_code == 403, yok.text
    assert YETKISIZ in yok.text
    for ids in ((T_A01, T_A02), (T_A01, T_B01), (T_A02, T_B01)):
        r = _al(c, *ids, url=url)
        assert (r.status_code, r.content) == (403, yok.content), ids


def test_kisitli_kullanici_sizinti_yok(kur):  # noqa: F811
    """s2: A-01 + B-01. Görünen tesislerin kesin tutarı; A-02 ve atanmamış hiçbir alana sızmaz."""
    _, c = kur("s2")
    r = _al(c, T_A01, T_B01)
    assert r.status_code == 200, r.text
    d = r.json()
    assert _degerler(d, "harcama") == pytest.approx([A01_TOPLAM, 2 * KUCUK])
    assert _degerler(d, "kalem") == [3, 2]
    assert d["atanmamis"] == {"kalem": 0, "tutar_try": None, "tum_donem_kalem": 0}
    assert [k["tutar_try"] for k in d["karisik"]["sutunlar"]] == pytest.approx([520.0])
    for gizli in ("GIZLI-T-A02", "GIZLI-T-ATN", str(int(GIZLI))):
        assert gizli not in r.text, gizli
    hucreler = [str(h) for s in _sayfa_satirlari(_al(c, T_A01, T_B01, url=XLSX).content) for h in s if h is not None]
    assert not [h for h in hucreler if "GIZLI-T-A02" in h or "GIZLI-T-ATN" in h or str(int(GIZLI)) in h]


@pytest.mark.parametrize("atanmamis, kalem, tutar", [(True, 2, 2 * KUCUK), (False, 0, None)])
def test_kisitli_atanmamis_yalniz_izinle_gorunur(kur, monkeypatch, atanmamis, kalem, tutar):  # noqa: F811
    firma = [{"company_id": A, "tum": False, "atanmamis": True}] if atanmamis else []
    gorunur = {"A01", "A02", "ATN"} if atanmamis else {"A01", "A02"}
    monkeypatch.setitem(SENARYOLAR, "s7", dict(firmalar=[A], tum=False, tesisler=[T_A01, T_A02], tesis_firmalari=firma,
                                               gorunur=gorunur))
    _, c = kur("s7")
    d = _json(c, T_A01, T_A02)
    assert d["atanmamis"]["kalem"] == kalem
    assert d["atanmamis"]["tutar_try"] == (pytest.approx(tutar) if tutar else None)
    assert d["ozet"]["firma_sayisi"] == 1


def test_detektor_ucu_kimlik_ciftiyle_gezer():
    """Parametresiz gezinti 400 döner, ucu görmez: her iki uçta görünür ve karışık kimlik çiftleri gezilmeli."""
    rotalar = {p: adlar for p, _, adlar in _get_rotalari()}
    for yol in (URL, XLSX):
        ciftler = [q["tesis"] for q in _sorgu_varyantlari(rotalar[yol], yol) if "tesis" in q]
        assert [100, 200] in ciftler and [T_A01, T_B01] in ciftler and [T_A01, T_A02] in ciftler


# ── Toplam, karışık, etiket ───────────────────────────────────────────────────────────────────────

def test_etiket_sira_ve_sutun_alanlari(admin_client, db_path):
    _seed_tesis(db_path)
    d = _json(admin_client, T_B01, T_A01)
    assert [s["tesis_id"] for s in d["sutunlar"]] == [T_B01, T_A01], "istenen sıra korunur"
    assert [s["harf"] for s in d["sutunlar"]] == ["A", "B"]
    assert d["sutunlar"][1]["tesis"] == "A01 / 01 - Tesis A Bir"
    assert d["sutunlar"][1]["company_id"] == A and d["sutunlar"][1]["firma"] == "A01"
    assert d["sutunlar"][0]["company_id"] == B
    assert [s["anahtar"] for s in d["satirlar"] if "anahtar" in s] == OLCULER
    assert all(len(s["degerler"]) == 2 for s in d["satirlar"] if "anahtar" in s)


@pytest.mark.parametrize("ids, firmalar", [((T_A01, T_A02), (A,)), ((T_A01, T_A02, T_B01), (A, B))])
def test_toplam_tutarlilik_tesisler_ve_atanmamis_firma_toplami(admin_client, db_path, ids, firmalar):
    _seed_tesis(db_path)
    d = _json(admin_client, *ids)
    firma_toplam = sum(_harcama(admin_client, company_id=f) for f in firmalar)
    assert sum(_degerler(d, "harcama")) + d["atanmamis"]["tutar_try"] == pytest.approx(firma_toplam, abs=0.05)
    assert d["atanmamis"]["kalem"] == 2
    assert d["ozet"]["kalem"] + d["atanmamis"]["kalem"] == 8 + (2 if B in firmalar else 0)


def test_atanmamis_hicbir_sutuna_girmez(admin_client, db_path):
    _seed_tesis(db_path)
    d = _json(admin_client, T_A01, T_A02)
    assert _degerler(d, "harcama") == pytest.approx([A01_TOPLAM, 3 * GIZLI])
    assert _degerler(d, "kalem") == [3, 3]
    assert d["atanmamis"]["tutar_try"] == pytest.approx(2 * GIZLI)


def test_karisik_siparis_kalem_bazinda_bolunur(admin_client, db_path):
    """A-SIPARIS-KARISIK: 500 A-01'e, GIZLI A-02'ye. Dolu + boş sipariş de karışık: 20 A-01'e, boş kalem atanmamışa."""
    _seed_tesis(db_path)
    d = _json(admin_client, T_A01, T_A02)
    assert d["karisik"]["siparis"] == 2
    k = {s["tesis_id"]: s for s in d["karisik"]["sutunlar"]}
    assert (k[T_A01]["siparis"], k[T_A01]["tutar_try"]) == (2, pytest.approx(520.0))
    assert (k[T_A02]["siparis"], k[T_A02]["tutar_try"]) == (1, pytest.approx(GIZLI))
    assert _degerler(d, "siparis") == [3, 3], "karışık sipariş iki tesiste de sayılır"
    assert _degerler(d, "tedarikci") == [2, 2]


# ── Veri yok, dönem, teslim ölçüleri ──────────────────────────────────────────────────────────────

def test_kalemsiz_tesis_tum_olculer_null_sifir_degil(admin_client, db_path):
    _seed_tesis(db_path)
    _bos_tesis(db_path)
    d = _json(admin_client, T_A01, T_BOS)
    for a in OLCULER:
        h = _satir(d, a)["degerler"][1]
        assert h["deger"] is None and h["not"] == "veri yok" and h["kalem"] == 0, a
    assert d["sutunlar"][1]["kalem"] == 0


def test_yil_disi_null_bos_yil_tumu_donem_kurali(admin_client, db_path):
    _seed_tesis(db_path)
    bos = _json(admin_client, T_A01, T_A02, yil=1999)
    assert all(_degerler(bos, a) == [None, None] for a in OLCULER)
    assert bos["atanmamis"]["kalem"] == 0 and bos["atanmamis"]["tutar_try"] is None
    assert bos["atanmamis"]["tum_donem_kalem"] == 2
    assert bos["donem"]["yil"] == 1999 and bos["donem"]["ilk"] is None
    tum = _json(admin_client, T_A01, T_A02)
    assert _json(admin_client, T_A01, T_A02, yil="") == tum
    assert tum["donem"]["yil"] is None and "dönem tarihine" in tum["donem"]["kural"]
    assert 2025 in tum["yillar"]
    secili = _json(admin_client, T_A01, T_A02, yil=2025)
    assert _degerler(secili, "kalem")[0] == 3


def test_tarihsiz_kalem_sayilir(admin_client, db_path):
    _seed_tesis(db_path)
    _sql(db_path, ("UPDATE purchase_orders SET order_date = NULL, approval_date = NULL WHERE id = 1", ()))
    d = _json(admin_client, T_A01, T_A02, yil=2025)
    assert d["donem"]["tarihsiz_kalem"] == 1
    assert _degerler(d, "kalem") == [2, 3]


def test_teslim_olculeri_ve_yer_tutucu_tarih(admin_client, db_path):
    _seed_tesis(db_path)
    _teslim_tohumu(db_path)
    d = _json(admin_client, T_A01, T_A02)
    teslim = _satir(d, "ort_teslim")["degerler"]
    assert teslim[0]["deger"] == pytest.approx(14.0), "1975 ortalamaya girmez"
    assert teslim[0]["kalem"] == 2 and teslim[0]["dayanak"] == "2 kalem"
    zamaninda = _satir(d, "zamaninda")["degerler"][0]
    assert zamaninda["deger"] == pytest.approx(50.0) and zamaninda["dayanak"] == "1/2 kalem"
    acik = _satir(d, "acik_tutar")["degerler"][0]
    assert acik["deger"] == pytest.approx(20.0) and acik["dayanak"] == "1/1 açık kalem"


def test_gecikmis_acik_kalem_ve_termin_yok(admin_client, db_path):
    _seed_tesis(db_path)
    guncelle = "UPDATE order_items SET promised_date = ? WHERE id = ?"
    _sql(db_path, (guncelle, ("2024-01-01", 1)), (guncelle, ("2030-01-01", 2)), (guncelle, (None, 9)),
         ("UPDATE order_items SET promised_date = NULL WHERE id IN (3, 4, 8)", ()))
    d = _json(admin_client, T_A01, T_A02)
    a01, a02 = _satir(d, "gecikmis")["degerler"]
    assert (a01["deger"], a01["kalem"]) == (1, 2)
    assert a02["deger"] is None, "termin hiç yoksa gecikmiş ölçülemez, 0 değil"
    assert "termini boş" in a02["dayanak"]
    assert _degerler(d, "acik_tutar")[0] == pytest.approx(A01_TOPLAM)


def test_acik_kalem_yok_sifir_tutar_bilinmiyor_null(admin_client, db_path):
    """Açık kalem yoksa 0 ölçülmüştür; açık var ama tutarı yoksa veri yok."""
    _seed_tesis(db_path)
    _sql(db_path, ("UPDATE order_items SET delivery_status = 'OK', received_qty = quantity, stock_entry_date = '2025-03-10' "
                   "WHERE id IN (1, 2, 9)", ()),
         ("UPDATE order_items SET quantity = NULL, amount_excl_tax = NULL WHERE id IN (3, 4, 8)", ()))
    d = _json(admin_client, T_A01, T_A02)
    a01, a02 = _satir(d, "acik_tutar")["degerler"]
    assert a01["deger"] == 0 and a01["dayanak"] == "0/0 açık kalem"
    assert a02["deger"] is None and a02["tutar_yok"] == 3
    assert _satir(d, "harcama")["degerler"][1]["deger"] is None


# ── Yön ve işaret ─────────────────────────────────────────────────────────────────────────────────

def test_yon_yalniz_anlamli_olcude(admin_client, db_path):
    _seed_tesis(db_path)
    d = _json(admin_client, T_A01, T_A02)
    assert {a: _satir(d, a)["yon"] for a in OLCULER} == {
        "harcama": None, "siparis": None, "kalem": None, "tedarikci": None,
        "ort_teslim": "kotu", "zamaninda": "iyi", "gecikmis": "kotu", "acik_tutar": None}
    for a in ("harcama", "siparis", "kalem", "tedarikci", "acik_tutar"):
        assert all(h["isaret"] is None for h in _satir(d, a)["degerler"]), a


def test_isaret_yone_gore_null_varsa_yok(admin_client, db_path):
    _seed_tesis(db_path)
    _teslim_tohumu(db_path)
    _bos_tesis(db_path)
    d = _json(admin_client, T_A01, T_A02)
    assert [h["isaret"] for h in _satir(d, "ort_teslim")["degerler"]] == ["en_iyi", "en_kotu"], "az gün iyi"
    d = _json(admin_client, T_A01, T_BOS)
    assert [h["isaret"] for h in _satir(d, "ort_teslim")["degerler"]] == [None, None], "ölçülemeyen varken işaret yok"


# ── Excel ─────────────────────────────────────────────────────────────────────────────────────────

def test_excel_ekranla_ayni_veri_yok_yazar(admin_client, db_path):
    _seed_tesis(db_path)
    _bos_tesis(db_path)
    d = _json(admin_client, T_A01, T_BOS)
    r = _al(admin_client, T_A01, T_BOS, url=XLSX)
    assert r.status_code == 200, r.text
    assert "spreadsheetml" in r.headers["content-type"]
    assert "tesis-karsilastirma-" in r.headers["content-disposition"]
    satirlar = _sayfa_satirlari(r.content)
    i = next(n for n, s in enumerate(satirlar) if s[0] == "Ölçü")
    baslik = satirlar[i]
    assert baslik[2] == d["sutunlar"][0]["tesis"] and baslik[3] == f"{d['sutunlar'][0]['tesis']} dayanak"
    assert baslik[4] == d["sutunlar"][1]["tesis"]
    govde = {s[0]: s for s in satirlar[i + 1:] if s[0]}
    for a in OLCULER:
        ekran = _satir(d, a)
        s = govde[ekran["etiket"]]
        assert s[1] == ekran["birim"], a
        h = ekran["degerler"][0]
        if h["deger"] is None:      # A-01'de stok girişi yok: değer hücresi boş (0 değil, sütun sayı kalır), metin dayanak sütununda
            assert s[2] is None and s[3] == h["not"], a
        else:
            assert s[2] == pytest.approx(h["deger"]), a
            assert s[3] == (h.get("not") or h["dayanak"]), a
        assert s[4] is None and s[5] == ekran["degerler"][1]["not"] == "veri yok", a
