"""DETEKTÖR (AĞIR kademe, Tur 77 P2-D): tesis bazlı yetki. Bağlayıcı tanım: docs/tesis/SEMA-YETKI-TASARIMI.md satır
178-240 (kurallar) ve 260-271 (bu dosya). Yetki kodunu yazan ajandan bağımsız, tasarımdan yazıldı.

Gezgin firma detektöründen içe aktarılır (`_gez`, `_sizinti`, ESIK kalıbı): rotalar `app.routes`tan okunur, yeni uç
kendiliğinden girer, gezilemeyen uç (422/500, görünür kimlikte 404) kırmızıdır. JSON, xlsx, csv gövdesi + X-Basis taranır.

Tohum uydurmadır, müşteri adı yok. Görünmesi gerekmeyen her kayıt `GIZLI-T-<etiket>` işaretli ve 777777.77 tutarlıdır;
etiket: A02 (A firması tesis 02) · B01 (B firması tesis 01, A-01 ile AYNI KOD) · ATN (A firması atanmamış).
Senaryoda meşru görünen etiketin tutarı küçültülür (`_kucult`): tasarımın tohumunda A-02, B-01 ve atanmamış aynı tutarda
olduğundan, küçültülmezse ESIK meşru satırda ateşler ve A-02 tutarının toplama karışması görülemezdi.

Kimlikler firma gezgininin sorgu varyantlarıyla (`secim=siparis:3|4|1`, `tedarikci:3|2`) uyumlu: 3 ve 4 hep gizli kayıt."""
import ast
import io
import json
import sqlite3
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from app.services.kimlik import numara_anahtari
from tests.test_firma_yetki_detektor import (
    A, ALICI_ORTAK, B, EKIP_A_KISILERI, ONAY_A1, ONAY_A2, ONAYCI_ORTAK, YOK, _AraSonucu, _DegerSonucu, _anahtar, _firma_ver,
    _get_rotalari, _gez, _giris, _gizli_ekranlari_ac, _izleyici_ac, _kapsam_disi_turleri, _kimliksiz, _kisi_iznini_ac, _kural_ver,
    _sayfa_kesiti_farki, _sizinti, _yok_degeri, _yol_degerleri)

KOK = Path(__file__).resolve().parent.parent

T_A01, T_A02, T_B01, T_YENI = 501, 502, 503, 504
T_YOK = 999998                     # var olmayan tesis kimliği

SUP_A, SUP_ORTAK, SUP_A02, SUP_B01, SUP_ATN, SUP_S = 1, 2, 3, 4, 5, 6
URUN_A, URUN_ORTAK, URUN_A02, URUN_B01, URUN_ATN, URUN_S = 1, 2, 3, 4, 5, 6
PO_A01, PO_KARISIK, PO_A02, PO_B01, PO_ATN, PO_B01_ORTAK, PO_A02_ORTAK, PO_A01_ATN, PO_S = 1, 2, 3, 4, 5, 6, 7, 8, 9
PO_YENI = 20

A01_TOPLAM = 1520.0                # 1000 + 500 (karışığın A-01 kalemi) + 20 (A-01 + atanmamış siparişin A-01 kalemi)
KUCUK = 7.0                        # senaryoda meşru görünen işaretli kalemin küçültülmüş tutarı
GIZLI = 777777.77


def _ek(anahtar, deger):
    return json.dumps({anahtar: deger})


# Etiket → o etiketin kayıtları. Senaryo görünür etiket kümesini söyler; kalanı gezginde "gizli" (404 ya da var olmayanla aynı).
KAYIT = {
    "A01": {"siparis": [PO_A01, PO_KARISIK, PO_A01_ATN], "tedarikci": [SUP_A, SUP_ORTAK], "urun": [URUN_A, URUN_ORTAK],
            "talep": [1], "kalem": [1, 2, 9], "kategori": [1], "tesis": [T_A01], "kisi": list(EKIP_A_KISILERI),
            "teklif": [(A, "A-TALEP-1", URUN_A)]},
    "A02": {"siparis": [PO_A02, PO_A02_ORTAK], "tedarikci": [SUP_A02], "urun": [URUN_A02], "talep": [2], "kalem": [3, 4, 8],
            "kategori": [2], "tesis": [T_A02], "kisi": ["GIZLI-T-A02-ALICI", "GIZLI-T-A02-ONAYCI", "GIZLI-T-A02-TALEPCI"],
            "teklif": [(A, "GIZLI-T-A02-TALEP", URUN_A02)]},
    "B01": {"siparis": [PO_B01, PO_B01_ORTAK], "tedarikci": [SUP_B01], "urun": [URUN_B01], "talep": [3], "kalem": [5, 7],
            "kategori": [3], "tesis": [T_B01], "kisi": ["GIZLI-T-B01-ALICI", "GIZLI-T-B01-ONAYCI", "GIZLI-T-B01-TALEPCI"],
            "teklif": [(B, "GIZLI-T-B01-TALEP", URUN_B01)]},
    "ATN": {"siparis": [PO_ATN], "tedarikci": [SUP_ATN], "urun": [URUN_ATN], "talep": [4], "kalem": [6, 10], "kategori": [4],
            "tesis": [], "kisi": ["GIZLI-T-ATN-ALICI", "GIZLI-T-ATN-ONAYCI", "GIZLI-T-ATN-TALEPCI"],
            "teklif": [(A, "GIZLI-T-ATN-TALEP", URUN_ATN)]},
    "S": {"siparis": [PO_S], "tedarikci": [SUP_S], "urun": [URUN_S], "talep": [], "kalem": [11], "kategori": [],
          "tesis": [], "kisi": ["GIZLI-T-S-ALICI"], "teklif": []},
}
# Denetim B2: A-02 siparişine özgü dönem tarihi; görünen hiçbir yanıta (gün hesabı dahil) girmemeli
A02_TARIH = "2025-03-17"
A02_GUN = 20       # talep tarihi 2025-02-25 → A02_TARIH
GUN_ANAHTARLARI = {"talepten_gun", "talepten_siparise_gun", "bekleme_gun"}
BAGLI_TALEP = "A-TALEP-1"


def _talebe_bagla(c, *kalemler, talep=BAGLI_TALEP):
    """Kalemi talebe bağlar ya da (talep=None) bağı kaldırır: ham numara + anahtar birlikte (anahtar_tamamla ham numarasız
    anahtarı siler)."""
    c.executemany("UPDATE order_items SET req_no = ?, req_key = ? WHERE id = ?",
                  [(talep, numara_anahtari(talep) if talep else None, k) for k in kalemler])


ETIKET_METNI = {"A01": ["A01 / 01", "A-SIPARIS-", "UA-1"], "A02": ["A01 / 02", A02_TARIH], "B01": ["B02 / 01"], "ATN": [], "S": []}


