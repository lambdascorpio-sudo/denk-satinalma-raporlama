"""Tur 18E3 — ekran hatalarının sunucu tarafı. Uydurma fixture; gerçek firma/ürün adı YOK.

- Yedek sırası: aynı saniyedeki `_2` sayaçlı otomatik yedek, SONRA alınan elle yedekten "yeni" sayılmaz (mtime).
- Geri al metni: yükleme öncesi yedek elle de silinmiş olabilir — metin ikisini de söyler.
- Tek dosya önizlemesi: bozuk .xlsx 500 değil 400 + Türkçe metin (paketle aynı metin).
- Tür tanıma: başlıkları şablonla birebir aynı dosyanın türü KESİN (puan farkı aranmaz).
"""
import io
import os
import zipfile
from datetime import datetime

import openpyxl
import pytest

from app.services import backup as backup_svc
from app.services.importer import DATA_TYPES
from app.services.tanima import dosya as dosya_svc

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# ─── 7: yedek sırası gerçek oluşturma zamanıyla ─────────────────────────────────────────────────────────────

def _yaz(d, ad, mtime_ns):
    yol = os.path.join(d, ad)
    with open(yol, "wb") as f:
        f.write(b"x")
    os.utime(yol, ns=(mtime_ns, mtime_ns))
    return ad


def test_ayni_saniyede_sonra_alinan_elle_yedek_en_yeni(db_path):
    d = backup_svc.backup_dir()
    os.makedirs(d, exist_ok=True)
    t0 = int(datetime(2026, 9, 30, 12, 0, 0).timestamp() * 1e9)
    ilk = _yaz(d, "procurement-20260930-120000-ice-aktarma-orders.db", t0)
    iki = _yaz(d, "procurement-20260930-120000_2-ice-aktarma-orders.db", t0 + 1_000_000)
    elle = _yaz(d, "procurement-20260930-120000-elle.db", t0 + 2_000_000)
    adlar = [b["name"] for b in backup_svc.list_backups()]
    assert adlar == [elle, iki, ilk]
    # en yeni silinemez → ELLE yedek korunur, `_2` otomatik yedek silinebilir
    with pytest.raises(backup_svc.ProtectedError):
        backup_svc.silme_plani([elle])
    assert [a for a, _p, _s in backup_svc.silme_plani([iki])] == [iki]
    # saklama planı "en yeni"yi (i == 0) doğru yedekte görür
    assert backup_svc._entries()[0][0] == elle


def test_mtime_esitse_sayac_sonra_ad(db_path):
    d = backup_svc.backup_dir()
    os.makedirs(d, exist_ok=True)
    t0 = int(datetime(2026, 9, 30, 12, 0, 0).timestamp() * 1e9)
    a = _yaz(d, "procurement-20260930-120000-ice-aktarma-orders.db", t0)
    b = _yaz(d, "procurement-20260930-120000_2-ice-aktarma-orders.db", t0)
    c = _yaz(d, "procurement-20260930-115959-elle.db", t0 + 5_000_000)   # addaki saniye önce gelir
    assert [x["name"] for x in backup_svc.list_backups()] == [b, a, c]


def test_elle_yedek_saklama_planinda_korunur_ve_en_yeni(db_path):
    d = backup_svc.backup_dir()
    os.makedirs(d, exist_ok=True)
    t0 = int(datetime(2026, 9, 30, 12, 0, 0).timestamp() * 1e9)
    _yaz(d, "procurement-20260930-120000-ice-aktarma-orders.db", t0)
    _yaz(d, "procurement-20260930-120000_2-ice-aktarma-orders.db", t0 + 1_000_000)
    elle = _yaz(d, "procurement-20260930-120000-elle.db", t0 + 2_000_000)
    sil = {e[0] for e in backup_svc.saklama_plani(backup_svc._entries(), simdi=datetime(2026, 9, 30, 13))}
    assert elle not in sil and not sil


