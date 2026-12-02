"""Tarayıcı testleri (Playwright) için sunucu: BOŞ geçici veritabanı + UYDURMA veri (gerçek firma/ürün YOK).

Kullanım: python web/e2e/sunucu_e2e.py <gecici_klasor> <port>
- Depo koduna dokunmadan DB/ini/yükleme yolları süreç içinde geçici klasöre yamalanır (denk-demo/sunucu.py deseni).
- Veri içe aktarma ucundan (/api/import/apply) yüklenir: xlsx'ler bellekte üretilir, diske/depoya yazılmaz.
- Yönetici: admin / E2E-Sifre-2026 (varsayılan şifre değiştirilmiş).
- Sonra uvicorn 127.0.0.1:<port>'ta koşar; Playwright kendi başlattığı bu süreci kendisi kapatır.
"""
import datetime
import io
import json
import os
import shutil
import sys

KOK = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
GEC = os.path.abspath(sys.argv[1])
PORT = int(sys.argv[2])
SIFRE = "E2E-Sifre-2026"

if os.path.isdir(GEC):
    shutil.rmtree(GEC)
os.makedirs(os.path.join(GEC, "uploads"), exist_ok=True)
sys.path.insert(0, KOK)
os.environ.pop("DENK_PROFIL", None)
os.environ.pop("SECURE_COOKIES", None)

import app.config as config  # noqa: E402

config.INI_PATH = os.path.join(GEC, "denk.ini")
import app.database as database  # noqa: E402

database.DB_PATH = os.path.join(GEC, "procurement.db")
import app.routers.import_ as imp  # noqa: E402

imp.UPLOAD_DIR = os.path.join(GEC, "uploads")

import openpyxl  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def _xlsx(basliklar, satirlar) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(basliklar)
    for r in satirlar:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _yukle(c, ad, basliklar, satirlar, esleme, tur, anahtar=None):
    veri = {"data_type": tur, "mapping_json": json.dumps(esleme), "mode": "merge", "replace_onay": "false",
            "dry_run": "false"}
    if anahtar:
        veri["match_key"] = anahtar
    r = c.post("/api/import/apply", files={"file": (ad, _xlsx(basliklar, satirlar), "application/octet-stream")},
               data=veri)
    assert r.status_code == 200, r.text[:500]
    j = r.json()
    assert not j.get("errors"), j.get("errors")


def tohumla():
    bugun = datetime.date.today()
    tarih = lambda gun: (bugun - datetime.timedelta(days=gun)).strftime("%d.%m.%Y")  # noqa: E731
    with TestClient(app) as c:
        # Tur 94-C: kurulum yapılmış sayılır (ilk açılış ekranı çıkmaz; TestClient yerel istek değildir → varsayılan
        # hesap girişi kurulum öncesi 403 olurdu)
        k = database.get_db()
        k.execute("INSERT OR REPLACE INTO settings(key, value) VALUES('kurulum', '{\"e2e\": true}')")
        k.commit()
        k.close()
        assert c.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).status_code == 200
        assert c.post("/api/auth/change-password",
                      json={"old_password": "admin123", "new_password": SIFRE}).status_code == 200
        # Siparişler: 60 sipariş × 1–2 kalem, 8 uydurma tedarikçi, 12 uydurma ürün; fiyatlar zamanla artar
        # (son alıma göre pahalı bulgusu çıksın diye). Sipariş tipi PO001 (Tur 45: teklif analizi yalnız Ayarlar'daki evrak
        # tiplerinde, varsayılan PO001; tipsiz siparişe bağlı teklif grubu Teklifler › Grup'ta görünmez — Tur 61-E3).
        sb = ["order_no", "company_code", "order_type", "supplier_name", "product_name", "approval_date",
              "stock_entry_date", "amount_excl_tax", "quantity", "unit_price", "currency"]
        satirlar = []
        for i in range(60):
            ted = f"E2E Tedarikci {i % 8 + 1:02d}"
            for k in range(1 + i % 2):
                u = (i + k * 5) % 12 + 1
                fiyat = 10.0 * u + i * 0.75 + k
                miktar = 3 + (i % 5)
                satirlar.append([f"E2E-SIP-{i + 1:04d}", "Z01", "PO001", ted, f"E2E Urun {u:02d}", tarih(300 - i * 4),
                                 tarih(296 - i * 4), round(fiyat * miktar, 2), miktar, fiyat, "TRY"])
        _yukle(c, "e2e-siparis.xlsx", sb, satirlar, {k: i for i, k in enumerate(sb)}, "orders", "order_no")
        # Teklifler: 6 talep × 2–3 tedarikçi
        tb = ["internal_req_no", "company_code", "supplier_name", "product_name", "price", "currency", "notes"]
        tsat = []
        for t in range(6):
            for s in range(2 + t % 2):
                tsat.append([f"E2E-TLP-{t + 1:03d}", "Z01", f"E2E Tedarikci {s + 1:02d}", f"E2E Urun {t + 1:02d}",
                             20.0 + t * 3 + s * 2, "TRY", f"not {t}-{s}"])
        _yukle(c, "e2e-teklif.xlsx", tb, tsat, {k: i for i, k in enumerate(tb)}, "quotes")
        # Risk › Onay kaydı boş: uydurma siparişler küçük tutarlı (≤ ~2.300 TL), varsayılan eşik 500 bin TL → sekme boştu ve
        # Risk'in dolu indirme yolu e2e'de hiç koşmuyordu. Eşik 1.500 TL → 3 sipariş (yeni veri satırı yok; Tur 61-E3).
        assert c.put("/api/settings/uyum_onaysiz_esik_tl", json={"value": "1500"}).status_code == 200
        # Yedekler: içe aktarma yedeklerinin üstüne iki elle yedek (en yeni silinemez senaryosu)
        for _ in range(2):
            assert c.post("/api/settings/backups").status_code == 200
    print("E2E DB hazir:", database.DB_PATH, "PID", os.getpid(), flush=True)


if __name__ == "__main__":
    tohumla()
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