def _seed_tesis(db_path):
    """Tasarım satır 262: A ve B'de aynı kod `01` + A'da `02`; karışık sipariş (A-01 + A-02), A-02 teklif/talep, cari."""
    def siparis(pid, no, firma, ted, tip, onay, alici, talepci, tid, durum, etiket=None):
        vade = f"GIZLI-T-{etiket}-VADE" if etiket else "30 GUN"
        odeme = f"GIZLI-T-{etiket}-ODEME" if etiket else "HAVALE"
        ek = _ek("po_serbest", f"GIZLI-T-{etiket}-EXTRA" if etiket else "a-po")
        return (pid, no, firma, ted, "2025-02-25", "2025-03-01", tip, vade, odeme, "TRY", 1.0, "SA", onay, alici, talepci, ek,
                tid, durum)

    def kalem(kid, po, urun, adet, fiyat, tutar, tid, etiket=None, anahtar="gizli_b_alan"):
        irs = f"GIZLI-T-{etiket}-IRS{kid}" if etiket else f"IRS-{kid}"
        ek = _ek(anahtar, f"GIZLI-T-{etiket}-EXTRA") if etiket else _ek("serbest", "a-deger")
        return (kid, po, urun, adet, "AD", fiyat, tutar, tutar, "Kısmen", "Hiç", 0, irs, "2025-03-15", ek, tid)

    onay_gizli = "1 - GIZLI-T-{e}-ONAYCI / 01.03.2025 10:00:00"
    onay_ortak = f"1 - {ONAYCI_ORTAK} / 01.04.2025 10:00:00 || 2 - GIZLI-T-{{e}}-ONAYCI / 02.04.2025 10:00:00"
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Firma A'), ({B}, 'B02', 'GIZLI-T-B01-FIRMA');
        INSERT INTO tesisler(id, company_id, tesis_kodu, tesis_anahtari, aciklama) VALUES
            ({T_A01}, {A}, '01', '01', 'Tesis A Bir'),
            ({T_A02}, {A}, '02', '02', 'GIZLI-T-A02-TESIS'),
            ({T_B01}, {B}, '01', '01', 'GIZLI-T-B01-TESIS');
        INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES
            ({SUP_A}, 'Tedarikci A', '1111', 'TA'), ({SUP_ORTAK}, 'Ortak Tedarikci', '2222', 'TO'),
            ({SUP_A02}, 'GIZLI-T-A02-TEDARIKCI', '9999999999', 'GIZLI-T-A02-KOD'),
            ({SUP_B01}, 'GIZLI-T-B01-TEDARIKCI', '44444', 'GIZLI-T-B01-KOD'),
            ({SUP_ATN}, 'GIZLI-T-ATN-TEDARIKCI', '55555', 'GIZLI-T-ATN-KOD');
        INSERT INTO product_categories(id, name) VALUES (1, 'Kategori A'), (2, 'GIZLI-T-A02-KATEGORI'),
            (3, 'GIZLI-T-B01-KATEGORI'), (4, 'GIZLI-T-ATN-KATEGORI');
        INSERT INTO products(id, code, name, category_id, unit, extra) VALUES
            ({URUN_A}, 'UA-1', 'Urun A', 1, 'AD', NULL), ({URUN_ORTAK}, 'OU-1', 'Ortak Urun', 1, 'AD', NULL),
            ({URUN_A02}, 'GIZLI-T-A02-UK', 'GIZLI-T-A02-URUN', 2, 'AD', '{{"p_serbest":"GIZLI-T-A02-EXTRA"}}'),
            ({URUN_B01}, 'GIZLI-T-B01-UK', 'GIZLI-T-B01-URUN', 3, 'AD', '{{"p_serbest":"GIZLI-T-B01-EXTRA"}}'),
            ({URUN_ATN}, 'GIZLI-T-ATN-UK', 'GIZLI-T-ATN-URUN', 4, 'AD', '{{"p_serbest":"GIZLI-T-ATN-EXTRA"}}');
        INSERT INTO field_registry(key, label, entity, source) VALUES
            ('serbest', 'Serbest Alan', 'order_items', 'serbest'),
            ('po_serbest', 'PO Serbest', 'purchase_orders', 'serbest'),
            ('p_serbest', 'Urun Serbest', 'products', 'serbest'),
            ('q', 'Teklif Serbest', 'quotes', 'serbest'),
            ('gizli_b_alan', 'GIZLI-T-A02-BASLIK', 'order_items', 'serbest'),
            ('gizli_t_b01', 'GIZLI-T-B01-BASLIK', 'order_items', 'serbest'),
            ('gizli_t_atn', 'GIZLI-T-ATN-BASLIK', 'order_items', 'serbest');
        INSERT INTO ledger_balances(supplier_id, company_id, cari_code, debt, credit, balance, currency,
            debt_tl, credit_tl, balance_tl, period) VALUES
            ({SUP_ORTAK}, {A}, 'GIZLI-T-CARI-A', {GIZLI}, 0, {GIZLI}, 'TRY', {GIZLI}, 0, {GIZLI}, 'latest'),
            ({SUP_A02}, {A}, 'GIZLI-T-CARI-A02', {GIZLI}, 0, {GIZLI}, 'TRY', {GIZLI}, 0, {GIZLI}, 'latest'),
            ({SUP_B01}, {B}, 'GIZLI-T-CARI-B', {GIZLI}, 0, {GIZLI}, 'TRY', {GIZLI}, 0, {GIZLI}, 'latest');
    """)
    c.executemany(
        "INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, order_type, "
        "payment_terms, payment_method, currency, exchange_rate, source, approval_info, buyer, requestor, extra, tesis_id, "
        "tesis_durumu) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [
            siparis(PO_A01, "A-SIPARIS-1", A, SUP_A, "PO001", ONAY_A1, ALICI_ORTAK, "Ali", T_A01, "tek"),
            siparis(PO_KARISIK, "A-SIPARIS-KARISIK", A, SUP_ORTAK, "PO001", ONAY_A2, "Uyd Alici A", "Ali", None, "karisik"),
            siparis(PO_A02, "GIZLI-T-A02-SIP", A, SUP_A02, "PO001", onay_gizli.format(e="A02"), "GIZLI-T-A02-ALICI",
                    "GIZLI-T-A02-TALEPCI", T_A02, "tek", "A02"),
            siparis(PO_B01, "GIZLI-T-B01-SIP", B, SUP_B01, "PO001", onay_gizli.format(e="B01"), "GIZLI-T-B01-ALICI",
                    "GIZLI-T-B01-TALEPCI", T_B01, "tek", "B01"),
            siparis(PO_ATN, "GIZLI-T-ATN-SIP", A, SUP_ATN, "PO001", onay_gizli.format(e="ATN"), "GIZLI-T-ATN-ALICI",
                    "GIZLI-T-ATN-TALEPCI", None, None, "ATN"),
            # Ortak tedarikçi + ortak ürün + ortak kişi: gizli tutar görünür kaydın TOPLAMINA karışırsa ESIK yakalar
            siparis(PO_B01_ORTAK, "GIZLI-T-B01-SIP2", B, SUP_ORTAK, "PO001", onay_ortak.format(e="B01"), ALICI_ORTAK,
                    "GIZLI-T-B01-TALEPCI", T_B01, "tek", "B01"),
            siparis(PO_A02_ORTAK, "GIZLI-T-A02-SIP2", A, SUP_ORTAK, "PO001", onay_ortak.format(e="A02"), ALICI_ORTAK,
                    "GIZLI-T-A02-TALEPCI", T_A02, "tek", "A02"),
            siparis(PO_A01_ATN, "A-SIPARIS-DOLU-BOS", A, SUP_A, "PO001", ONAY_A2, "Uyd Alici A", "Ali", None, "karisik"),
        ])
    c.executemany(
        "INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
        "delivery_status, invoice_status, received_qty, waybill_no, promised_date, extra, tesis_id) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [
            kalem(1, PO_A01, URUN_A, 10, 100, 1000, T_A01),
            kalem(2, PO_KARISIK, URUN_ORTAK, 5, 100, 500, T_A01),
            kalem(3, PO_KARISIK, URUN_A02, 1, GIZLI, GIZLI, T_A02, "A02"),
            kalem(4, PO_A02, URUN_A02, 1, GIZLI, GIZLI, T_A02, "A02"),
            kalem(5, PO_B01, URUN_B01, 1, GIZLI, GIZLI, T_B01, "B01", "gizli_t_b01"),
            kalem(6, PO_ATN, URUN_ATN, 1, GIZLI, GIZLI, None, "ATN", "gizli_t_atn"),
            kalem(7, PO_B01_ORTAK, URUN_ORTAK, 1, GIZLI, GIZLI, T_B01, "B01", "gizli_t_b01"),
            kalem(8, PO_A02_ORTAK, URUN_ORTAK, 1, GIZLI, GIZLI, T_A02, "A02"),
            kalem(9, PO_A01_ATN, URUN_A, 1, 20, 20, T_A01),
            kalem(10, PO_A01_ATN, URUN_ATN, 1, GIZLI, GIZLI, None, "ATN", "gizli_t_atn"),
        ])
    c.executemany(
        "INSERT INTO requisitions(id, req_no, company_id, product_id, quantity, unit, request_date, requestor, dept, req_type, "
        "notes, tesis_id, tesis_durumu, tesis_kaynak) VALUES(?,?,?,?,?,'AD','2025-02-25',?,?,'Normal',?,?,?,?)", [
            (1, "A-TALEP-1", A, URUN_A, 10, "Ali", "Uretim", "not a", T_A01, "tek", "dosya"),
            (2, "GIZLI-T-A02-TALEP", A, URUN_A02, 1, "GIZLI-T-A02-TALEPCI", "GIZLI-T-A02-BOLUM", "GIZLI-T-A02-NOT", T_A02, "tek",
             "dosya"),
            (3, "GIZLI-T-B01-TALEP", B, URUN_B01, 1, "GIZLI-T-B01-TALEPCI", "GIZLI-T-B01-BOLUM", "GIZLI-T-B01-NOT", T_B01, "tek",
             "dosya"),
            (4, "GIZLI-T-ATN-TALEP", A, URUN_ATN, 1, "GIZLI-T-ATN-TALEPCI", "GIZLI-T-ATN-BOLUM", "GIZLI-T-ATN-NOT", None, None,
             None),
        ])
    c.executemany(
        "INSERT INTO requisition_items(id, requisition_id, line_no, product_code, product_name, product_id, quantity, unit, "
        "tesis_id) VALUES(?,?,1,?,?,?,1,'AD',?)", [
            (1, 1, "UA-1", "Urun A", URUN_A, T_A01),
            (2, 2, "GIZLI-T-A02-UK", "GIZLI-T-A02-URUN", URUN_A02, T_A02),
            (3, 3, "GIZLI-T-B01-UK", "GIZLI-T-B01-URUN", URUN_B01, T_B01),
            (4, 4, "GIZLI-T-ATN-UK", "GIZLI-T-ATN-URUN", URUN_ATN, None),
        ])
    c.executemany(
        "INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency, "
        "quote_date, notes, extra, tesis_id, tesis_kaynak) VALUES(?,?,?,?,?,?,1,'AD','TRY','2025-02-20',?,?,?,?)", [
            ("A-RFQ", "A-TALEP-1", SUP_A, A, URUN_A, 100, "a", None, T_A01, "dosya"),
            ("A-RFQ", "A-TALEP-1", SUP_ORTAK, A, URUN_A, 110, "a", None, T_A01, "dosya"),
            ("A-RFQ-BAG", "A-TALEP-1", SUP_A, A, URUN_ORTAK, 90, "a", None, T_A01, "dosya"),
            ("GIZLI-T-A02-RFQ", "GIZLI-T-A02-TALEP", SUP_A02, A, URUN_A02, GIZLI, "GIZLI-T-A02-TEKLIF",
             _ek("q", "GIZLI-T-A02-EXTRA"), T_A02, "dosya"),
            ("GIZLI-T-A02-RFQ2", None, SUP_ORTAK, A, URUN_ORTAK, GIZLI, "GIZLI-T-A02-TEKLIF", None, T_A02, "dosya"),
            ("GIZLI-T-B01-RFQ", "GIZLI-T-B01-TALEP", SUP_B01, B, URUN_B01, GIZLI, "GIZLI-T-B01-TEKLIF",
             _ek("q", "GIZLI-T-B01-EXTRA"), T_B01, "dosya"),
            ("GIZLI-T-ATN-RFQ", "GIZLI-T-ATN-TALEP", SUP_ATN, A, URUN_ATN, GIZLI, "GIZLI-T-ATN-TEKLIF",
             _ek("q", "GIZLI-T-ATN-EXTRA"), None, None),
        ])
    # Denetim B2: A-01 talebinin bağlı siparişleri yalnız A-02'de (req_key); A-01 teklifi A-02 kalemine bağlı (teklif-sipariş)
    c.execute("UPDATE purchase_orders SET order_date = ? WHERE id = ?", (A02_TARIH, PO_A02))
    anahtar = numara_anahtari(BAGLI_TALEP)
    c.execute("UPDATE requisitions SET req_key = ? WHERE id = 1", (anahtar,))
    _talebe_bagla(c, 4)
    c.execute("UPDATE order_items SET internal_req_no = ?, internal_req_key = ? WHERE id = 8", (BAGLI_TALEP, anahtar))
    c.execute("UPDATE quotes SET internal_req_key = ? WHERE rfq_no = 'A-RFQ-BAG'", (anahtar,))
    c.execute("UPDATE settings SET value = 'acik' WHERE key = 'tesis_boyutu'")
    c.commit()
    c.close()


def _seed_s5(db_path):
    """Senaryo 5: A-01 tesisinde ama sütun kuralı dışında sipariş (yalnız sütun kuralı gizler)."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES(?, 'GIZLI-T-S-TEDARIKCI', '66666', 'GIZLI-T-S-KOD')",
              (SUP_S,))
    c.execute("INSERT INTO products(id, code, name, category_id, unit) VALUES(?, 'GIZLI-T-S-UK', 'GIZLI-T-S-URUN', 1, 'AD')",
              (URUN_S,))
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, order_type, "
              "currency, exchange_rate, source, buyer, tesis_id, tesis_durumu) VALUES(?, 'GIZLI-T-S-SIP', ?, ?, '2025-02-25', "
              "'2025-03-01', 'GIZLI-T-S-TIP', 'TRY', 1.0, 'SA', 'GIZLI-T-S-ALICI', ?, 'tek')", (PO_S, A, SUP_S, T_A01))
    c.execute("INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
              "delivery_status, invoice_status, received_qty, waybill_no, tesis_id) VALUES(11, ?, ?, 1, 'AD', ?, ?, ?, 'Hiç', 'Hiç', "
              "0, 'GIZLI-T-S-IRS', ?)", (PO_S, URUN_S, GIZLI, GIZLI, GIZLI, T_A01))
    c.commit()
    c.close()


