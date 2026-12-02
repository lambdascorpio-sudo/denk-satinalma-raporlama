"""Tur 31-B e2e tohumu (UYDURMA): ortak e2e siparişlerine satınalmacı adı yazar / siler.
Ortak e2e tohumu (sunucu_e2e.py) DEĞİŞMEZ — yalnız ekip.e2e.ts içinde kullanılır, test sonunda geri alınır
(satınalmacı alanı boşaltılır, kişi eşleme ayarı silinir).
Dağılım: 1-24 "Deneme Kurt" · 25-48 "Ornek Satinalmaci" · 49-56 "DKURT" (bitişik yazım → olası tekrar) · 57-60 boş.
Kullanım: python ekip_tohum.py <db_yolu> ekle|sil → JSON {kisi, siparis}
"""
import json
import sqlite3
import sys


def ad(i):
    if i <= 24:
        return "Deneme Kurt"
    if i <= 48:
        return "Ornek Satinalmaci"
    if i <= 56:
        return "DKURT"
    return None


def main(db, kip):
    c = sqlite3.connect(db)
    c.execute("DELETE FROM settings WHERE key = 'ekip_kisi_esleme'")
    n = 0
    for i in range(1, 61):
        deger = ad(i) if kip == "ekle" else None
        n += c.execute("UPDATE purchase_orders SET buyer = ? WHERE order_no = ?", (deger, f"E2E-SIP-{i:04d}")).rowcount
    c.commit()
    print(json.dumps({"kisi": 3 if kip == "ekle" else 0, "siparis": n}))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
