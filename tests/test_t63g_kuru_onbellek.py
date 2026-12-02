"""Tur 63-G: içe aktarma KURU çalıştırması (dry_run) önbelleği boşaltmaz.

Kuru çalıştırma iş verisini ROLLBACK eder; tek kalıcı izi yükleme kaydıdır (`import_runs`, analiz girdisi değil —
hiçbir önbellekli hesap okumaz). Eskiden bu kaydın commit'i veri sürümünü değiştiriyor, tüm analiz önbelleği düşüyordu
(RAPOR-63C E2: ölçüldü 5→8). Gerçek içe aktarma sürümü değiştirmeye DEVAM eder (bayat sayı olamaz)."""
import sqlite3

from tests.test_ice_aktarma import ORDERS_HEADERS, _apply, _xlsx_bytes

SATIRLAR = [
    ["P1", "01", "Tedarikçi A", "Ürün A", "05.01.2026", "10.01.2026", 100, 5],
    ["P2", "01", "Tedarikçi B", "Ürün B", "06.01.2026", "11.01.2026", 200, 3],
]


def _kayit_sayisi(db_path):
    c = sqlite3.connect(db_path)
    try:
        return c.execute("SELECT count(*), sum(dry_run) FROM import_runs").fetchone()
    finally:
        c.close()


def test_kuru_calistirma_veri_surumunu_degistirmez_kaydi_yazar(admin_client, db_path):
    from app.services.analytics import icgoru as I
    _apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, SATIRLAR), mode="replace")
    once_kayit = _kayit_sayisi(db_path)
    surum = I.veri_surumu()
    r = _apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, SATIRLAR[:1]), mode="replace", dry_run=True)
    assert r["dry_run"] is True and r["import_run_id"]
    sonra_kayit = _kayit_sayisi(db_path)
    assert sonra_kayit[0] == once_kayit[0] + 1 and (sonra_kayit[1] or 0) == (once_kayit[1] or 0) + 1   # kayıt YAZILDI
    assert I.veri_surumu() == surum, "kuru çalıştırma veri sürümünü değiştirdi → tüm önbellek boşalır"


def test_gercek_ice_aktarma_veri_surumunu_degistirir(admin_client):
    from app.services.analytics import icgoru as I
    _apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, SATIRLAR), mode="replace")
    surum = I.veri_surumu()
    _apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, SATIRLAR[:1]), mode="replace")
    assert I.veri_surumu() != surum


# ─── Tur 63-G: Açık siparişler Excel'i — başlık ≤ 15 + "Açıklamalar" sayfası (diğer Excel'ler gibi) ─────────────

def _acik_excel(c, **q):
    import io
    import openpyxl
    r = c.get("/api/acik-siparisler/excel", params=q)
    assert r.status_code == 200, r.text
    return openpyxl.load_workbook(io.BytesIO(r.content), read_only=True)


def test_acik_excel_kisa_baslik_ve_aciklamalar(admin_client, db_path):
    from tests import test_t47f_acik_siparis as T
    T._x(db_path, T.TOHUM)                      # Tur 47-F uydurma açık kalemleri (her kuyrukta satır var)
    for kuyruk, ek in (("gecikmis", {}), ("fatura", {"alt": "fiyat"}),
                       ("fatura", {"alt": "fiyat", "sutunlar": "order_no,unit_price,kuyruk_tutar,kuyruk_kdv,kuyruk_fatura_pb"})):
        wb = _acik_excel(admin_client, kuyruk=kuyruk, **ek)
        veri = [n for n in wb.sheetnames if n not in ("Dayanak", "Açıklamalar")]
        assert len(veri) == 1 and wb.sheetnames[-1] == "Açıklamalar", wb.sheetnames
        bas = [v for v in next(wb[veri[0]].iter_rows(max_row=1, values_only=True)) if v]
        assert bas and all(len(str(b)) <= 15 for b in bas), bas
        ac = {r[0]: r for r in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True)}
        assert set(ac) <= set(bas), "Açıklamalar yalnız dosyadaki başlıkları anlatır"
        tl = "Kalan TL" if kuyruk == "gecikmis" else "Fark TL"
        assert tl in ac and "kur çevrimli" in ac[tl][2]
        if kuyruk == "fatura":
            assert ac["Sipariş fiyatı"][1] == "Sipariş birim fiyatı"
        if "kuyruk_fatura_pb" in ek.get("sutunlar", ""):
            assert "Fatura PB" in ac and "KDV" in ac
        dayanak = " ".join(str(v) for r in wb["Dayanak"].iter_rows(values_only=True) for v in r if v is not None)
        assert "Satır sayısı: Açıklamalar" not in dayanak