def _kucult(db_path, etiket):
    """Senaryoda meşru görünen etiketin tutarını küçültür; ESIK yalnız GİZLİ kalan kayıtta ateşlesin."""
    kim = KAYIT[etiket]["kalem"]
    c = sqlite3.connect(db_path)
    c.execute(f"UPDATE order_items SET unit_price = ?, amount_excl_tax = ?, amount_incl_tax = ? "
              f"WHERE id IN ({','.join('?' * len(kim))})", [KUCUK, KUCUK, KUCUK, *kim])
    c.execute("UPDATE quotes SET price = ? WHERE notes = ?", (KUCUK, f"GIZLI-T-{etiket}-TEKLIF"))
    c.commit()
    c.close()


def _tesis_ver(admin, uid, tesisler=(), tesis_firmalari=(), tum_tesisler=False, beklenen=200):
    """Kullanıcının özel profilinin tesis kapsamı (firma, kural, ekran aynen). Yol ve tam gövde `_firma_ver` kalıbı; alanlar
    tasarım satır 239."""
    u = next(x for x in admin.get("/api/auth/users").json() if x["id"] == uid)
    p = admin.get(f"/api/auth/profiller/{u['profil']['id']}").json()
    r = admin.put(f"/api/auth/profiller/{p['id']}", json={
        "ad": p["ad"], "aciklama": p.get("aciklama"), "tum_firmalar": p["tum_firmalar"],
        "firmalar": [f["id"] for f in p["firmalar"]],
        "kurallar": [{"field": k["field"], "values": [v["value"] for v in k["values"]]} for k in p["kurallar"]],
        "ekranlar": list(p["ekranlar"]) + list(p["ozel_anahtarlar"]),
        "tum_tesisler": tum_tesisler, "tesisler": list(tesisler), "tesis_firmalari": list(tesis_firmalari)})
    if beklenen is not None:
        assert r.status_code == beklenen, r.text
    return r


# Tasarım satır 263: beş senaryo. Etiket kümesi görünmesi gerekeni, sayılar kesin sonucu söyler.
SENARYOLAR = {
    "s1": dict(firmalar=[A], tum=False, tesisler=[T_A01], tesis_firmalari=[], gorunur={"A01"},
               siparisler={PO_A01, PO_KARISIK, PO_A01_ATN}, kalemler={1, 2, 9}, toplam=A01_TOPLAM),
    "s2": dict(firmalar=[], tum=True, tesisler=[T_A01, T_B01], tesis_firmalari=[], gorunur={"A01", "B01"},
               siparisler={PO_A01, PO_KARISIK, PO_A01_ATN, PO_B01, PO_B01_ORTAK}, kalemler={1, 2, 9, 5, 7},
               toplam=A01_TOPLAM + 2 * KUCUK),
    "s3": dict(firmalar=[A], tum=False, tesisler=[T_A01], tesis_firmalari=[{"company_id": A, "tum": False, "atanmamis": True}],
               gorunur={"A01", "ATN"}, siparisler={PO_A01, PO_KARISIK, PO_A01_ATN, PO_ATN}, kalemler={1, 2, 9, 6, 10},
               toplam=A01_TOPLAM + 2 * KUCUK),
    "s4": dict(firmalar=[A], tum=False, tesisler=[], tesis_firmalari=[], gorunur=set(), siparisler=set(), kalemler=set(),
               toplam=None),
    "s5": dict(firmalar=[A], tum=False, tesisler=[T_A01], tesis_firmalari=[], gorunur={"A01"},
               siparisler={PO_A01, PO_KARISIK, PO_A01_ATN}, kalemler={1, 2, 9}, toplam=A01_TOPLAM,
               kurallar=[{"field": "evrak_tipi", "values": ["PO001"]}]),
    # Denetim B2: tüm firmalar + tek tesis. Firma kilidi açık (ana tablo sorgusu bütün firmaları okur), yalnız tesis korur
    "s6": dict(firmalar=[], tum=True, tesisler=[T_A01], tesis_firmalari=[], gorunur={"A01"},
               siparisler={PO_A01, PO_KARISIK, PO_A01_ATN}, kalemler={1, 2, 9}, toplam=A01_TOPLAM),
}


def _listeleri_kur(admin, izleyici):
    """Kişisel listeler: izleyicinin (görünür ürünlü, S4'te yok) ve yöneticinin (gizli ürünlü) listesi."""
    if izleyici is not None:
        r = izleyici.post("/api/listeler/", json={"ad": "Liste A", "tur": "urun", "kayit_ids": [URUN_A, URUN_A02]})
        assert r.status_code == 200, r.text
    r = admin.post("/api/listeler/", json={"ad": "GIZLI-T-A02-LISTE", "tur": "urun", "kayit_ids": [URUN_A02]})
    assert r.status_code == 200, r.text


@pytest.fixture
def kur(admin_client, db_path):
    """Senaryoyu kurar → (admin, izleyici). `on` tohumdan sonra, kullanıcıdan önce çalışır."""
    def _kur(ad, on=None):
        s = SENARYOLAR[ad]
        _seed_tesis(db_path)
        if ad == "s5":
            _seed_s5(db_path)
        for e in s["gorunur"] - {"A01"}:
            _kucult(db_path, e)
        if s["tum"] and "B01" not in s["gorunur"]:      # Denetim S3 (tasarım): firma adı tüm firmalar izniyle görünür, işaret sayılmaz
            _yaz_ad = sqlite3.connect(db_path)
            _yaz_ad.execute("UPDATE companies SET name = 'Firma B' WHERE id = ?", (B,))
            _yaz_ad.commit()
            _yaz_ad.close()
        if on:
            on(db_path)
        kul = f"izle_{ad}"
        uid = _izleyici_ac(admin_client, kul, s["firmalar"], tum=s["tum"])
        _gizli_ekranlari_ac(admin_client, uid)
        _kisi_iznini_ac(admin_client)
        if s.get("kurallar"):
            _kural_ver(admin_client, uid, s["kurallar"])
        _tesis_ver(admin_client, uid, s["tesisler"], s["tesis_firmalari"])
        from app.main import app
        izleyici = TestClient(app)
        _giris(izleyici, kul, "Gecici-1234", "Tesis-Izleyici-26")
        _listeleri_kur(admin_client, izleyici if "A01" in s["gorunur"] else None)
        return admin_client, izleyici
    return _kur


# ── Gezgin denetimi ──────────────────────────────────────────────────────────

_YOL_ALANI = (("order_id", "siparis"), ("supplier_id", "tedarikci"), ("product_id", "urun"), ("req_id", "talep"),
              ("item_id", "kalem"), ("category_id", "kategori"), ("tesis_id", "tesis"))


