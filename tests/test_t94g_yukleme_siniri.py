"""Tur 94-G G-B: içe aktarma sınırları — gövde tavanı (B1), zip bombası (B2), /apply uzantı denetimi (B3), dışa aktarma
formül kalkanı (B4). Mevcut içe aktarma davranışı değişmez; yalnız sınır eklenir."""
import io
import tracemalloc
import zipfile

import openpyxl
import pytest

from app.routers import export as EX
from app.routers import import_ as imp
from app.services.sources import excel as XL
from app.services.sources.base import KaynakHatasi

CSV = b"order_no,supplier_name\nS1,Tedarikci\n"


def _xlsx() -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["order_no", "supplier_name"])
    ws.append(["S1", "Tedarikçi"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _bomba(acik_mb: int = 20) -> bytes:
    """Geçerli xlsx kabı + sıfır dolu büyük üye (oran ~1000:1). Bellekte, parça parça sıkıştırılır."""
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(_xlsx())) as kaynak, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for ad in kaynak.namelist():
            z.writestr(ad, kaynak.read(ad))
        with z.open("xl/media/sifir.bin", "w") as f:
            parca = bytes(1024 * 1024)
            for _ in range(acik_mb):
                f.write(parca)
    return buf.getvalue()


def _cok_parcali(veri: bytes, ad: str = "a.csv"):
    sinir = "denk94g"
    govde = (f'--{sinir}\r\nContent-Disposition: form-data; name="file"; filename="{ad}"\r\n'
             f"Content-Type: application/octet-stream\r\n\r\n").encode() + veri + f"\r\n--{sinir}--\r\n".encode()
    return govde, {"content-type": f"multipart/form-data; boundary={sinir}"}


# ─── B1: gövde tavanı ────────────────────────────────────────────────────────

def test_content_length_tavan_ustu_govde_okunmadan_413(client):
    govde, bas = _cok_parcali(CSV)
    bas["content-length"] = str(imp.MAX_DOSYA + imp.FORM_PAYI + 1)    # gövde küçük: okunsaydı tavan aşılmazdı
    r = client.post("/api/import/preview", content=govde, headers=bas)
    assert r.status_code == 413
    assert r.json()["detail"] == imp.DOSYA_BUYUK_METNI


def test_paket_content_length_tavan_ustu_413(client):
    govde, bas = _cok_parcali(CSV)
    bas["content-length"] = str(imp.MAX_PAKET + imp.FORM_PAYI + 1)
    r = client.post("/api/import/paket", content=govde, headers=bas)
    assert r.status_code == 413
    assert r.json()["detail"] == imp.PAKET_BUYUK_METNI


def test_content_length_siz_buyuk_govde_413(admin_client, monkeypatch):
    monkeypatch.setattr(imp, "MAX_DOSYA", 2000)
    monkeypatch.setattr(imp, "FORM_PAYI", 500)
    govde, bas = _cok_parcali(CSV * 400)

    def akis():                                       # üreteç: httpx Content-Length koymaz (chunked)
        for i in range(0, len(govde), 1000):
            yield govde[i:i + 1000]
    r = admin_client.post("/api/import/preview", content=akis(), headers=bas)
    assert r.status_code == 413
    assert r.json()["detail"] == imp.DOSYA_BUYUK_METNI


def test_yalan_kucuk_content_length_buyuk_govde_413(admin_client, monkeypatch):
    monkeypatch.setattr(imp, "MAX_DOSYA", 2000)
    monkeypatch.setattr(imp, "FORM_PAYI", 500)
    govde, bas = _cok_parcali(CSV * 400)
    bas["content-length"] = "100"
    r = admin_client.post("/api/import/preview", content=govde, headers=bas)
    assert r.status_code == 413


def test_form_payi_icinde_ama_dosya_tavan_ustu_413(admin_client, monkeypatch):
    monkeypatch.setattr(imp, "MAX_DOSYA", 2000)     # istek tavanı 2000 + 1 MB: istek geçer, dosya tavanı yakalar
    r = admin_client.post("/api/import/preview", files={"file": ("a.csv", CSV * 400, "text/csv")})
    assert r.status_code == 413
    assert r.json()["detail"] == imp.DOSYA_BUYUK_METNI
    r = admin_client.post("/api/import/paket", files=[("files", ("a.csv", CSV * 400, "text/csv"))])
    assert r.status_code == 413


def test_tavan_alti_dosya_gecer(admin_client):
    r = admin_client.post("/api/import/preview", files={"file": ("a.csv", CSV, "text/csv")})
    assert r.status_code == 200, r.text
    r = admin_client.post("/api/import/preview", files={"file": ("a.xlsx", _xlsx(), "application/octet-stream")})
    assert r.status_code == 200, r.text
    assert r.json()["headers"][:2] == ["order_no", "supplier_name"]


# ─── B2: zip bombası ─────────────────────────────────────────────────────────

def test_zip_bombasi_bellek_patlamadan_anlasilir_hata(admin_client):
    bomba = _bomba(20)
    assert len(bomba) < 1024 * 1024 and XL.zip_bombasi_mi(bomba)
    tracemalloc.start()
    try:
        r = admin_client.post("/api/import/preview", files={"file": ("b.xlsx", bomba, "application/octet-stream")})
        _, tepe = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert r.status_code == 400
    assert r.json()["detail"] == XL.ZIP_BOMBA_METNI
    assert tepe < 10 * 1024 * 1024                   # 20 MB'lık üye açılmadı


def test_zip_bombasi_apply_ve_paket(admin_client):
    bomba = _bomba(20)
    r = admin_client.post("/api/import/apply", files={"file": ("b.xlsx", bomba, "application/octet-stream")},
                          data={"data_type": "orders", "mapping_json": '{"order_no": 0}', "dry_run": "true"})
    assert r.status_code == 400
    assert r.json()["detail"] == XL.ZIP_BOMBA_METNI
    r = admin_client.post("/api/import/paket", files=[("files", ("b.xlsx", bomba, "application/octet-stream")),
                                                      ("files", ("a.csv", CSV, "text/csv"))])
    assert r.status_code == 200, r.text
    assert XL.ZIP_BOMBA_METNI in r.text


def test_zip_toplam_tavani_ve_normal_xlsx(monkeypatch, tmp_path):
    assert not XL.zip_bombasi_mi(_xlsx())
    assert not XL.zip_bombasi_mi(CSV)                # zip değil: karar asıl okumanın
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_STORED) as z:
        z.writestr("a.bin", bytes(5000))
    monkeypatch.setattr(XL, "ZIP_ACIK_TAVAN", 4000)
    assert XL.zip_bombasi_mi(buf.getvalue())


