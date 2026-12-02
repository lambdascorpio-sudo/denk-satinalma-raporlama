"""Tur 36-B e2e tohumu (UYDURMA): bir ortak e2e siparişinin ilk kalemine talep no bağlar ve o talebin kaydını yazar /
geri alır. Ortak e2e tohumu (sunucu_e2e.py) DEĞİŞMEZ — yalnız talep-cekmece.e2e.ts içinde kullanılır; test sonunda talep
kaydı silinir, kalemin talep no'su eski değerine (ortak tohumda boş) döner.
Kullanım: python talep_tohum.py <db_yolu> ekle|sil [talep_no] [bagla|baglama] → JSON {siparis, siparis_no, talep, talep_no}
Tur 62-C: talep no DOSYA BAŞINA verilir (talep-cekmece / yetki-ekran-uclari ayrı no) — eşzamanlı koşuda biri ötekinin
tohumunu silmesin. Kalem bağı yalnız kendi talep no'suna dokunur; `baglama` kalemi hiç değiştirmez (bağ gerekmeyen vaka).
"""
import json
import os
import sqlite3
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from app.services.kimlik import numara_anahtari  # noqa: E402  (anahtar TEK KAYNAK)

SIPARIS, TALEP_VARSAYILAN = "E2E-SIP-0003", "E2E-TALEP-36B"


def main(db, kip, TALEP=TALEP_VARSAYILAN, bag="bagla"):
    if bag not in ("bagla", "baglama"):
        raise SystemExit(f"bilinmeyen bag kipi: {bag}")
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    o = c.execute("SELECT id, company_id, donem_tarihi FROM purchase_orders WHERE order_no = ?", (SIPARIS,)).fetchone()
    k = c.execute("SELECT id, product_id FROM order_items WHERE order_id = ? ORDER BY id LIMIT 1", (o["id"],)).fetchone()
    eski = c.execute("SELECT id FROM requisitions WHERE req_no = ? AND company_id = ?", (TALEP, o["company_id"])).fetchone()
    if eski:
        c.execute("DELETE FROM requisition_items WHERE requisition_id = ?", (eski["id"],))
        c.execute("DELETE FROM requisitions WHERE id = ?", (eski["id"],))
    # yalnız KENDİ talep no'sunun bağı çözülür (ortak tohumda kalem talep no'su boş)
    c.execute("UPDATE order_items SET req_no = NULL, req_key = NULL WHERE id = ? AND req_no = ?", (k["id"], TALEP))
    tid = None
    if kip == "ekle":
        d = date.fromisoformat(o["donem_tarihi"][:10]) - timedelta(days=10)
        tid = c.execute("INSERT INTO requisitions(req_no, req_key, company_id, request_date, requestor, dept) "
                        "VALUES (?, ?, ?, ?, 'E2E Talepci', 'E2E Bolum')",
                        (TALEP, numara_anahtari(TALEP), o["company_id"], d.isoformat())).lastrowid
        c.execute("INSERT INTO requisition_items(requisition_id, line_no, product_id, quantity, unit) VALUES (?, 1, ?, 5, 'AD')",
                  (tid, k["product_id"]))
        if bag == "bagla":
            c.execute("UPDATE order_items SET req_no = ?, req_key = ? WHERE id = ?", (TALEP, numara_anahtari(TALEP), k["id"]))
    c.commit()
    print(json.dumps({"siparis": o["id"], "siparis_no": SIPARIS, "talep": tid, "talep_no": TALEP}))


if __name__ == "__main__":
    main(*sys.argv[1:5])