def _yol(gorunur, s5=False, firma_acik=False):
    """Yol parametresi → (görünür değerler, gizli değerler), senaryonun etiket kümesinden."""
    tumu = [e for e in KAYIT if e != "S" or s5]
    acik, kapali = [e for e in tumu if e in gorunur], [e for e in tumu if e not in gorunur]

    def yol(ad):
        if ad == "company_id":
            # Denetim S3 (tasarım): tüm firmalar izninde firma kaydı görünür; içeriği yine işaret taramasından geçer
            return ([A, B], []) if "B01" in gorunur or firma_acik else ([A], [B])
        if ad == "key":
            return ([_anahtar(*k) for e in acik for k in KAYIT[e]["teklif"]],
                    [_anahtar(*k) for e in kapali for k in KAYIT[e]["teklif"]])
        if ad == "kisi_id":
            from app.services.ekip.kisi import kisi_kimligi
            return ([kisi_kimligi(x) for e in acik for x in KAYIT[e]["kisi"]],
                    [kisi_kimligi(x) for e in kapali for x in KAYIT[e]["kisi"]])
        if ad == "liste_id":
            return ([1], [2]) if "A01" in gorunur else ([], [1])
        for sonek, alan in _YOL_ALANI:
            if ad.endswith(sonek):
                return [x for e in acik for x in KAYIT[e][alan]], [x for e in kapali for x in KAYIT[e][alan]]
        return _yol_degerleri(ad)
    return yol


def _isaretler(gorunur, s5=False):
    bulgu = ["GIZLI-T-CARI", "GIZLI-B", "777777"]
    for e in KAYIT:
        if e in gorunur or (e == "S" and not s5):
            continue
        if e != "A01":
            bulgu.append(f"GIZLI-T-{e}")
        bulgu += ETIKET_METNI[e]
    return bulgu


def _gizli_tesis_kimlikleri(gorunur):
    return {t for e, k in KAYIT.items() if e not in gorunur for t in k["tesis"]}


def _tesis_kimligi_sizdi(x, gizli):
    """JSON içinde `tesis_id` anahtarıyla gizli tesis kimliği (etiket olmadan da sızıntıdır)."""
    if isinstance(x, dict):
        return any((k == "tesis_id" and v in gizli) or _tesis_kimligi_sizdi(v, gizli) for k, v in x.items())
    if isinstance(x, list):
        return any(_tesis_kimligi_sizdi(v, gizli) for v in x)
    return False


def _gizli_gun_sizdi(x):
    """Gizli tarih metin olarak yazılmasa da gün hesabından sızar: A-TALEP-1 → A-02 siparişi = A02_GUN (görünen sipariş 4 gün)."""
    if isinstance(x, dict):
        return any((k in GUN_ANAHTARLARI and v == A02_GUN) or _gizli_gun_sizdi(v) for k, v in x.items())
    if isinstance(x, list):
        return any(_gizli_gun_sizdi(v) for v in x)
    return False


def _ozetle(satirlar, en_cok=15):
    return f"{len(satirlar)} kayıt: " + "; ".join(satirlar[:en_cok])


def _gez_denetle(izleyici, yol, isaretler, gizli_tesis):
    """`_detektor_gez_ve_denetle` kuralları + gizli tesis kimliği + JSON ve Excel ayrı sayaç. Sonuç (çağrı, json, excel)."""
    sizinti, gezilemeyen, gizli_detay, sayfa_kayan = [], [], [], []
    cagri, json_sayi, excel_sayi = 0, 0, 0
    for path, yol_adlari, url, q, r, gizli_mi, val in _gez(izleyici, yol):
        cagri += 1
        ct = r.headers.get("content-type", "")
        excel_sayi += r.status_code == 200 and "spreadsheetml" in ct
        json_sayi += r.status_code == 200 and "json" in ct
        if q.get("sayfa") == 2 and q.get("sayfa_boyu") == 1 and r.status_code == 200:
            r1 = izleyici.get(url, params={**q, "sayfa": 1, "sayfa_boyu": 2})
            fark = _sayfa_kesiti_farki(r1.json(), r.json()) if r1.status_code == 200 else f"1. sayfa {r1.status_code}"
            if fark:
                sayfa_kayan.append(f"{url} {q}: {fark}")
        if r.status_code in (422, 500) or (r.status_code == 404 and not gizli_mi and path != "/api/import/template/{data_type}"):
            gezilemeyen.append(f"{url} {q} -> {r.status_code}")
            continue
        if path == "/api/ara" and r.status_code == 200:
            r_den = _AraSonucu(r)
        elif path.endswith("/degerler") and r.status_code == 200:
            r_den = _DegerSonucu(r)
        else:
            r_den = r
        bulgu = _sizinti(r_den, isaretler)
        if bulgu:
            sizinti.append(f"{url} {q} -> {r.status_code}: {bulgu}")
        if "json" in ct and r.status_code == 200 and _tesis_kimligi_sizdi(r_den.json(), gizli_tesis):
            sizinti.append(f"{url} {q}: gizli tesis kimliği")
        if "json" in ct and r.status_code == 200 and _gizli_gun_sizdi(r_den.json()):
            sizinti.append(f"{url} {q}: gizli siparişin günü")
        if gizli_mi and r.status_code != 404:
            yok_url = path
            for ad in yol_adlari:
                yok_url = yok_url.replace("{" + ad + "}", str(_yok_degeri(ad)))
            yok = izleyici.get(yok_url, params=q)
            ayni = (yok.status_code == r.status_code
                    and _kimliksiz(yok, str(_yok_degeri(yol_adlari[0]))) == _kimliksiz(r, str(val)))
            if not ayni:
                gizli_detay.append(f"{url} -> {r.status_code} (var olmayan kimlikle aynı yanıt değil)")
    assert not gezilemeyen, "detektör gezemedi, " + _ozetle(gezilemeyen)
    assert not sizinti, "TESİS DIŞI VERİ SIZDI, " + _ozetle(sizinti)
    assert not gizli_detay, "gizli kaydın varlığı sızıyor, " + _ozetle(gizli_detay)
    assert not sayfa_kayan, "sayfa kesiti kapsamı değiştiriyor, " + _ozetle(sayfa_kayan)
    return cagri, json_sayi, excel_sayi


@pytest.mark.parametrize("ad", list(SENARYOLAR))
def test_detektor_senaryo_hicbir_uc_tesis_disi_veri_sizdirmaz(kur, ad):
    """Satır 263 + 261: beş senaryoda her GET ucu (rotalar app.routes). Excel ve JSON sayacı boş geçişi yakalar."""
    _, izleyici = kur(ad)
    s = SENARYOLAR[ad]
    s5 = ad == "s5"
    cagri, json_sayi, excel_sayi = _gez_denetle(izleyici, _yol(s["gorunur"], s5, firma_acik=s["tum"]), _isaretler(s["gorunur"], s5),
                                                _gizli_tesis_kimlikleri(s["gorunur"]))
    assert cagri >= 100 and json_sayi >= 50
    assert excel_sayi >= 10, f"Excel taraması boş geçti: {excel_sayi}"


def test_detektor_kor_degil_yonetici_isaretleri_bulur(admin_client, db_path):
    """Detektörün kendisi: aynı gezgin yöneticiyle işaretleri BULMALI, Excel'de de. Bulamıyorsa tohum bozuk, detektör kör."""
    _seed_tesis(db_path)
    _listeleri_kur(admin_client, None)
    aranan = ["GIZLI-T-A02", "GIZLI-T-B01", "GIZLI-T-ATN", "GIZLI-T-CARI", "777777", "9999999999", "A01 / 02", "B02 / 01"]
    bulunan, excel = set(), set()
    for _p, _y, _u, _q, r, _b, _v in _gez(admin_client, _yol({"A01", "A02", "B01", "ATN"})):
        if r.status_code != 200:
            continue
        for m in _sizinti(r, aranan):
            bulunan.add(m)
            if "spreadsheetml" in r.headers.get("content-type", ""):
                excel.add(m)
    for m in aranan:
        assert m in bulunan, (m, bulunan)
    assert {"GIZLI-T-A02", "GIZLI-T-B01", "GIZLI-T-ATN"} <= excel, excel
    assert any(m.startswith("B tutarı") for m in bulunan)


# ── Tohum ve yönetici (kapsam gerektirmez, bugün de yeşil) ───────────────────

def test_tohum_iki_firmada_ayni_kod_ve_karisik_siparis(admin_client, db_path):
    _seed_tesis(db_path)
    c = sqlite3.connect(db_path)
    try:
        kodlar = sorted(c.execute("SELECT company_id, tesis_kodu FROM tesisler").fetchall())
        assert kodlar == [(A, "01"), (A, "02"), (B, "01")]
        karisik = {r[0] for r in c.execute("SELECT tesis_id FROM order_items WHERE order_id = ?", (PO_KARISIK,))}
        assert karisik == {T_A01, T_A02}
        assert c.execute("SELECT tesis_id, tesis_durumu FROM purchase_orders WHERE id = ?",
                         (PO_KARISIK,)).fetchone() == (None, "karisik")
        assert not c.execute("SELECT 1 FROM companies WHERE name NOT IN ('Firma A', 'GIZLI-T-B01-FIRMA')").fetchone()
    finally:
        c.close()


def _harcama(istemci, **q):
    r = istemci.get("/api/analytics/kpis", params=q)
    assert r.status_code == 200, r.text
    return r.json()["total_spend"]


@pytest.mark.parametrize("firma, tesisler, atanmamis_var", [(A, [T_A01, T_A02], True), (B, [T_B01], False)])
def test_yonetici_toplam_tutarlilik_tesisler_ve_atanmamis_firma_toplami(admin_client, db_path, firma, tesisler, atanmamis_var):
    """Satır 268: Σ görünür tesis + atanmamış = firma toplamı (yönetici)."""
    _seed_tesis(db_path)
    firma_toplam = _harcama(admin_client, company_id=firma)
    parca = [_harcama(admin_client, company_id=firma, f=f"tesis:{t}") for t in tesisler]
    atanmamis = _harcama(admin_client, company_id=firma, f="tesis:")
    if atanmamis_var:
        assert atanmamis == pytest.approx(2 * GIZLI)
    else:
        assert atanmamis is None, "atanmamış kalemi olmayan firmada boş kova veri yok der, 0 göstermez"
    assert all(p for p in parca)
    assert sum(parca) + (atanmamis or 0) == pytest.approx(firma_toplam)