def test_openpyxl_dusus_yolu_da_reddeder(tmp_path):
    yol = tmp_path / "b.xlsx"
    yol.write_bytes(_bomba(5))
    with pytest.raises(KaynakHatasi):
        XL.ExcelKaynak(str(yol))._wb()
    with pytest.raises(XL.HizliOkumaYok):
        XL.hizli_oku(yol.read_bytes())


# ─── B3: /apply uzantı ───────────────────────────────────────────────────────

@pytest.mark.parametrize("ad", ["veri", "veri.txt", "a.xlsx:x", "a.xlsx::$DATA"])
def test_apply_uzantisiz_ya_da_yanlis_uzanti_400(admin_client, ad):
    r = admin_client.post("/api/import/apply", files={"file": (ad, CSV, "text/csv")},
                          data={"data_type": "orders", "mapping_json": '{"order_no": 0}', "dry_run": "true"})
    assert r.status_code == 400
    assert r.json()["detail"] == imp.UZANTI_METNI


def test_gecici_dosya_izinsiz_uzanti_yazilmaz():
    from types import SimpleNamespace
    from fastapi import HTTPException
    with pytest.raises(HTTPException):
        with imp._GeciciDosya(SimpleNamespace(filename="a.xlsx:x"), b"x"):
            pass


# ─── B4: dışa aktarma formül kalkanı ─────────────────────────────────────────

def test_hizli_yazimda_formul_gorunumlu_metin_formul_olmaz():
    cols = [("Metin", "text", 20), ("Serbest", "auto", 12), ("Tutar", "money", 12)]
    satirlar = [["=1+1", "=1+1", "=1+1"],
                ["@SUM(1)", "+cmd|x", "\t=1"],
                [EX.Notlu("=1+1", "not: satır openpyxl yolundan yazılır"), "=1+1", None]]
    wb = openpyxl.load_workbook(io.BytesIO(EX._build("D", "Veri", cols, iter(satirlar), {})))
    ws = wb["Veri"]
    gorulen = [c for row in ws.iter_rows() for c in row if isinstance(c.value, str) and ("1+1" in c.value
               or "SUM(1)" in c.value or "cmd|" in c.value or c.value.endswith("=1"))]
    assert len(gorulen) >= 8
    for c in gorulen:
        assert c.data_type != "f", (c.coordinate, c.value)
        assert c.value.startswith("'"), (c.coordinate, c.value)
