"""Tur 94-E X1-X3 (sunucu):
X1 Siparişler tablosu "Para birimi" / "Sipariş tipi" başlıkları kısa ("PB" / "Tip"); tam ad yanıtın `ad`ında kalır.
X2 Hazır rapor cevap cümlesinde ham ISO tarih/ay yok (gg.aa.yyyy / aa.yyyy).
X3 Siparişler listesi tarihe göre sıralanınca tarihsiz sipariş iki yönde de sonda.
Veri uydurma (fixture)."""
import re

from app.routers.orders import orders_order_by, orders_query
from app.services import hazir_raporlar as H
from app.services import kisaltmalar as KS
from app.services import tablo_filtre as TF
from tests.test_t24a_siparis_tarihi import TAM, _yapistir


# ─── X1 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_x1_dar_deger_basligi_kisa_tam_ad_korunur():
    assert KS.katalog_kisa("Para birimi") == "PB"
    assert KS.katalog_kisa("Sipariş tipi") == "Tip"
    assert KS.katalog_kisa("Tedarikçi") == "Tedarikçi"          # eşiğe sığan öbür başlıklar değişmez
    sp = {s.anahtar: s for s in TF.STANDART["siparisler"]}
    for anahtar, kisa, ad in (("currency", "PB", "Para birimi"), ("order_type", "Tip", "Sipariş tipi")):
        j = sp[anahtar].json(False)
        assert sp[anahtar].kisa == kisa and sp[anahtar].ad == ad
        assert j["kisa"] == kisa and j["ad"] == ad


def test_x1_katalog_ucu_kisa_ve_tam_ad(admin_client):
    r = admin_client.get("/api/tablolar/siparisler/sutunlar")
    assert r.status_code == 200, r.text[:300]
    s = {x["anahtar"]: x for x in r.json()["sutunlar"]}
    assert (s["currency"]["kisa"], s["currency"]["ad"]) == ("PB", "Para birimi")
    assert (s["order_type"]["kisa"], s["order_type"]["ad"]) == ("Tip", "Sipariş tipi")


# ─── X2 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _rapor(rid):
    return next(r for r in H.RAPORLAR if r.id == rid)


ISO = re.compile(r"\b\d{4}-\d{2}(-\d{2})?\b")


def test_x2_uzun_suredir_cevap_tarihi_gg_aa_yyyy():
    v = {"urun_ad": "Uyd Urun", "urun_tarih": "2025-07-22", "ted_ad": "Uyd Ted", "ted_tarih": "2024-01-05 10:30:00"}
    c = _rapor("uzun-suredir").cevap(v)
    assert "22.07.2025" in c and "05.01.2024" in c and not ISO.search(c), c
    bos = _rapor("uzun-suredir").cevap({"urun_ad": None, "urun_tarih": None, "ted_ad": None, "ted_tarih": None})
    assert "veri yok" in bos and not ISO.search(bos)


def test_x2_aylik_harcama_cevap_ayi_aa_yyyy():
    c = _rapor("aylik-harcama").cevap({"harcama": 1000, "gecen_yil": 500, "en_yuksek_ay": "2025-07"})
    assert "07.2025" in c and not ISO.search(c), c
    assert "veri yok" in _rapor("aylik-harcama").cevap({"harcama": None, "gecen_yil": None, "en_yuksek_ay": None})


def test_x2_tarih_yardimcilari_uc_durum():
    assert H.tarih_tr("2025-07-22") == "22.07.2025"
    assert H.tarih_tr("") == H.VERI_YOK and H.tarih_tr(None) == H.VERI_YOK
    assert H.tarih_tr("22.07.2025") == "22.07.2025"              # zaten biçimli → aynen
    assert H.ay_tr("2025-07") == "07.2025" and H.ay_tr(None) == H.VERI_YOK and H.ay_tr("Temmuz") == "Temmuz"


# ─── X3 ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def test_x3_siralama_ifadesi_bos_tarih_sonda_dis_sorgu_ayni():
    for yon in ("asc", "desc"):
        ob = orders_order_by("approval_date", yon)
        assert ob.startswith("NULLIF(po.donem_tarihi, '') IS NULL, po.donem_tarihi "), ob
        sql = orders_query("1", ob)
        assert sql.rstrip().endswith(f"ORDER BY NULLIF(o.donem_tarihi, '') IS NULL, o.donem_tarihi {yon.upper()}"), sql[-200:]
    assert orders_order_by("supplier_name", "asc") == "s.name ASC"     # öbür sütunlar değişmez


SATIR = [
    ["X1", "01", "Uyd Ted A", "Uyd Urun 1", "", "05.03.2026", "10.03.2026", "1", "100", "100"],
    ["X2", "01", "Uyd Ted A", "Uyd Urun 2", "", "", "", "1", "7", "7"],
    ["X3", "01", "Uyd Ted B", "Uyd Urun 3", "", "20.12.2025", "", "2", "10", "20"],
]


def test_x3_liste_tarihsiz_siparis_iki_yonde_sonda(admin_client):
    _yapistir(admin_client, SATIR, TAM)
    for yon, beklenen in (("desc", ["X1", "X3", "X2"]), ("asc", ["X3", "X1", "X2"])):
        for q in (f"sort_by=approval_date&sort_dir={yon}", f"siralama=donem_tarihi:{yon}"):
            r = admin_client.get(f"/api/orders/?{q}")
            assert r.status_code == 200, r.text[:300]
            assert [o["order_no"] for o in r.json()["data"]] == beklenen, (q, r.json()["data"])
