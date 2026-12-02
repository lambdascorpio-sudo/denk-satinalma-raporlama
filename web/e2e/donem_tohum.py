"""Tur 41 P e2e tohumu (UYDURMA): dönem satınalma özeti için evrak tipi (PO001/PO002) ve iki ürün grubu (hizmet +
alt grubu) ekler / geri alır. Ortak e2e tohumu (sunucu_e2e.py) DEĞİŞMEZ; yalnız t41p-donem-ozeti.e2e.ts kullanır.
Kullanım: python donem_tohum.py <db_yolu> ekle|sil → JSON {hizmet_id, bakim_id}
"""
import json
import sqlite3
import sys

HIZMET, BAKIM = "E2E Hizmet", "E2E Bakim"
URUNLER = {"E2E Urun 01": HIZMET, "E2E Urun 02": HIZMET, "E2E Urun 03": BAKIM}


def main(db, kip):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    eski = [r["id"] for r in c.execute("SELECT id FROM product_categories WHERE name IN (?, ?)", (HIZMET, BAKIM))]
    if eski:
        q = ",".join("?" * len(eski))
        c.execute(f"UPDATE products SET category_id = NULL WHERE category_id IN ({q})", eski)
        c.execute(f"DELETE FROM product_categories WHERE id IN ({q})", eski)
    c.execute("UPDATE purchase_orders SET order_type = 'PO001' WHERE order_no LIKE 'E2E-SIP-%'")   # ortak tohum değeri (61-E3)
    if kip == "sil":
        c.commit()
        print(json.dumps({}))
        return
    c.execute("UPDATE purchase_orders SET order_type = CASE WHEN id % 5 = 0 THEN 'PO002' ELSE 'PO001' END "
              "WHERE order_no LIKE 'E2E-SIP-%'")
    hz = c.execute("INSERT INTO product_categories(name, parent_id) VALUES (?, NULL)", (HIZMET,)).lastrowid
    bk = c.execute("INSERT INTO product_categories(name, parent_id) VALUES (?, ?)", (BAKIM, hz)).lastrowid
    for ad, grup in URUNLER.items():
        c.execute("UPDATE products SET category_id = ? WHERE name = ?", (hz if grup == HIZMET else bk, ad))
    c.commit()
    print(json.dumps({"hizmet_id": hz, "bakim_id": bk}))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
