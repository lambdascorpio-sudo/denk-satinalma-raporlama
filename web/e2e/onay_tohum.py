"""Tur 31-D e2e tohumu (UYDURMA): bir ortak e2e siparişine Onay Bilgileri zinciri yazar / geri alır.
Ortak e2e tohumu (sunucu_e2e.py) DEĞİŞMEZ — yalnız onay-akisi.e2e.ts içinde kullanılır, test sonunda alan eski değerine
(ortak tohumda boş) döner. E2E-SIP-0001 (ortak tohumda sipariş tarihi YOK → 1. kademe süresi veri yok): kademe 1 =
dönem + 1 gün, kademe 2 = dönem + 3 gün (2,0 gün, en uzun), kademe 3 = dönem + 4 gün, kademe 4 boş ad + 2100 yer tutucu
(bekliyor). E2E-SIP-0002 dokunulmaz (onay bilgisi boş → nötr durum).
Kullanım: python onay_tohum.py <db_yolu> ekle|sil → JSON {dolu, bos}
"""
import json
import sqlite3
import sys
from datetime import date, timedelta

DOLU, BOS = "E2E-SIP-0001", "E2E-SIP-0002"


def _z(d: date) -> str:
    return d.strftime("%d.%m.%Y") + " 10:00:00"


def main(db, kip):
    c = sqlite3.connect(db)
    c.row_factory = sqlite3.Row
    r = c.execute("SELECT id, donem_tarihi FROM purchase_orders WHERE order_no = ?", (DOLU,)).fetchone()
    b = c.execute("SELECT id, approval_info FROM purchase_orders WHERE order_no = ?", (BOS,)).fetchone()
    metin = None
    if kip == "ekle":
        d = date.fromisoformat(r["donem_tarihi"][:10])
        metin = (f"1 - E2E ONAYCI BIR / {_z(d + timedelta(days=1))} || 2 - E2E ONAYCI IKI / {_z(d + timedelta(days=3))}"
                 f" || 3 - E2E ONAYCI UC / {_z(d + timedelta(days=4))} || 4 -  / 01.01.2100 00:00:00")
    c.execute("UPDATE purchase_orders SET approval_info = ? WHERE id = ?", (metin, r["id"]))
    c.commit()
    print(json.dumps({"dolu": r["id"], "bos": b["id"], "bos_metin": b["approval_info"]}))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