def test_yonetici_karisik_siparisi_tam_gorur_kismi_biti_yok(admin_client, db_path):
    _seed_tesis(db_path)
    j = admin_client.get(f"/api/orders/{PO_KARISIK}").json()
    assert [i["id"] for i in j["items"]] == [2, 3]
    assert sum(i["amount_excl_tax"] for i in j["items"]) == pytest.approx(500 + GIZLI)
    assert not any(v is True for _y, v in _kismi_alanlari(j))


def test_tum_tesisler_acik_kullanici_tesis_kisiti_gormez(admin_client, db_path):
    """Satır 181: tum_tesisler=1 → kısıtsız, firma izni belirler (A firması tüm kayıtlar)."""
    _, c = _kullanici(admin_client, db_path, "izle_tum", [A], tum_tesisler=True)
    assert _siparisler(c) == {PO_A01, PO_KARISIK, PO_A02, PO_ATN, PO_A02_ORTAK, PO_A01_ATN}


# ── Kesin görünür küme ───────────────────────────────────────────────────────

def _siparisler(c):
    r = c.get("/api/orders/", params={"page_size": 100})
    assert r.status_code == 200, r.text
    return {x["id"] for x in r.json()["data"]}


def _kalemler(c):
    r = c.get("/api/orders/items", params={"page_size": 100})
    assert r.status_code == 200, r.text
    return {x["item_id"] for x in r.json()["data"]}


@pytest.mark.parametrize("ad", list(SENARYOLAR))
def test_senaryo_gorunen_kume_ve_toplam_kesin(kur, ad):
    """Boş yanıt da sızıntısızdır; bu test fazla süzmeyi de yakalar. S4: toplam None (veri yok), 0 değil."""
    _, c = kur(ad)
    s = SENARYOLAR[ad]
    assert _siparisler(c) == s["siparisler"]
    assert _kalemler(c) == s["kalemler"]
    toplam = _harcama(c)
    assert toplam == (pytest.approx(s["toplam"]) if s["toplam"] is not None else None)


def test_gorunum_k_yuklemi_kalem_ve_siparis(admin_client, db_path):
    """Satır 193-200 doğrudan: K yüklemi kalem ve sipariş görünümünde. Kasıtlı kırmızının en dar kanıtı."""
    from app.database import gecici_kapsam, get_db
    _seed_tesis(db_path)

    def kume(tk):
        with gecici_kapsam(None, tesis=tk):
            c = get_db()
            try:
                return ({r[0] for r in c.execute("SELECT id FROM order_items")},
                        {r[0] for r in c.execute("SELECT id FROM purchase_orders")})
            finally:
                c.close()
    assert kume(_tesis_kapsami({T_A01})) == ({1, 2, 9}, {PO_A01, PO_KARISIK, PO_A01_ATN})
    assert kume(_tesis_kapsami(set(), {A})) == ({6, 10}, {PO_ATN, PO_A01_ATN})
    assert kume(_tesis_kapsami(set())) == (set(), set())
    assert len(kume(None)[0]) == 10


# ── Aynı kodlu iki firma ─────────────────────────────────────────────────────

def test_ayni_kod_a01_kullanicisi_b01_verisini_gormez(kur):
    """Satır 265: {A-01} kullanıcısı B-01'in hiçbir verisini görmez; f=tesis:<B-01> 403; liste ve değer ucu yalnız A-01."""
    _, c = kur("s1")
    r = c.get("/api/analytics/kpis", params={"f": f"tesis:{T_B01}"})
    assert r.status_code == 403, r.text
    assert _sizinti(r, _isaretler({"A01"})) == []
    g = c.get("/api/analytics/tesisler").json()
    assert [t["tesis_id"] for t in g["tesisler"]] == [T_A01]
    d = c.get("/api/filters/values", params={"field": "tesis"})
    assert d.status_code == 200 and "A01 / 01" in d.text
    assert "B02 / 01" not in d.text and "A01 / 02" not in d.text


def test_cuplak_kod_kimlik_gibi_okunmaz(kur):
    """Satır 237: `01` tamsayı gibi okunup başka firmaya gitmez (kanonik değil: 400 ya da 403, veri yok)."""
    _, c = kur("s1")
    r = c.get("/api/analytics/kpis", params={"f": "tesis:01"})
    assert r.status_code in (400, 403), r.text
    assert _sizinti(r, _isaretler({"A01"})) == []


def test_ayni_kod_grup_satirlari_birlesmez_etiket_firma_kodu_tasir(kur):
    """Satır 265: {A-01, B-01} iki `01` ayrı satır, her etiket firma kodlu; toplamlar ayrı."""
    _, c = kur("s2")
    j = c.get("/api/analytics/breakdown", params={"dim": "tesis"}).json()
    satir = [s for s in j["rows"] if s["kind"] == "deger"]
    assert {int(s["key"]) for s in satir} == {T_A01, T_B01}
    etiket = sorted(s["label"] for s in satir)
    assert etiket[0].startswith("A01 / 01") and etiket[1].startswith("B02 / 01")
    lst = c.get("/api/analytics/tesisler").json()["tesisler"]
    assert {t["tesis_id"]: t["tesis"].split(" - ")[0] for t in lst} == {T_A01: "A01 / 01", T_B01: "B02 / 01"}
    assert _harcama(c, f=f"tesis:{T_A01}") == pytest.approx(A01_TOPLAM)
    assert _harcama(c, f=f"tesis:{T_B01}") == pytest.approx(2 * KUCUK)


def _excel_hucreleri(icerik):
    wb = openpyxl.load_workbook(io.BytesIO(icerik))
    return [str(v) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for v in row if v is not None]


def test_ayni_kod_excel_iki_satir_cuplak_kod_etiketi_yok(kur):
    """Satır 265, Excel: Keşfet Excel'i tesis boyutuyla."""
    _, c = kur("s2")
    r = c.get("/api/export/kesfet.xlsx", params={"dim": "tesis"})
    assert r.status_code == 200, r.text
    hucre = _excel_hucreleri(r.content)
    assert sum(h.startswith("A01 / 01") for h in hucre) == 1, hucre
    assert sum(h.startswith("B02 / 01") for h in hucre) == 1, hucre
    assert "01" not in hucre
    assert _sizinti(r, _isaretler({"A01", "B01"})) == []


def test_ayni_kod_rapor_motoru_iki_satir(kur):
    """Satır 265, rapor. Rapor motorunun tesis grubu: aynı kod iki firmada iki satır, çıplak kod yok."""
    _, c = kur("s2")
    tanim = json.dumps({"taban": "kalem", "gruplar": ["tesis"], "olculer": ["harcama"]})
    r = c.get("/api/raporlar/calistir", params={"tanim": tanim})
    assert r.status_code == 200, r.text
    assert "A01 / 01" in r.text and "B02 / 01" in r.text
    assert _sizinti(r, _isaretler({"A01", "B01"})) == []
    e = c.get("/api/raporlar/excel", params={"tanim": tanim})
    hucre = _excel_hucreleri(e.content)
    assert any(h.startswith("A01 / 01") for h in hucre) and any(h.startswith("B02 / 01") for h in hucre)
    assert "01" not in hucre


def test_rapor_motoru_tesis_tabani_ve_suzgec_ozeti(kur):
    """Tesis tabanı: aynı kod iki firmada iki satır, dayanak kalem ve sipariş sayar, süzgeç özeti etiket taşır."""
    _, c = kur("s2")
    assert "tesis" in {b["key"] for b in c.get("/api/raporlar/katalog").json()["tabanlar"]}
    r = c.get("/api/raporlar/calistir", params={"tanim": json.dumps({"taban": "tesis", "olculer": ["harcama"]})})
    assert r.status_code == 200, r.text
    assert "A01 / 01" in r.text and "B02 / 01" in r.text
    j = r.json()
    assert j["dayanak"]["kalem"] > 0 and j["dayanak"]["siparis"] > 0
    assert _sizinti(r, _isaretler({"A01", "B01"})) == []
    s = c.get("/api/raporlar/calistir", params={"tanim": json.dumps(
        {"taban": "tesis", "olculer": ["harcama"], "suzgec": {"f": [f"tesis:{T_A01}"]}})})
    assert s.status_code == 200, s.text
    assert "A01 / 01" in str(s.json()["dayanak"]["suzgec"]) and "B02 / 01" not in s.text


def test_ayni_kod_acik_siparis_kirilimi_iki_satir(kur):
    """Satır 249 + 265. Açık sipariş tesis kırılımı P5: kırılım yokken beklenen başarısızlık, varken gerçek sınama."""
    _, c = kur("s2")
    r = c.get("/api/acik-siparisler/kirilim", params={"kirilim": "tesis"})
    if r.status_code != 200:
        pytest.xfail(f"P5 henüz yok, açık sipariş tesis kırılımı: {r.status_code}")
    adlar = [str(s.get("ad")) for s in r.json()["satirlar"]]
    assert any(a.startswith("A01 / 01") for a in adlar) and any(a.startswith("B02 / 01") for a in adlar), adlar
    assert _sizinti(r, _isaretler({"A01", "B01"})) == []


# ── 403 ve 404 ───────────────────────────────────────────────────────────────

