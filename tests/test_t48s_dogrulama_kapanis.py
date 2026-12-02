"""Tur 48-S — DOGRULAMA-48R bulgularının kapanışı (KAPI kararları).

  B1  sipariş alışkanlığı ucu ürün + tedarikçi adı döndürür → parcali-alim ile aynı kapı (Özet/Analizler/Risk);
      yalnız Raporlar açık profil uçtan 403 alır ve "Sipariş alışkanlığı" raporları ona listelenmez
  Ş3  acik-satinalmaci raporu satınalmacı sütununu ister: hiç yüklenmemişse "Şu sütunu yükle", yüklüyse kilit yok
  Ş4  teslim durumu: durumu 'Kısmen' ama gelen miktarı BOŞ açık kalem "hiç gelmedi" sayılmaz → kismen_miktar_yok;
      gelen miktar 0 yazılıysa veri vardır → hiç gelmedi
Veriler uydurma; firma/tedarikçi/kişi adları gerçek değildir."""
import sqlite3

import pytest

from app.services import hazir_raporlar as H
from app.services.analytics import icgoru as I
from tests.test_t48r_rapor_konulari import A, TOHUM, _get, _katalog, _kul, _rapor

ALISKANLIK = ("siparis-aliskanligi", "siparis-aliskanligi-tedarikci")


def _yaz(db_path, sql):
    c = sqlite3.connect(db_path)
    c.executescript(sql)
    c.commit()
    c.close()
    I.onbellek_temizle()


@pytest.fixture
def veri(admin_client, db_path):
    _yaz(db_path, TOHUM)
    return admin_client


# ═══ B1 — alışkanlık ucu kapısı ═══════════════════════════════════════════════════════════════════════════════

def test_b1_yalniz_raporlar_profili_aliskanlik_ucundan_403_ve_rapor_yok(veri):
    c = _kul(veri, "u_yalniz_rapor", ["raporlar"])
    for p in ({}, {"kirilim": "urun_tedarikci"}):
        r = c.get("/api/analytics/siparis-aliskanligi", params=p)
        assert r.status_code == 403 and r.json().get("ekran_kapali") is True, r.text
        assert "Ted Bir" not in r.text and "Urun Bir" not in r.text
    kat = _katalog(c)
    assert "aliskanlik" not in kat
    assert not set(ALISKANLIK) & {x for ids in kat.values() for x in ids}
    for rid in ALISKANLIK:
        assert c.get(f"/api/raporlar/hazir/{rid}").status_code == 403, rid
    # aynı profile kardeş uçlar da kapalı (tek kapı ilkesi)
    assert c.get("/api/analytics/parcali-alim").status_code == 403


@pytest.mark.parametrize("ekran", ["ozet", "analizler", "risk"])
def test_b1_oar_ekrani_acan_profil_aliskanligi_gorur(veri, ekran):
    c = _kul(veri, f"u_rapor_{ekran}", ["raporlar", ekran])
    assert c.get("/api/analytics/siparis-aliskanligi").status_code == 200
    kat = _katalog(c)
    assert set(ALISKANLIK) <= set(kat.get("aliskanlik", [])), kat
    assert _rapor(c, "siparis-aliskanligi")["id"] == "siparis-aliskanligi"


# ═══ Ş3 — acik-satinalmaci sütun kilidi ═══════════════════════════════════════════════════════════════════════

def _kilit(c, rid):
    kat = c.get("/api/raporlar/katalog").json()["konular"]
    return next(x for k in kat for x in k["raporlar"] if x["id"] == rid)


def test_s3_acik_satinalmaci_satinalmaci_sutununu_ister():
    assert H.RAPOR["acik-satinalmaci"].sutunlar == ("satinalmaci",)


def test_s3_satinalmaci_yuklenmemisse_sutunu_yukle(admin_client, db_path):
    _yaz(db_path, TOHUM + "\nUPDATE purchase_orders SET buyer = NULL;")
    x = _kilit(admin_client, "acik-satinalmaci")
    assert x["kilit"] == "Şu sütunu yükle: " + H.SATINALMACI_ETIKETI, x
    assert x["gerekli_sutunlar"] == ["satinalmaci"]
    b = _rapor(admin_client, "acik-satinalmaci")
    assert b["kilit"] == x["kilit"]
    assert all(s["deger"] is None and s["neden"] == x["kilit"] for s in b["sayilar"])