def test_geri_al_metni_elle_silmeyi_de_soyler(admin_client, db_path):
    from tests.test_t14f_veri_yonetimi import SH, SM, _q, _yukle
    j = _yukle(admin_client, SH, [["Y-1", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Vida", 1, "10.03.2024"]], SM, "orders")
    ad = _q(db_path, "SELECT yedek_ad FROM import_runs WHERE id=?", (j["import_run_id"],))[0][0]
    os.remove(backup_svc.resolve_backup(ad))
    r = admin_client.post("/api/settings/veri/sayim", json={"islem": "geri_al", "run_id": j["import_run_id"]})
    assert r.status_code == 409
    assert "yedek silinmiş (saklama kuralıyla ya da elle)" in r.json()["detail"]


# ─── 8: bozuk .xlsx tek dosya önizlemesi 400 ────────────────────────────────────────────────────────────────

def _zip_kitapsiz():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("x.txt", "uydurma")
    return b.getvalue()


def _kitap(basliklar, satirlar):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(basliklar)
    for r in satirlar:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


@pytest.mark.parametrize("icerik", [b"PK\x03\x04bozuk", b"zip degil, duz metin", "kitapsiz_zip", "kesik"])
def test_bozuk_xlsx_onizleme_400_turkce(admin_client, icerik):
    if icerik == "kitapsiz_zip":
        icerik = _zip_kitapsiz()
    elif icerik == "kesik":
        icerik = _kitap(["Sipariş No", "Tutar"], [["UYD-1", 10]])[:400]
    r = admin_client.post("/api/import/preview", files={"file": ("bozuk.xlsx", icerik, XLSX)},
                          data={"otomatik_baslik": "true"})
    assert r.status_code == 400, r.text[:300]
    assert "Dosya okunamadı" in r.json()["detail"] and "yeniden kaydedin" in r.json()["detail"]


def test_bozuk_xlsx_paket_ayni_metin(admin_client):
    r = admin_client.post("/api/import/paket", files=[("files", ("bozuk.xlsx", b"PK\x03\x04bozuk", XLSX))])
    assert r.status_code == 200
    k = r.json()["kaynaklar"][0]
    assert k["durum"] == "hata" and "Dosya okunamadı" in k["nedenler"][0]


# ─── 9: şablon başlıklı dosyanın türü KESİN ──────────────────────────────────────────────────────────────────

def _etiketler(dt, *atla):
    return [a["label"] for f, a in DATA_TYPES[dt]["fields"].items() if f not in atla]


def _teklif_satirlari(n=30):
    return [[f"UYD-D-{i}", "01", f"Uyd Tedarik {i % 4}", f"UYD-RFQ-{i // 3}", f"Uyd Parça {i % 7}", 10.0 + i % 5,
             1 + i % 9, "Adet", "TRY", "03.01.2026", f"UP-{i % 7:03d}", f"{1000000000 + i % 4}"] for i in range(n)]


def test_teklif_sablon_basliklari_tur_kesin(admin_client):
    h = ["Dahili Sipariş No", "Firma Kodu", "Tedarikçi Adı", "RFQ / Teklif İsteği No", "Malzeme Adı", "Fiyat",
         "Miktar", "Birim", "Para Birimi", "Teklif Tarihi", "Malzeme Kodu", "Tedarikçi VKN"]
    assert set(h) <= set(_etiketler("quotes"))
    r = admin_client.post("/api/import/preview", files={"file": ("t.xlsx", _kitap(h, _teklif_satirlari()), XLSX)},
                          data={"otomatik_baslik": "true"})
    assert r.status_code == 200, r.text[:300]
    to = r.json()["tur_onerisi"]
    assert to["tur"] == "quotes" and to["emin"] is True, to["kanit"]
    assert any("şablon" in k for k in to["kanit"])


def test_sablon_turu_kurallari():
    assert dosya_svc.sablon_turu(_etiketler("quotes", "notes")) == "quotes"
    assert dosya_svc.sablon_turu(_etiketler("orders")) == "orders"
    assert dosya_svc.sablon_turu(_etiketler("requisitions")) == "requisitions"
    assert dosya_svc.sablon_turu(_etiketler("ledger")) == "ledger"
    # şablon dışı tek başlık → kural uygulanmaz (puan kuralı karar verir)
    assert dosya_svc.sablon_turu(_etiketler("quotes") + ["Uydurma Sütun"]) is None
    # zorunlu alan eksik → uygulanmaz
    assert dosya_svc.sablon_turu(_etiketler("quotes", "internal_req_no")) is None
    # birden çok türe uyan kısa başlık kümesi → uygulanmaz
    assert dosya_svc.sablon_turu(["Firma Kodu", "Miktar"]) is None