def test_f_tesis_gorunmeyen_403_var_olmayanla_birebir(kur):
    """Satır 236: görünmeyen ve var olmayan kimlik aynı 403 (varlık sızmaz); çok değerde her değer denetlenir."""
    _, c = kur("s1")
    yok = c.get("/api/analytics/kpis", params={"f": f"tesis:{T_YOK}"})
    assert yok.status_code == 403, yok.text
    assert "Bu tesisin verisini görme yetkiniz yok" in yok.text
    for deger in (f"tesis:{T_A02}", f"tesis:{T_B01}", f"tesis:{T_A01}|{T_A02}", f"tesis:{T_A01}|{T_B01}"):
        r = c.get("/api/analytics/kpis", params={"f": deger})
        assert (r.status_code, r.content) == (403, yok.content), deger
    assert _harcama(c, f=f"tesis:{T_A01}") == pytest.approx(A01_TOPLAM)


def test_f_tesis_gorunmeyen_her_ucta_403(kur):
    """Satır 242: süzgeç `_auth` içinde, her uç parametresiz alır. Rotalar app.routes: yeni uç kendiliğinden."""
    _, c = kur("s1")
    yol, isaretler, acik = _yol({"A01"}), _isaretler({"A01"}), []
    for path, yol_adlari, _sorgu in _get_rotalari():
        # /api/surum: kimliksiz sürüm ucu (94-B), veri taşımaz; firma detektörü KAPISIZ_SERBEST ile aynı
        if path.startswith("/api/auth/") or path == "/api/surum":
            continue
        url = path
        for ad in yol_adlari:
            a_vals, b_vals = yol(ad)
            url = url.replace("{" + ad + "}", str((a_vals or b_vals)[0]))
        r = c.get(url, params={"f": f"tesis:{T_B01}"})
        if r.status_code != 403:
            acik.append(f"{url} -> {r.status_code}")
        elif _sizinti(r, isaretler):
            acik.append(f"{url} 403 ama gövdede tesis dışı veri")
    assert not acik, "f=tesis:<B-01> açık ret vermeyen uç, " + _ozetle(acik)


_GIZLI_DETAYLAR = [
    (f"/api/orders/{PO_A02}", "/api/orders/{}"), (f"/api/orders/{PO_A02}/process", "/api/orders/{}/process"),
    (f"/api/orders/{PO_A02}/onay-akisi", "/api/orders/{}/onay-akisi"),
    (f"/api/orders/{PO_A02}/teklif-karsilastirma", "/api/orders/{}/teklif-karsilastirma"),
    (f"/api/export/teklif-karsilastirma/{PO_A02}.xlsx", "/api/export/teklif-karsilastirma/{}.xlsx"),
    (f"/api/suppliers/{SUP_A02}", "/api/suppliers/{}"), (f"/api/analytics/product/{URUN_A02}", "/api/analytics/product/{}"),
    (f"/api/icgoru/siparis/{PO_A02}", "/api/icgoru/siparis/{}"), ("/api/icgoru/kalem/3", "/api/icgoru/kalem/{}"),
    (f"/api/icgoru/urun/{URUN_A02}", "/api/icgoru/urun/{}"), (f"/api/icgoru/tedarikci/{SUP_A02}", "/api/icgoru/tedarikci/{}"),
    ("/api/talepler/2", "/api/talepler/{}"),
]


@pytest.mark.parametrize("url, kalip", _GIZLI_DETAYLAR)
def test_a02_kaydi_404_var_olmayanla_birebir(kur, url, kalip):
    """Satır 266 + 238: A-02 kimliği ve siparişi 404, var olmayan kimlikle birebir yanıt."""
    _, c = kur("s1")
    r, yok = c.get(url), c.get(kalip.format(YOK))
    assert (r.status_code, r.content) == (404, yok.content), url


# ── Karışık sipariş ──────────────────────────────────────────────────────────

def _kismi_alanlari(govde, yol="$"):
    """Anahtarında `kismi` geçen her alan (ad tasarımda verilmedi, geçici varsayım): (yol, değer)."""
    bulgu = []
    if isinstance(govde, dict):
        for k, v in govde.items():
            if "kismi" in k.lower():
                bulgu.append((f"{yol}.{k}", v))
            bulgu += _kismi_alanlari(v, f"{yol}.{k}")
    elif isinstance(govde, list):
        for i, v in enumerate(govde):
            bulgu += _kismi_alanlari(v, f"{yol}[{i}]")
    return bulgu


def test_karisik_detay_yalniz_a01_kalemi_ortak_baslik_gorunur(kur):
    """Satır 212-220, 267: başlık ortak; kalem ve tutar yalnız A-01; `tesis_durumu` karışık, `tesis_id` boş."""
    _, c = kur("s1")
    r = c.get(f"/api/orders/{PO_KARISIK}")
    assert r.status_code == 200, r.text
    j = r.json()
    assert [i["id"] for i in j["items"]] == [2]
    assert {i["tesis_id"] for i in j["items"]} == {T_A01}
    assert sum(i["amount_excl_tax"] for i in j["items"]) == 500
    o = j["order"]
    assert o["order_no"] == "A-SIPARIS-KARISIK" and o["supplier_name"] == "Ortak Tedarikci"
    assert o["order_type"] == "PO001" and o["approval_date"] == "2025-03-01" and o["approval_info"]
    assert o["tesis_durumu"] == "karisik" and o["tesis_id"] is None
    assert _sizinti(r, _isaretler({"A01"})) == []
    assert not _tesis_kimligi_sizdi(j, {T_A02})


def test_karisik_liste_satiri_toplami_ve_kalem_sayisi_yalniz_a01(kur):
    """Satır 217-218: toplam = görünen kalem; A-02'nin kalem sayısı hiçbir yanıtta yok."""
    _, c = kur("s1")
    r = c.get("/api/orders/", params={"page_size": 100})
    assert r.status_code == 200, r.text
    satir = next(x for x in r.json()["data"] if x["id"] == PO_KARISIK)
    assert satir["item_count"] == 1
    assert satir["total_excl_tax"] == 500
    assert _sizinti(r, _isaretler({"A01"})) == []


def test_karisik_kismi_biti_yalniz_bit(kur):
    """Satır 219: bit var; adet ve tutar yok. Tek tesisli siparişte bit yok. Bit ayrı sayı/metin taşımaz."""
    _, c = kur("s1")
    j = c.get(f"/api/orders/{PO_KARISIK}").json()
    kismi = _kismi_alanlari(j)
    assert any(v is True for _y, v in kismi), f"kısmi biti yok: {kismi}"
    assert all(isinstance(v, bool) for _y, v in kismi), kismi
    assert not any(v is True for _y, v in _kismi_alanlari(c.get(f"/api/orders/{PO_A01}").json()))


def test_karisik_kismi_biti_liste_satirinda(kur):
    """Satır 222: bit ekrandaki sipariş kimlikleri için, listede de."""
    _, c = kur("s1")
    rows = {x["id"]: x for x in c.get("/api/orders/", params={"page_size": 100}).json()["data"]}
    assert any(v is True for _y, v in _kismi_alanlari(rows[PO_KARISIK]))
    assert all(isinstance(v, bool) for x in rows.values() for _y, v in _kismi_alanlari(x))
    assert not any(v is True for _y, v in _kismi_alanlari(rows[PO_A01]))


@pytest.mark.parametrize("url", [
    f"/api/orders/{PO_KARISIK}/process", f"/api/orders/{PO_KARISIK}/onay-akisi", f"/api/orders/{PO_KARISIK}/teklif-karsilastirma",
    f"/api/orders/{PO_KARISIK}/tedarikci-gecmisi", f"/api/icgoru/siparis/{PO_KARISIK}", "/api/orders/export/csv",
    f"/api/export/teklif-karsilastirma/{PO_KARISIK}.xlsx", f"/api/suppliers/{SUP_ORTAK}",
    f"/api/analytics/product/{URUN_ORTAK}"])
def test_karisik_yan_uclar_a02_tasimaz(kur, url):
    """Satır 218 + 224-233: A-02 adı, kodu, tutarı, ortak tedarikçi ve ortak ürün toplamına karışması, JSON + Excel + csv."""
    _, c = kur("s1")
    r = c.get(url)
    assert r.status_code == 200, r.text
    assert _sizinti(r, _isaretler({"A01"})) == []


def test_ortak_tedarikci_ve_urun_toplami_yalniz_a01(kur):
    _, c = kur("s1")
    lst = c.get("/api/suppliers/", params={"page_size": 1000}).json()
    assert {s["id"] for s in lst["data"]} == {SUP_A, SUP_ORTAK}
    assert next(s for s in lst["data"] if s["id"] == SUP_ORTAK)["total_spend"] == 500
    p = c.get(f"/api/analytics/product/{URUN_ORTAK}").json()
    assert sum(y["total_spend"] for y in p["spend_by_year"]) == 500


# ── Teklif, talep, cari ──────────────────────────────────────────────────────

def _teklif_talep_tesissiz(db_path):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE quotes SET tesis_id = NULL, tesis_kaynak = NULL")
    c.execute("UPDATE requisitions SET tesis_id = NULL, tesis_durumu = NULL, tesis_kaynak = NULL")
    c.execute("UPDATE requisition_items SET tesis_id = NULL")
    c.commit()
    c.close()


def test_a02_ve_atanmamis_teklif_talep_gorunmez(kur):
    """Satır 201-202 + karar: {A-01} kullanıcısı A-02 ve atanmamış teklif/talebi görmez, kendi kaydını görür."""
    _, c = kur("s1")
    for url in ("/api/quotes/comparisons", "/api/talepler/"):
        r = c.get(url)
        assert r.status_code == 200, r.text
        assert _sizinti(r, _isaretler({"A01"})) == [], url
        assert "A-TALEP-1" in r.text, url


