"""Tur 38: kod adı — firma kodu / sipariş tipi kodunun Kod sözlüğündeki ADI her yerde tek kuralla görünür.

Kural: ad tanımlıysa ad (kod ayrı alanda/sütunda kalır, veri kaybı yok), tanımlı değilse kod. Ad yalnız kullanıcının
GÖRDÜĞÜ kodlar için kullanılır — görmediği firmanın/tipin adı hiçbir yanıtta yok (sızıntı taraması: firma yetki
detektörü `test_detektor_sozluk_adlari_hicbir_uc_sizdirmaz`). Tohum uydurmadır (gerçek firma/kod yok)."""
import io
import sqlite3

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tests.test_firma_yetki_detektor import A, B, _giris, _izleyici_ac, _seed

FIRMA_A_AD = "Uyd Merkez Fabrika"
FIRMA_B_AD = "GIZLI-B-FIRMA-ADI"
TIP_AD = "Uyd Yurtici Alim"


def _ad(admin, alan, kod, ad):
    r = admin.post("/api/settings/sozluk", json={"field": alan, "code": kod, "label": ad})
    assert r.status_code == 200, r.text


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    k = sqlite3.connect(db_path)
    k.execute("UPDATE companies SET name = code")          # ERP dökümündeki gibi: içe aktarma adı = kod ("01")
    k.commit()
    k.close()
    return admin_client


def _izleyici_a(admin):
    _izleyici_ac(admin, "kodadi_a", [A])
    from app.main import app
    c = TestClient(app)
    _giris(c, "kodadi_a", "Gecici-1234", "Kodadi-Izleyici-38")
    return c


def _xlsx(r):
    assert r.status_code == 200, r.text[:300]
    wb = load_workbook(io.BytesIO(r.content))
    ac = {k: t for k, t, *_ in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True)}         if "Açıklamalar" in wb.sheetnames else {}                     # 63-K B3: kısa başlık → tam ad
    for ws in wb.worksheets:
        satirlar = [list(row) for row in ws.iter_rows(values_only=True)]
        for i, s in enumerate(satirlar):
            if "Sipariş No" in s:
                return [ac.get(h, h) for h in s], satirlar[i + 1:]
    raise AssertionError("Sipariş No başlıklı sayfa yok")


def test_firma_adi_tanimliysa_ad_tanimsizsa_kod(ortam):
    admin = ortam
    _ad(admin, "firma_kodu", "A01", FIRMA_A_AD)
    firmalar = {f["id"]: f for f in admin.get("/api/analytics/companies").json()}
    assert firmalar[A]["name"] == FIRMA_A_AD and firmalar[A]["code"] == "A01"     # ad + kod birlikte
    assert firmalar[B]["name"] == "B02"                                           # adsız: ham kod, uydurma yok
    # sipariş listesi firma adı da aynı kuraldan
    sip = admin.get("/api/orders/", params={"company_id": A}).json()
    satir = sip["data"][0]
    assert satir["company_name"] == FIRMA_A_AD and satir["company_code"] == "A01"


def test_siparis_excel_firma_ve_tip_adi_ayri_kod_sutunuyla(ortam):
    admin = ortam
    _ad(admin, "firma_kodu", "A01", FIRMA_A_AD)
    _ad(admin, "evrak_tipi", "PO001", TIP_AD)
    baslik, satirlar = _xlsx(admin.get("/api/export/orders.xlsx"))
    assert "Sipariş Tipi Adı" in baslik and "Firma Kodu" in baslik
    s = {r[baslik.index("Sipariş No")]: r for r in satirlar if r and r[0]}
    a1 = s["A-SIPARIS-1"]
    assert a1[baslik.index("Firma")] == FIRMA_A_AD and a1[baslik.index("Firma Kodu")] == "A01"
    # kod sütunu KOD kalır (içe aktarmada order_type'a döner), ad yanında
    assert a1[baslik.index("Sipariş Tipi Adı")] == TIP_AD and a1[baslik.index("Sipariş Tipi")] == "PO001"
    b = s["B-SIPARIS-9999"]                                                      # adsız tip: ad sütununda kod
    assert b[baslik.index("Sipariş Tipi Adı")] == "GIZLI-B-TIP" and b[baslik.index("Sipariş Tipi")] == "GIZLI-B-TIP"


