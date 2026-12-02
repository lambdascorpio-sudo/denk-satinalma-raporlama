"""Tur 63-H e2e tohumu (UYDURMA, Tur 62-D deseni: KENDİ firmasında) — rapordan satır çıkarma vakaları için üç ürün,
iki sipariş. Ortak tohum (sunucu_e2e.py) DEĞİŞMEZ; tedarikçi ortak tohumdan yalnız okunur.
Kullanım: python t63h_tohum.py <db_yolu> ekle|sil → JSON {firma, urunler:{kod: id}}
`sil`: tohum + vakanın kaydettiği "E2E Hariç" raporları + bu ürünlere kurulmuş hariç tutma kuralları.
"""
import json
import sqlite3
import sys

FIRMA = "E2EHRC"
URUNLER = (("E2E-HRC-01", "E2E Hariç Palet"), ("E2E-HRC-02", "E2E Hariç Koli"), ("E2E-HRC-03", "E2E Hariç Film"))
SIPARISLER = ("E2E-HRC-SIP1", "E2E-HRC-SIP2")
# (sipariş, ürün sırası, miktar, birim fiyat)
KALEMLER = ((0, 0, 10, 400), (0, 1, 20, 50), (0, 2, 5, 30), (1, 0, 4, 400), (1, 1, 10, 50))


def sil(c):
    kodlar = [k for k, _ in URUNLER]
    soru = ",".join("?" * len(kodlar))
    try:
        c.execute(f"DELETE FROM hesap_haric_kurallari WHERE duzey = 'urun' AND hedef_id IN "
                  f"(SELECT id FROM products WHERE code IN ({soru}))", kodlar)
    except sqlite3.OperationalError:
        pass
    c.execute("DELETE FROM saved_reports WHERE name LIKE 'E2E Hariç%'")
    c.execute(f"DELETE FROM order_items WHERE order_id IN (SELECT id FROM purchase_orders WHERE order_no IN "
              f"({','.join('?' * len(SIPARISLER))}))", SIPARISLER)
    c.execute(f"DELETE FROM purchase_orders WHERE order_no IN ({','.join('?' * len(SIPARISLER))})", SIPARISLER)
    c.execute(f"DELETE FROM products WHERE code IN ({soru})", kodlar)
    c.execute("DELETE FROM companies WHERE code = ?", (FIRMA,))


def ekle(c):
    o = c.execute("SELECT supplier_id, donem_tarihi FROM purchase_orders WHERE order_no = 'E2E-SIP-0001'").fetchone()
    f = c.execute("INSERT INTO companies(code, name) VALUES (?, 'E2E Firma Hariç')", (FIRMA,)).lastrowid
    urun = {k: c.execute("INSERT INTO products(code, name) VALUES (?, ?)", (k, ad)).lastrowid for k, ad in URUNLER}
    sip = [c.execute("INSERT INTO purchase_orders(order_no, company_id, supplier_id, approval_date, currency, exchange_rate) "
                     "VALUES (?, ?, ?, ?, 'TRY', 1.0)", (no, f, o["supplier_id"], o["donem_tarihi"])).lastrowid
           for no in SIPARISLER]
    ids = list(urun.values())
    for s, u, q, p in KALEMLER:
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) VALUES (?, ?, ?, ?, ?)",
                  (sip[s], ids[u], q, p, q * p))
    return {"firma": f, "urunler": urun}


if __name__ == "__main__":
    c = sqlite3.connect(sys.argv[1])
    c.row_factory = sqlite3.Row
    sil(c)
    out = ekle(c) if sys.argv[2] == "ekle" else {}
    c.commit()
    print(json.dumps(out))