def test_hic_tesisli_teklif_talep_yoksa_kapsam_disi_yok_denmez(kur):
    """Satır 208 + karar: firmada tesisli teklif/talep hiç yoksa "yetkiniz kapsamıyor" denir, "kayıt yok" ya da 0 denmez."""
    _, c = kur("s1", on=_teklif_talep_tesissiz)
    for url, tur in (("/api/quotes/comparisons", "teklif"), ("/api/talepler/", "talep")):
        r = c.get(url)
        assert r.status_code == 200, r.text
        assert tur in _kapsam_disi_turleri(r.json()), (url, r.text[:300])
        assert "kapsamıyor" in r.text, url
        assert _sizinti(r, _isaretler({"A01"})) == [], url
        assert not r.json().get("data") and not r.json().get("total")


def test_profilde_atanmamis_acilinca_teklif_talep_gorunur(kur):
    """Karar: atanmamış teklif ve talep, profilde atanmamış açıksa görünür ve kapsam dışı notu düşer."""
    _, c = kur("s3", on=_teklif_talep_tesissiz)
    for url, tur in (("/api/quotes/comparisons", "teklif"), ("/api/talepler/", "talep")):
        r = c.get(url)
        assert r.status_code == 200, r.text
        assert "GIZLI-T-ATN-TALEP" in r.text, url
        assert tur not in _kapsam_disi_turleri(r.json()), url


def test_cari_tesis_kisitinda_kapsam_disi_sifir_degil(kur):
    """Satır 203 + 208: tesis kısıtlı kullanıcıda cari hep kapsam dışı; 0 denmez."""
    _, c = kur("s1")
    r = c.get(f"/api/suppliers/{SUP_ORTAK}")
    assert r.status_code == 200, r.text
    assert "cari" in _kapsam_disi_turleri(r.json()), r.text[:300]
    assert _sizinti(r, _isaretler({"A01"})) == []


# ── Etkin kapsam kuralları ───────────────────────────────────────────────────

def _kullanici(admin, db_path, ad, firmalar, tum=False, **tesis):
    _seed_tesis(db_path)
    uid = _izleyici_ac(admin, ad, firmalar, tum=tum)
    _tesis_ver(admin, uid, **tesis)
    from app.main import app
    c = TestClient(app)
    _giris(c, ad, "Gecici-1234", "Tesis-Izleyici-26")
    return uid, c


def _yeni_tesis_kalemi(db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO tesisler(id, company_id, tesis_kodu, tesis_anahtari) VALUES(?, ?, '03', '03')", (T_YENI, A))
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, order_type, currency, exchange_rate, "
              "tesis_id, tesis_durumu) VALUES(?, 'YENI-SIP', ?, ?, '2025-05-01', 'PO001', 'TRY', 1.0, ?, 'tek')",
              (PO_YENI, A, SUP_A, T_YENI))
    c.execute("INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, tesis_id) "
              "VALUES(20, ?, ?, 1, 'AD', 5, 5, ?)", (PO_YENI, URUN_A, T_YENI))
    c.commit()
    c.close()


def test_satiri_olmayan_firma_hicbir_sey_gostermez(admin_client, db_path):
    """Satır 184: A + B yetkili, yalnız A-01 seçili; B'de hiçbir şey (fail-closed)."""
    _, c = _kullanici(admin_client, db_path, "izle_fc", [A, B], tesisler=[T_A01])
    assert _siparisler(c) == {PO_A01, PO_KARISIK, PO_A01_ATN}
    assert c.get("/api/analytics/kpis", params={"f": f"tesis:{T_B01}"}).status_code == 403
    assert _harcama(c, company_id=B) is None


def test_varsayilan_kisitta_atanmamis_kapali_ve_yeni_tesis_gelmez(admin_client, db_path):
    """Satır 188 + 182: `tum` olmayan kısıtta atanmamış kapalı, sonradan gelen tesis kendiliğinden girmez."""
    _, c = _kullanici(admin_client, db_path, "izle_var", [A], tesisler=[T_A01])
    assert PO_ATN not in _siparisler(c)
    _yeni_tesis_kalemi(db_path)
    assert PO_YENI not in _siparisler(c)
    assert c.get("/api/analytics/kpis", params={"f": f"tesis:{T_YENI}"}).status_code == 403


def test_firma_tum_satiri_yeni_tesisi_ve_atanmamisi_kapsar(admin_client, db_path):
    """Satır 182-183: `tum=1` firmanın bütün tesisleri (yeni tesis kendiliğinden) + atanmamışı; profil değişmeden."""
    _, c = _kullanici(admin_client, db_path, "izle_ft", [A],
                      tesis_firmalari=[{"company_id": A, "tum": True, "atanmamis": False}])
    assert {PO_A02, PO_ATN} <= _siparisler(c)
    _yeni_tesis_kalemi(db_path)
    assert PO_YENI in _siparisler(c)
    assert PO_B01 not in _siparisler(c)


def test_firma_cikarilinca_tesis_satiri_etkisiz_kapsam_genislemez(admin_client, db_path):
    """Satır 185: firma çıkarılınca tesis satırı etkisiz; `ids` izinli firmalarla kesişir."""
    uid, c = _kullanici(admin_client, db_path, "izle_fc2", [A, B], tesisler=[T_A01, T_B01])
    assert PO_B01 in _siparisler(c)
    _firma_ver(admin_client, uid, [A])
    assert _siparisler(c) == {PO_A01, PO_KARISIK, PO_A01_ATN}
    assert c.get("/api/analytics/kpis", params={"f": f"tesis:{T_B01}"}).status_code == 403
    assert c.get("/api/analytics/kpis", params={"company_id": B}).status_code == 403


# ── Profil API ───────────────────────────────────────────────────────────────

def _kimlikler(liste):
    return sorted(x["id"] if isinstance(x, dict) else x for x in liste)


def _profil_govdesi(**ek):
    return {"ad": "Tesis Profili", "aciklama": None, "tum_firmalar": False, "firmalar": [A], "kurallar": [], "ekranlar": [], **ek}


def test_profil_post_varsayilan_tum_tesisler_put_korur(admin_client, db_path):
    """Satır 239: POST'ta yoksa tum_tesisler=1; PUT'ta yoksa mevcut değer korunur (kapsam kendiliğinden genişlemez)."""
    _seed_tesis(db_path)
    r = admin_client.post("/api/auth/profiller", json=_profil_govdesi())
    assert r.status_code == 200, r.text
    assert r.json().get("tum_tesisler") is True, r.text[:300]
    pid = r.json()["id"]
    r = admin_client.put(f"/api/auth/profiller/{pid}", json=_profil_govdesi(
        tum_tesisler=False, tesisler=[T_A01], tesis_firmalari=[{"company_id": A, "tum": False, "atanmamis": True}]))
    assert r.status_code == 200, r.text
    r = admin_client.put(f"/api/auth/profiller/{pid}", json=_profil_govdesi())
    assert r.status_code == 200, r.text
    j = admin_client.get(f"/api/auth/profiller/{pid}").json()
    assert j["tum_tesisler"] is False and _kimlikler(j["tesisler"]) == [T_A01]
    assert [(x["company_id"], bool(x["atanmamis"])) for x in j["tesis_firmalari"]] == [(A, True)]
    c = sqlite3.connect(db_path)
    try:
        assert c.execute("SELECT tum_tesisler FROM access_profiles WHERE id = ?", (pid,)).fetchone() == (0,)
        assert c.execute("SELECT tesis_id FROM access_profile_tesisler WHERE profile_id = ?", (pid,)).fetchall() == [(T_A01,)]
        assert c.execute("SELECT company_id, tum, atanmamis FROM access_profile_tesis_firmalari WHERE profile_id = ?",
                         (pid,)).fetchall() == [(A, 0, 1)]
    finally:
        c.close()


def test_profil_firmasi_profilde_olmayan_tesis_400(admin_client, db_path):
    """Satır 185."""
    _seed_tesis(db_path)
    r = admin_client.post("/api/auth/profiller", json=_profil_govdesi(tum_tesisler=False, tesisler=[T_B01]))
    assert r.status_code == 400, r.text
    pid = admin_client.post("/api/auth/profiller", json=_profil_govdesi()).json()["id"]
    r = admin_client.put(f"/api/auth/profiller/{pid}", json=_profil_govdesi(tum_tesisler=False, tesisler=[T_B01]))
    assert r.status_code == 400, r.text


def test_profil_onizleme_tesisi_sayar(admin_client, db_path):
    """Satır 233: kapsam önizlemesi kalem/sipariş sayısına tesis."""
    _seed_tesis(db_path)
    r = admin_client.post("/api/auth/profiller/kapsam-onizleme", json={
        "tum_firmalar": False, "firmalar": [A], "kurallar": [], "tum_tesisler": False, "tesisler": [T_A01], "tesis_firmalari": []})
    assert r.status_code == 200, r.text
    assert r.json()["siparis_sayisi"] == 3


# ── Düşük düzey arayüz ───────────────────────────────────────────────────────

def _tesis_kapsami(ids, atanmamis=()):
    """Tasarım satır 180: `TesisKapsami(ids, atanmamis_firmalar)`. Modülü tasarımda verilmedi, geçici varsayım: dört adaydan biri."""
    import importlib
    for m in ("app.database", "app.yetki_profili", "app.auth", "app.services.tesis"):
        sinif = getattr(importlib.import_module(m), "TesisKapsami", None)
        if sinif is not None:
            return sinif(frozenset(ids), frozenset(atanmamis))
    raise LookupError("TesisKapsami yok: yetki çekirdeği (P2) bu dalda değil")


def test_aktif_tesis_gecici_kapsamla_gelir_ve_geri_doner(client):
    from app.database import aktif_tesis, gecici_kapsam
    tk = _tesis_kapsami({T_A01})
    assert aktif_tesis() is None
    with gecici_kapsam(None, tesis=tk):
        assert aktif_tesis() == tk
        with gecici_kapsam(None, tesis=None):
            assert aktif_tesis() is None
        assert aktif_tesis() == tk
    assert aktif_tesis() is None