def test_s3_satinalmaci_yukluyse_kilit_yok(veri):
    assert _kilit(veri, "acik-satinalmaci")["kilit"] is None
    assert _kilit(veri, "acik-tedarikci")["kilit"] is None      # diğer açık raporlar sütun istemez


# ═══ Ş4 — Kısmen + gelen miktar boş ═══════════════════════════════════════════════════════════════════════════

EK_KALEM = """
INSERT INTO order_items(id, order_id, product_id, quantity, received_qty, unit, unit_price, amount_excl_tax,
    delivery_status, stock_entry_date, promised_date, line_status) VALUES
    (17, 5, 2, 6, NULL, 'KG', 50.0, 300.0, 'Kısmen', NULL, '2025-07-05', NULL),
    (18, 5, 2, 3, 0,    'KG', 50.0, 150.0, 'Kısmen', NULL, '2025-07-05', NULL);
"""


def test_s4_kismen_miktarsiz_hic_gelmedi_sayilmaz(admin_client, db_path):
    _yaz(db_path, TOHUM + EK_KALEM)
    d = _get(admin_client, "/api/analytics/teslim-durumu", year=2025, company_id=A)
    o = d["ozet"]
    # 13 hiç gelmedi (durum boş, miktar boş) + 18 hiç gelmedi (Kısmen, gelen 0 yazılı) · 15 sürüyor · 17 miktar yok
    assert (o["teslim_edilmedi"], o["suruyor"], o["kismen_miktar_yok"]) == (2, 1, 1)
    assert (o["tam"], o["eksik"], o["fazla"], o["siniflanmaz"]) == (1, 1, 1, 0)
    assert o["kalem"] == 7 and o["tamamlanan"] == 3 and o["tam_pct"] == 33.3   # miktarsız payda dışı
    assert "miktar yok" in d["dayanak"]["kural"]
    ay = {x["ay"]: x for x in d["aylik"]}
    assert (ay["2025-06"]["kismen_miktar_yok"], ay["2025-06"]["teslim_edilmedi"], ay["2025-06"]["suruyor"]) == (1, 1, 1)
    assert sum(x["kismen_miktar_yok"] for x in d["tedarikci"]) == 1
    b = _rapor(admin_client, "teslim-durumu", year=2025, company_id=A)
    s = {x["anahtar"]: x["deger"] for x in b["sayilar"]}
    assert s["gelmedi"] == 2                                                    # sayı kartı: miktarsız girmez
    assert sum(r["kismen_miktarsiz"] for r in b["tablo"]["satirlar"]) == 1     # tabloda kendi sütunu
    assert any(n.startswith("Kısmen (miktar yok) kalem") and "1" in n for n in b["dayanak"]["notlar"]), b["dayanak"]


def test_s4_miktarsiz_kalem_yokken_sinif_sifir(admin_client, db_path):
    _yaz(db_path, TOHUM)
    o = _get(admin_client, "/api/analytics/teslim-durumu", year=2025, company_id=A)["ozet"]
    assert o["kismen_miktar_yok"] == 0 and o["teslim_edilmedi"] == 1


def test_s4_pano_gelmedi_teslim_raporuyla_ayni():
    """Açık siparişler panosundaki "hiç gelmedi" (acik_siparis.GELMEDI) teslim raporuyla aynı: Kısmen + gelen BOŞ
    hiç gelmedi sayılmaz; gelen 0 yazılı ya da durum boş + miktar boş hiç gelmedi sayılır."""
    import sqlite3
    from app.services.analytics.acik_siparis import GELMEDI
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE oi(received_qty REAL, delivery_status TEXT)")
    vakalar = [(None, "Kısmen", 0), (0, "Kısmen", 1), (None, None, 1), (2, "Kısmen", 0), (None, "OK", 1)]
    for q, d, _ in vakalar:
        c.execute("INSERT INTO oi VALUES (?, ?)", (q, d))
    sonuc = [r[0] for r in c.execute(f"SELECT CASE WHEN {GELMEDI} THEN 1 ELSE 0 END FROM oi ORDER BY rowid")]
    assert sonuc == [b for *_, b in vakalar]
