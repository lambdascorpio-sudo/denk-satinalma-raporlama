"""Tur 35-D e2e tohumu (UYDURMA): 47 ürünlü bir tedarikçi ekler / siler (çekmece › Ürünler "10 / 47" senaryosu).
Ortak e2e tohumu (sunucu_e2e.py) DEĞİŞMEZ — diğer testlerin sayıları bozulmasın; yalnız cekmece-tiklama.e2e.ts kullanır,
test sonunda geri alınır.
Kullanım: python urun47_tohum.py <db_yolu> ekle|sil → JSON {supplier_id, urun}
"""
import json
import sqlite3
import sys

TED, ON, N = "E2E Tedarikci 47U", "E2E-47U-", 47
# Tur 62-D: siparişler KENDİ firmasında — ortak tohum firması Z01'e satır eklenmez; paralel koşan sayım vakaları
# (disa-aktarma ?firma=Z01) bu tedarikçinin 47 ürününü/siparişini görmez.
FIRMA_KOD, FIRMA_AD = "E2E47U", "E2E Firma 47U"


def sil(c):
    c.execute(f"DELETE FROM order_items WHERE order_id IN (SELECT id FROM purchase_orders WHERE order_no LIKE '{ON}%')")
    c.execute(f"DELETE FROM purchase_orders WHERE order_no LIKE '{ON}%'")
    c.execute(f"DELETE FROM products WHERE code LIKE '{ON}%'")
    c.execute("DELETE FROM suppliers WHERE name = ?", (TED,))
    c.execute("DELETE FROM companies WHERE code = ?", (FIRMA_KOD,))


def main(db, kip):
    c = sqlite3.connect(db)
    sil(c)
    if kip == "sil":
        c.commit()
        print(json.dumps({"supplier_id": None, "urun": 0}))
        return
    firma = c.execute("INSERT INTO companies(code, name) VALUES (?, ?)", (FIRMA_KOD, FIRMA_AD)).lastrowid
    sid = c.execute("INSERT INTO suppliers(name) VALUES (?)", (TED,)).lastrowid
    for i in range(1, N + 1):
        pid = c.execute("INSERT INTO products(code, name, unit) VALUES (?, ?, 'AD')",
                        (f"{ON}{i:03d}", f"E2E 47U Urun {i:02d}")).lastrowid
        oid = c.execute("INSERT INTO purchase_orders(order_no, company_id, supplier_id, approval_date, "
                        "currency, exchange_rate) VALUES (?, ?, ?, '2026-01-15', 'TRY', 1.0)",
                        (f"{ON}{i:03d}", firma, sid)).lastrowid
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, "
                  "delivery_status) VALUES (?, ?, 1, 'AD', ?, ?, 'OK')", (oid, pid, 100.0 * i, 100.0 * i))
    c.commit()
    print(json.dumps({"supplier_id": sid, "urun": N}))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