def test_siparis_kisitli_tesis_kisitinda_dogru(client):
    """Satır 227."""
    from app.database import gecici_kapsam, siparis_kisitli
    with gecici_kapsam(None, tesis=_tesis_kapsami({T_A01})):
        assert siparis_kisitli() is True
    with gecici_kapsam(None, tesis=None):
        assert siparis_kisitli() is False


def test_po_filter_ikinci_kilit_ham_baglantida(admin_client, db_path):
    """Satır 232: gölge görünüm olmayan bağlantıda da po_filter tesisi uygular; `kalem` verilince kalem biçimi."""
    from app.database import gecici_kapsam
    from app.filters import po_filter
    _seed_tesis(db_path)
    ham = sqlite3.connect(db_path)
    try:
        with gecici_kapsam(None, tesis=_tesis_kapsami({T_A01})):
            sql, p = po_filter()
            assert ham.execute(f"SELECT COUNT(*) FROM purchase_orders po WHERE 1=1 {sql}", p).fetchone() == (3,)
            sql, p = po_filter(kalem="oi")
            assert ham.execute("SELECT COUNT(*) FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                               f"WHERE 1=1 {sql}", p).fetchone() == (3,)
        sql, p = po_filter(izinli=None)
        assert ham.execute(f"SELECT COUNT(*) FROM purchase_orders po WHERE 1=1 {sql}", p).fetchone() == (8,)
    finally:
        ham.close()


# ── Yapısal ──────────────────────────────────────────────────────────────────

def _py_dosyalari():
    return sorted((KOK / "app").rglob("*.py"))


def _tesissiz_cagrilar(kaynak, ad="<metin>"):
    """`gecici_kapsam(...)` çağrısı `tesis=` anahtarını AÇIKÇA taşımıyorsa bulgu; `**kw` geçerli sayılmaz."""
    bulgu = []
    for n in ast.walk(ast.parse(kaynak)):
        if isinstance(n, ast.Call):
            f = n.func
            isim = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
            if isim == "gecici_kapsam" and not any(k.arg == "tesis" for k in n.keywords):
                bulgu.append(f"{ad}:{n.lineno}")
    return bulgu


def test_yapisal_ast_denetimi_kendini_sinar():
    assert _tesissiz_cagrilar("gecici_kapsam(None, ())") == ["<metin>:1"]
    assert _tesissiz_cagrilar("D.gecici_kapsam(None, **k)") == ["<metin>:1"]
    assert _tesissiz_cagrilar("gecici_kapsam(None, tesis=None)") == []
    assert _tesissiz_cagrilar("with gecici_kapsam(a, tesis=t):\n    pass") == []


def test_yapisal_her_gecici_kapsam_tesis_tasir():
    """Satır 229 + 269: her çağrı `tesis=` taşır (AST); unutan çağrı kapsamı sessizce devralmasın."""
    cagri = [b for p in _py_dosyalari() for b in _tesissiz_cagrilar(p.read_text(encoding="utf-8"), p.relative_to(KOK).as_posix())]
    assert cagri == [], "tesis= taşımayan gecici_kapsam: " + ", ".join(cagri)


# `main.order_items` gölge görünümü atlar: tesis yüklemine tabi olmayan tek okuma yolu. Yeni dosya = KAPI'nın gözden geçirmesi.
MAIN_ORDER_ITEMS_DOSYALARI = {"app/database.py", "app/routers/quotes.py", "app/routers/talepler.py",
                              "app/services/importer.py",  # karar 2026-11-04: yalnız yönetici içe aktarımı, tesis kaybı ölçümü, sayı döner
                              "app/services/ekip/hesap.py", "app/services/haric_tutma.py", "app/services/tesis.py"}


def test_yapisal_main_order_items_okuyan_dosya_listesi_sabit():
    """Satır 269."""
    var = {p.relative_to(KOK).as_posix() for p in _py_dosyalari() if "main.order_items" in p.read_text(encoding="utf-8")}
    assert var == MAIN_ORDER_ITEMS_DOSYALARI, f"yeni: {var - MAIN_ORDER_ITEMS_DOSYALARI} eksik: {MAIN_ORDER_ITEMS_DOSYALARI - var}"


# ── Denetim paketi: talep dönüşümü tesis kısıtında yalnız VAR/YOK (tohum: A-TALEP-1 yalnız A-02 siparişine bağlı) ──────

YETKI_DISI_DURUM = "siparise_dondu_yetki_disi"


def _talep_satiri(c, no="A-TALEP-1"):
    r = c.get("/api/talepler/")
    assert r.status_code == 200, r.text
    return next(x for x in r.json()["data"] if x["talep_no"] == no)


def _talep_detayi(c, talep=1):
    r = c.get(f"/api/talepler/{talep}")
    assert r.status_code == 200, r.text
    return r


def _yalniz_bit(r):
    d = r.json()
    assert d["yetki_disi"]["deger"] == YETKI_DISI_DURUM and d["ozet"]["yetki_disi_siparis"] is True
    assert d["ozet"]["talepten_siparise_gun"] is None and d["ozet"]["talepten_siparise_tarih"] is None, d["ozet"]
    assert A02_TARIH not in r.text


@pytest.mark.parametrize("ad", ["s1", "s6"])
def test_talep_detay_gizli_siparis_yalniz_bit_tarih_gun_yok(kur, ad):
    _, c = kur(ad)
    _yalniz_bit(_talep_detayi(c))


@pytest.mark.parametrize("ad", ["s1", "s6"])
def test_talep_liste_gizli_siparis_yetki_disi_der_tarih_gun_yok(kur, ad):
    _, c = kur(ad)
    s = _talep_satiri(c)
    assert s["durum"] == YETKI_DISI_DURUM and s["siparis_sayisi"] == 0 and s["siparis_no"] is None
    assert s["ilk_siparis_tarihi"] is None and s["bekleme_gun"] is None, s


def test_talep_sutun_kurali_ve_tesis_birlikte_tarih_gun_yok(kur):
    """Sütun kuralının gizlediği sipariş A-01'de olsa da tesis kısıtında gün verilmez; 49-Z yalnız sütun kuralında kalır."""
    def bagla(db):
        c = sqlite3.connect(db)
        _talebe_bagla(c, 4, talep=None)
        _talebe_bagla(c, 11)
        c.commit()
        c.close()
    _, c = kur("s5", on=bagla)
    _yalniz_bit(_talep_detayi(c))
    s = _talep_satiri(c)
    assert s["durum"] == YETKI_DISI_DURUM and s["ilk_siparis_tarihi"] is None and s["bekleme_gun"] is None


def test_talep_gorunen_ve_gizli_siparis_gun_gorunenden(kur):
    def bagla(db):
        c = sqlite3.connect(db)
        _talebe_bagla(c, 1)
        c.commit()
        c.close()
    _, c = kur("s1", on=bagla)
    r = _talep_detayi(c)
    d = r.json()
    assert d["ozet"]["yetki_disi_siparis"] is True and d["ozet"]["siparis"] == 1
    assert d["ozet"]["talepten_siparise_tarih"] == "onay_tarihi" and d["ozet"]["talepten_siparise_gun"] == 4, d["ozet"]
    assert A02_TARIH not in r.text
    s = _talep_satiri(c)
    assert s["durum"] == "siparise_dondu" and s["ilk_siparis_tarihi"] == "2025-03-01" and s["bekleme_gun"] == 4, s


def test_talep_karisik_sipariste_gizli_kalem_liste_ve_detay_ayni_der(kur):
    """Sipariş başlığı görünür, talebe bağlı kalem A-02'de: liste ve detay ikisi de "yetki dışı" (Bekliyor denmez)."""
    def bagla(db):
        c = sqlite3.connect(db)
        _talebe_bagla(c, 4, talep=None)
        _talebe_bagla(c, 3)
        c.commit()
        c.close()
    _, c = kur("s1", on=bagla)
    assert _talep_satiri(c)["durum"] == YETKI_DISI_DURUM
    d = _talep_detayi(c).json()
    assert d["ozet"]["yetki_disi_siparis"] is True and d["ozet"]["siparis"] == 0, d["ozet"]


def test_talep_tesis_kisiti_yokken_liste_ve_detay_tarih_verir(kur):
    """Kısıtsız okuyucuda dönüş normal: gizli yok, gün sipariş tarihinden (tohum körlüğü sınaması)."""
    admin, _ = kur("s1")
    d = _talep_detayi(admin).json()
    assert d["yetki_disi"] is None and d["ozet"]["talepten_siparise_gun"] == A02_GUN, d["ozet"]
    s = _talep_satiri(admin)
    assert s["durum"] == "siparise_dondu" and s["ilk_siparis_tarihi"] == A02_TARIH


def test_ekip_donustu_tesis_kisitinda_yalniz_gorunen_siparisle(kur, db_path):
    """Dönüşüm yüzdesi: başka tesisin siparişi görünen talebi "dönüştü" saymaz; görünen sipariş sayar; kısıtsız sayar."""
    from app.database import TesisKapsami, gecici_kapsam, get_db
    from app.services.ekip.hesap import Kapsam, _talepler
    kur("s1")

    def donustu(tesis):
        with gecici_kapsam([A], tesis=tesis):
            conn = get_db()
            try:
                return _talepler(conn, Kapsam(conn, None, None))[1]["donustu"]
            finally:
                conn.close()

    sadece_a01 = TesisKapsami(frozenset({T_A01}), frozenset())
    assert donustu(None) == 1
    assert donustu(sadece_a01) == 0
    c = sqlite3.connect(db_path)
    _talebe_bagla(c, 1)
    c.commit()
    c.close()
    assert donustu(sadece_a01) == 1
