"""Mesaj 30 (C) e2e tohumu (UYDURMA): kalemlere gizli serbest alan "Proje Kodu" (field_registry + extra) ve üç talep
(biri ortak e2e siparişine bağlı = siparişe döndü, ikisi bağsız = bekliyor) ve E2E kalemlerine kalem durumu kodu
(acik/kapandi) yazar / geri alır. Ortak e2e tohumu
(sunucu_e2e.py) DEĞİŞMEZ — yalnız m30c-tablo-filtre.e2e.ts içinde kullanılır.
Kullanım:
  python m30c_tohum.py <db_yolu> ekle|sil → JSON {talepler:[…], bagli_siparis}
  python m30c_tohum.py <xlsx_yolu> say      → veri sayfasının (Dayanak/Filtre dışındaki ilk sayfa) satır sayısı, başlık hariç
"""
import json
import os
import sqlite3
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from app.services.kimlik import numara_anahtari  # noqa: E402  (anahtar TEK KAYNAK)

ALAN, BASLIK = "e2e_proje", "Proje Kodu"
BAGLI_SIPARIS = "E2E-SIP-0005"
TALEPLER = ("E2E-TLP-C1", "E2E-TLP-C2", "E2E-TLP-C3")


def say(yol):
    import openpyxl
    wb = openpyxl.load_workbook(yol, read_only=True)
    ws = next(w for w in wb.worksheets if w.title not in ("Dayanak", "Filtre"))
    dolu = sum(1 for r in ws.iter_rows(values_only=True) if any(v is not None and v != "" for v in r))
    print(dolu - 1)


def temizle(c):
    c.execute("DELETE FROM field_registry WHERE key = ?", (ALAN,))
    c.execute("UPDATE order_items SET extra = json_remove(extra, ?) WHERE json_valid(extra) AND json_extract(extra, ?) "
              "IS NOT NULL", (f'$."{ALAN}"', f'$."{ALAN}"'))
    for no in TALEPLER:
        for r in c.execute("SELECT id FROM requisitions WHERE req_no = ?", (no,)).fetchall():
            c.execute("DELETE FROM requisition_items WHERE requisition_id = ?", (r["id"],))
            c.execute("DELETE FROM requisitions WHERE id = ?", (r["id"],))
        c.execute("UPDATE order_items SET req_no = NULL, req_key = NULL WHERE req_no = ?", (no,))
    # kalem durumu (kod): ortak tohum yazmaz → yalnız E2E kalemlerinde geri alınır
    c.execute("UPDATE order_items SET line_status = NULL WHERE order_id IN "
              "(SELECT id FROM purchase_orders WHERE order_no LIKE 'E2E-SIP-%')")


def main(db, kip):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    temizle(c)
    out = {"talepler": list(TALEPLER), "bagli_siparis": BAGLI_SIPARIS}
    if kip == "ekle":
        c.execute("INSERT INTO field_registry(key, label, entity, source, first_seen, last_seen) "
                  "VALUES (?, ?, 'order_items', 'serbest', datetime('now'), datetime('now'))", (ALAN, BASLIK))
        # Sipariş no çiftse PR-A, tekse PR-B (her tedarikçide iki değer de var)
        for r in c.execute("SELECT oi.id, po.order_no FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                           "WHERE po.order_no LIKE 'E2E-SIP-%'").fetchall():
            deger = "PR-A" if int(r["order_no"][-4:]) % 2 == 0 else "PR-B"
            c.execute("UPDATE order_items SET extra = json_set(CASE WHEN json_valid(extra) THEN extra ELSE '{}' END, ?, ?) "
                      "WHERE id = ?", (f'$."{ALAN}"', deger, r["id"]))
            # kalem durumu ham kod (sunucu değeri): çift → acik, tek → kapandi; ekranda okunur etiket görünmeli
            c.execute("UPDATE order_items SET line_status = ? WHERE id = ?",
                      ("acik" if int(r["order_no"][-4:]) % 2 == 0 else "kapandi", r["id"]))
        o = c.execute("SELECT id, company_id, donem_tarihi FROM purchase_orders WHERE order_no = ?", (BAGLI_SIPARIS,)).fetchone()
        k = c.execute("SELECT id, product_id FROM order_items WHERE order_id = ? ORDER BY id LIMIT 1", (o["id"],)).fetchone()
        d0 = date.fromisoformat(o["donem_tarihi"][:10])
        for i, no in enumerate(TALEPLER):
            tid = c.execute("INSERT INTO requisitions(req_no, req_key, company_id, request_date, requestor, dept) "
                            "VALUES (?, ?, ?, ?, 'E2E Talepci', 'E2E Bolum')",
                            (no, numara_anahtari(no), o["company_id"], (d0 - timedelta(days=5 + i)).isoformat())).lastrowid
            c.execute("INSERT INTO requisition_items(requisition_id, line_no, product_id, quantity, unit) "
                      "VALUES (?, 1, ?, ?, 'AD')", (tid, k["product_id"], 2 + i))
        c.execute("UPDATE order_items SET req_no = ?, req_key = ? WHERE id = ?",
                  (TALEPLER[0], numara_anahtari(TALEPLER[0]), k["id"]))
    c.commit()
    print(json.dumps(out))


if __name__ == "__main__":
    if sys.argv[2] == "say":
        say(sys.argv[1])
    else:
        main(sys.argv[1], sys.argv[2])