def test_yetkisiz_firma_ve_tip_adi_sizmaz(ortam):
    admin = ortam
    _ad(admin, "firma_kodu", "A01", FIRMA_A_AD)
    _ad(admin, "firma_kodu", "B02", FIRMA_B_AD)
    _ad(admin, "evrak_tipi", "GIZLI-B-TIP", "GIZLI-B-TIP-ADI")
    iz = _izleyici_a(admin)
    firmalar = iz.get("/api/analytics/companies").json()
    assert [f["name"] for f in firmalar] == [FIRMA_A_AD]
    for yol in ("/api/analytics/companies", "/api/auth/me", "/api/settings/sozluk", "/api/orders/"):
        metin = iz.get(yol).text
        assert FIRMA_B_AD not in metin and "GIZLI-B-TIP-ADI" not in metin, yol
    baslik, satirlar = _xlsx(iz.get("/api/export/orders.xlsx"))
    assert FIRMA_B_AD not in str(satirlar) and "GIZLI-B-TIP-ADI" not in str(satirlar)


def test_arama_firma_ve_siparis_tipi_adiyla_bulur(ortam):
    admin = ortam
    _ad(admin, "firma_kodu", "A01", FIRMA_A_AD)
    _ad(admin, "evrak_tipi", "PO001", TIP_AD)
    r = admin.get("/api/ara", params={"q": "Merkez Fabrika"})
    assert r.status_code == 200 and FIRMA_A_AD in r.text, r.text[:400]
    r = admin.get("/api/ara", params={"q": "Yurtici Alim"})
    assert r.status_code == 200 and "A-SIPARIS-1" in r.text, r.text[:400]


def test_sozluk_ekrani_firma_ve_tip_kodlari_hazir_gelir(ortam):
    admin = ortam
    d = admin.get("/api/settings/sozluk").json()                  # sözlük BOŞ — kodlar yine de listede
    alanlar = {f["field"]: f for f in d["fields"]}
    assert {u["code"] for u in alanlar["firma_kodu"]["unlabeled"]} == {"A01", "B02"}
    assert {"PO001", "GIZLI-B-TIP"} <= {u["code"] for u in alanlar["evrak_tipi"]["unlabeled"]}
    assert alanlar["firma_kodu"]["entries"] == []
    _ad(admin, "firma_kodu", "A01", FIRMA_A_AD)
    alanlar = {f["field"]: f for f in admin.get("/api/settings/sozluk").json()["fields"]}
    assert [u["code"] for u in alanlar["firma_kodu"]["unlabeled"]] == ["B02"]
    # izleyiciye adsız kod listesi verilmez (kapsam kuralı aynen)
    iz = _izleyici_a(admin)
    d = iz.get("/api/settings/sozluk").json()
    assert "B02" not in str(d) and all("unlabeled" not in f for f in d["fields"])


def test_yazim_yolu_golge_gorunume_takilmaz(ortam, db_path):
    """Firma ad katmanı bir görünümdür; içe aktarmanın firma yazımı ana tabloya gider (görünüme yazım = hata)."""
    from app.database import get_db
    from app.services import importer
    _ad(ortam, "firma_kodu", "A01", FIRMA_A_AD)
    conn = get_db()
    try:
        yeni = importer._get_or_create_company(conn, "Z77", None)
        assert conn.execute("SELECT code FROM main.companies WHERE id=?", (yeni,)).fetchone()[0] == "Z77"
        # görünüm sütunları = tablo sütunları (companies'e sütun eklenirse database.firma_ad_gorunumu_sql de güncellenir)
        tablo = [r[1] for r in conn.execute("PRAGMA main.table_info(companies)")]
        gorunum = [r[1] for r in conn.execute("PRAGMA temp.table_info(companies)")]
        assert tablo == gorunum == ["id", "code", "name"]
        assert conn.execute("SELECT name FROM companies WHERE code='A01'").fetchone()[0] == FIRMA_A_AD
    finally:
        conn.close()
