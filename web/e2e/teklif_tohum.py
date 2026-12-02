"""Tur 30-B e2e tohumu (UYDURMA): bir siparişe teklif no + üç tedarikçiden kalem teklifleri ekler / siler.
Ortak e2e tohumu (sunucu_e2e.py) DEĞİŞMEZ — diğer testlerin sayıları (ör. 6 teklif grubu) bozulmasın; bu dosya
yalnız teklif-karsilastirma.e2e.ts içinde kullanılır ve test sonunda geri alınır.
Kullanım: python teklif_tohum.py <db_yolu> ekle|sil → JSON {order_id, secilen_toplam, usd_toplam_tl, kalem}
"""
import json
import sqlite3
import sys

SIP, RFQ = "E2E-SIP-0060", "E2E-RFQ-30B"


def main(db, kip):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    o = c.execute("SELECT id, company_id, supplier_id FROM purchase_orders WHERE order_no = ?", (SIP,)).fetchone()
    c.execute("DELETE FROM quotes WHERE rfq_key = ?", (RFQ,))
    if kip == "sil":
        c.execute("UPDATE purchase_orders SET rfq_no = NULL, rfq_key = NULL, order_type = 'PO001' WHERE id = ?", (o["id"],))
        c.commit()
        print(json.dumps({"order_id": o["id"]}))
        return
    # Tur 45: teklif analizi yalnız Ayarlar'daki evrak tiplerinde (varsayılan PO001). Ortak tohum Tur 61-E3'ten beri
    # PO001 yükler; başka dosyanın tohumu (donem/yetki-profili) tipi değiştirmiş olabilir → bu sipariş yine PO001, `sil` PO001'e döner.
    c.execute("UPDATE purchase_orders SET rfq_no = ?, rfq_key = ?, order_type = 'PO001' WHERE id = ?", (RFQ, RFQ, o["id"]))
    usd = c.execute("SELECT id FROM suppliers WHERE name = 'E2E Tedarikci 07'").fetchone()["id"]
    eur = c.execute("SELECT id FROM suppliers WHERE name = 'E2E Tedarikci 08'").fetchone()["id"]
    kalemler = c.execute("SELECT product_id, quantity, unit_price FROM order_items WHERE order_id = ? ORDER BY id",
                         (o["id"],)).fetchall()
    sec_toplam = usd_tl = 0.0
    for k in kalemler:
        f_try = round(k["unit_price"] * 1.02, 4)
        f_usd = round(k["unit_price"] * 0.97 / 40.0, 4)
        sec_toplam += f_try * k["quantity"]
        usd_tl += round(f_usd * 40.0, 4) * k["quantity"]
        for sup, fiyat, pb, kur in ((o["supplier_id"], f_try, "TRY", None), (usd, f_usd, "USD", 40.0),
                                    (eur, 1.0, "EUR", 0.5)):
            c.execute("INSERT INTO quotes(rfq_no, rfq_key, supplier_id, company_id, product_id, price, quantity, unit, "
                      "currency, exchange_rate, quote_date) VALUES (?, ?, ?, ?, ?, ?, ?, 'AD', ?, ?, '2026-01-10')",
                      (RFQ, RFQ, sup, o["company_id"], k["product_id"], fiyat, k["quantity"], pb, kur))
    c.commit()
    print(json.dumps({"order_id": o["id"], "secilen_toplam": round(sec_toplam, 2), "usd_toplam_tl": round(usd_tl, 2),
                      "kalem": len(kalemler)}))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
