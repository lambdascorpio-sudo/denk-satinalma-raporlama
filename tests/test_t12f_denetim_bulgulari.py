"""Tur 12 T12F — DENETIM-T12 bulguları (yüzey: içe aktarma motoru). Tüm veri UYDURMADIR.

B1: dar sütunlu teklif birleştirmesi, dosyada EŞLENMEMİŞ alanları (miktar/birim/tarih/not/serbest alan) eski satırdan
    korur (aynı fiyat+para → grup içi sıra (sayılar eşitse) → tek satırlı grup). Eşleşmeyen satır sayaçta görünür.
B2: aynı dosyada bir VKN birden çok farklı tedarikçi adıyla gelirse o VKN ile doldurma yapılmaz; bu yüklemede
    doldurulan VKN başka adlı satırı o tedarikçiye bağlamaz.
M5: tek satırlı grupta fiyat değişse de eski satırın alanları taşınır.
Ş3: grup açıldıktan sonra satır yazımı hata verirse eski grup silinmez.
"""
import io
import json
import sqlite3

import openpyxl

from app.services import importer
from app.services.sources.base import Okuma

TH = ["Talep No", "Firma", "Tedarikci", "Malzeme", "Fiyat", "Para", "Miktar", "Birim", "Tarih", "Not"]
TM = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "price": 4, "currency": 5,
      "quantity": 6, "unit": 7, "quote_date": 8, "notes": 9}
TH_DAR = TH[:6]
TM_DAR = {k: v for k, v in TM.items() if v < 6}
A = [["UF-1", "Z01", "Uyd Ted A", "Uyd Vida", 10.0, "USD", 5, "AD", "2026-01-02", "a1"],
     ["UF-1", "Z01", "Uyd Ted A", "Uyd Vida", 12.0, "USD", 6, "KG", "2026-01-03", "a2"],
     ["UF-1", "Z01", "Uyd Ted A", "Uyd Vida", 15.5, "USD", 7, "LT", "2026-01-04", "a3"]]
B = [["UF-1", "Z01", "Uyd Ted B", "Uyd Vida", 11.0, "USD", 4, "AD", "2026-01-05", "b1"]]


def _xlsx(h, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(h)
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _yukle(c, rows, h=TH, m=TM, dt="quotes"):
    r = c.post("/api/import/apply", files={"file": ("u.xlsx", _xlsx(h, rows), "application/octet-stream")},
               data={"mapping_json": json.dumps(m), "data_type": dt, "mode": "merge", "dry_run": "false"})
    assert r.status_code == 200, r.text[:400]
    j = r.json()
    assert j["errors"] == [], j["errors"]
    return j


def _q(db, sql, *a):
    c = sqlite3.connect(db)
    try:
        return c.execute(sql, a).fetchall()
    finally:
        c.close()


def _tek(db, ted="Uyd Ted A"):
    return _q(db, "SELECT q.price, q.quantity, q.unit, q.quote_date, q.notes FROM quotes q "
                  "JOIN suppliers s ON s.id=q.supplier_id WHERE s.name=? ORDER BY q.price", ted)


def _sayac(j):
    return (j["inserted"], j["updated"], j["skipped"], j["quotes_alan_korunamadi"])


# ─── B1 ─────────────────────────────────────────────────────────────────────────────────────────

def test_b1_dar_sutunlu_birlestirme_eslenmemis_alanlari_korur(admin_client, db_path):
    _yukle(admin_client, A + B)
    once = _tek(db_path) + _tek(db_path, "Uyd Ted B")
    j = _yukle(admin_client, [r[:6] for r in A + B], h=TH_DAR, m=TM_DAR)
    assert _tek(db_path) + _tek(db_path, "Uyd Ted B") == once        # eski kod: miktar/birim/tarih/not None
    assert _sayac(j) == (0, 0, 4, 0)


def test_b1_fiyat_degisince_grup_ici_sira_ile_korunur(admin_client, db_path):
    _yukle(admin_client, A)
    yeni = [A[0][:6], A[1][:4] + [13.0, "USD"], A[2][:6]]           # 12 → 13; satır sayısı eşit
    j = _yukle(admin_client, yeni, h=TH_DAR, m=TM_DAR)
    assert _tek(db_path) == [(10.0, 5.0, "AD", "2026-01-02", "a1"), (13.0, 6.0, "KG", "2026-01-03", "a2"),
                             (15.5, 7.0, "LT", "2026-01-04", "a3")]
    assert _sayac(j) == (0, 1, 2, 0)


def test_b1_sira_degisse_de_ayni_fiyat_once_eslesir(admin_client, db_path):
    _yukle(admin_client, A)
    yeni = [A[2][:4] + [20.0, "USD"], A[0][:6], A[1][:6]]           # 15,5 → 20 ve dosya sırası farklı
    _yukle(admin_client, yeni, h=TH_DAR, m=TM_DAR)
    assert _tek(db_path) == [(10.0, 5.0, "AD", "2026-01-02", "a1"), (12.0, 6.0, "KG", "2026-01-03", "a2"),
                             (20.0, 7.0, "LT", "2026-01-04", "a3")]


def test_b1_eslesme_kurulamayan_satir_bos_kalir_ve_sayilir(admin_client, db_path):
    _yukle(admin_client, A)
    yeni = [A[0][:6], A[1][:4] + [13.0, "USD"]]                      # 3 → 2 satır, 13 hiçbir eskiyle eşleşmez
    j = _yukle(admin_client, yeni, h=TH_DAR, m=TM_DAR)
    assert _tek(db_path) == [(10.0, 5.0, "AD", "2026-01-02", "a1"), (13.0, None, None, None, None)]
    assert _sayac(j) == (0, 1, 1, 1)


def test_b1_eslenmis_ama_bos_alan_bos_yazilir(admin_client, db_path):
    _yukle(admin_client, A[:1])
    j = _yukle(admin_client, [A[0][:9] + [None]])                    # not sütunu eşlenmiş, hücre boş → boş (kasıtlı)
    assert _tek(db_path) == [(10.0, 5.0, "AD", "2026-01-02", None)]
    assert j["quotes_alan_korunamadi"] == 0


def test_b1_tam_eslemede_sayac_sifir(admin_client, db_path):
    # T30A: teklif kuru da korunan (eşleme) alanıdır — "tam eşleme" Kur sütununu da içerir
    # Veri girişi denetimi B1 (2026-10-04): teklif ticari şartları da korunan alandır — tam eşleme onları da içerir
    h = TH + ["Kur", "Yükleme Tipi", "Ödeme Koşulu", "Teslim Günü", "Teklif Son Tarihi"]
    m = dict(TM, exchange_rate=10, yukleme_tipi=11, odeme_kosulu=12, teslim_gunu=13, gecerlilik_tarihi=14)
    rows = [r + [40.0, "Nakliye Dahil", "30 GÜN", 7, "2026-02-01"] for r in A]
    _yukle(admin_client, rows, h=h, m=m)
    j = _yukle(admin_client, rows[:1] + [rows[1][:4] + [13.0] + rows[1][5:]], h=h, m=m)
    assert j["quotes_alan_korunamadi"] == 0                          # eşlenmemiş alan yok → kaybolan yok


def test_b1_fazla_odenen_dar_birlestirmede_degismez(admin_client, db_path):
    h = ["Siparis No", "Firma Kodu", "Tedarikci", "Malzeme", "Miktar", "Birim Fiyat", "Tutar", "Para", "Kur",
         "Dahili Sipariş No", "Onay Tarihi"]
    m = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "quantity": 4, "unit_price": 5,
         "amount_excl_tax": 6, "currency": 7, "exchange_rate": 8, "internal_req_no": 9, "approval_date": 10}
    _yukle(admin_client, [["P-1", "Z01", "Uyd Ted B", "Uyd Vida", 4, 11.0, 44.0, "USD", 30.0, "UF-1", "05.01.2026"]],
           h=h, m=m, dt="orders")
    _yukle(admin_client, A + B)
    s0 = admin_client.get("/api/quotes/summary").json()
    k0 = admin_client.get("/api/quotes/comparisons").json()["data"]
    _yukle(admin_client, [r[:6] for r in A + B], h=TH_DAR, m=TM_DAR)
    assert admin_client.get("/api/quotes/summary").json() == s0
    assert admin_client.get("/api/quotes/comparisons").json()["data"] == k0
    assert s0["overpaid_by_currency"]


# ─── M5: tek satırlı grup ────────────────────────────────────────────────────────────────────────

def test_m5_tek_satirli_grupta_fiyat_degisse_de_alan_ve_serbest_alan_tasinir(admin_client, db_path):
    h = TH + ["Kampanya"]
    _yukle(admin_client, [A[0] + ["KMP-1"]], h=h)                    # eşlenmeyen sütun serbest alana yazılır
    yeni = [A[0][:4] + [20.0, "USD"], A[0][:4] + [30.0, "USD"]]      # 1 eski → 2 yeni, ikisi de farklı fiyat
    j = _yukle(admin_client, yeni, h=TH_DAR, m=TM_DAR)
    r = _q(db_path, "SELECT price, quantity, notes, extra FROM quotes ORDER BY price")
    assert r[0][:3] == (20.0, 5.0, "a1") and json.loads(r[0][3]) == {"kampanya": "KMP-1"}
    assert r[1] == (30.0, None, None, None)
    assert j["quotes_alan_korunamadi"] == 1


# ─── Ş3: satır hatası grup açıldıktan sonra ──────────────────────────────────────────────────────

class _Bellek:
    """En küçük kaynak: satırlar bellekte (xlsx eşsiz vekil karakter taşımaz; SQLite bağlaması hata verir)."""

    def __init__(self, h, rows):
        self.h, self.rows = h, rows

    def oku(self, params):
        return Okuma(list(self.h), iter([list(r) for r in self.rows]))


def test_s3_satir_hatasi_grubu_silmez(admin_client, db_path):
    _yukle(admin_client, A[:1])
    once = _tek(db_path)
    bozuk = A[0][:9] + ["x\ud800"]                                   # notes INSERT anında UnicodeEncodeError
    j = importer.apply_mapping(_Bellek(TH, [bozuk]), "quotes", TM, mode="merge")
    assert len(j["errors"]) == 1
    assert _tek(db_path) == once                                     # eski kod: grup silinmiş, satır yazılmamış


def test_s3_ilk_satir_hatasinda_sonraki_satir_grubu_yeniler(admin_client, db_path):
    _yukle(admin_client, A)
    bozuk = A[0][:9] + ["x\ud800"]
    j = importer.apply_mapping(_Bellek(TH, [bozuk, A[1], A[2]]), "quotes", TM, mode="merge")
    assert len(j["errors"]) == 1
    assert [r[0] for r in _tek(db_path)] == [12.0, 15.5]             # grup ikinci satırla yenilendi
    assert (j["quote_groups_replaced"], j["quotes_deleted"], j["quotes_inserted"]) == (1, 3, 2)


# ─── B2: VKN doldurma kimlik eşleşmesini beslemez ────────────────────────────────────────────────
# T17C (K5, KAPI emri Tur 17 — "VKN HER ZAMAN önce"): B2'nin "aynı VKN iki adla → iki ayrı tedarikçi, VKN yazılmaz" kuralı
# KALKTI (demoda 13 fazla VKN'siz tedarikçi açıyordu). Yeni kural: aynı VKN = aynı tedarikçi; ön tarama VKN'yi, adları
# eşleşen mevcut VKN'siz kayıtlardan en çok satırla eşleşene (eşitse en küçük kimlik) verir — B2'nin kararlılık ilkesi
# (satır sırası sonucu değiştirmez) korunur. Eski beklentiler: {"S-1": 1, "S-2": 2}, VKN'ler boş, çatışma ≥ 1.

SH = ["Siparis", "Firma", "Ted", "VKN", "Urun", "Miktar", "Tutar"]
SM = {"order_no": 0, "company_code": 1, "supplier_name": 2, "supplier_vkn": 3, "product_name": 4, "quantity": 5,
      "amount_excl_tax": 6}


def test_b2_ayni_vkn_iki_ad_tek_tedarikci(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript("INSERT INTO suppliers(id, name, vkn) VALUES (1, 'Uyd Ted A', NULL), (2, 'Uyd Ted B', NULL);")
    c.commit()
    c.close()
    j = _yukle(admin_client, [["S-1", "Z01", "Uyd Ted A", "5005000000", "U", 1, 10.0],
                              ["S-2", "Z01", "Uyd Ted B", "5005000000", "U", 1, 10.0]], h=SH, m=SM, dt="orders")
    assert dict(_q(db_path, "SELECT order_no, supplier_id FROM purchase_orders")) == {"S-1": 1, "S-2": 1}
    assert _q(db_path, "SELECT id, vkn FROM suppliers ORDER BY id") == [(1, "5005000000"), (2, None)]
    assert j["tedarikci_doldurulan"] == 1 and j["tedarikci_catisma"] == 0


def test_b2_sira_tersine_donse_de_ayni_sonuc(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript("INSERT INTO suppliers(id, name, vkn) VALUES (1, 'Uyd Ted A', NULL), (2, 'Uyd Ted B', NULL);")
    c.commit()
    c.close()
    _yukle(admin_client, [["S-2", "Z01", "Uyd Ted B", "5005000000", "U", 1, 10.0],
                          ["S-1", "Z01", "Uyd Ted A", "5005000000", "U", 1, 10.0]], h=SH, m=SM, dt="orders")
    assert dict(_q(db_path, "SELECT order_no, supplier_id FROM purchase_orders")) == {"S-1": 1, "S-2": 1}
    assert _q(db_path, "SELECT id, vkn FROM suppliers ORDER BY id") == [(1, "5005000000"), (2, None)]


def test_b2_yeni_yazim_ayni_vkn_mevcut_kayda_baglanir(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript("INSERT INTO suppliers(id, name, vkn) VALUES (1, 'Uyd Ted A', NULL);")
    c.commit()
    c.close()
    j = _yukle(admin_client, [["S-1", "Z01", "Uyd Yeni", "5005000000", "U", 1, 10.0],      # DB'de yok ama VKN aynı
                              ["S-2", "Z01", "Uyd Ted A", "5005000000", "U", 1, 10.0]], h=SH, m=SM, dt="orders")
    sid = dict(_q(db_path, "SELECT order_no, supplier_id FROM purchase_orders"))
    assert sid == {"S-1": 1, "S-2": 1}
    assert _q(db_path, "SELECT id, name, vkn FROM suppliers") == [(1, "Uyd Ted A", "5005000000")]
    assert j["tedarikci_catisma"] == 0


def test_b2_tek_adli_vkn_doldurulur_mevcut_vkn_eslesmesi_degismez(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript("INSERT INTO suppliers(id, name, vkn) VALUES (1, 'Uyd Ted A', NULL), (2, 'Uyd Ted C', '7007000000');")
    c.commit()
    c.close()
    j = _yukle(admin_client, [["S-1", "Z01", "Uyd Ted A", "5005000000", "U", 1, 10.0],
                              ["S-2", "Z01", "Uyd Ted A", "5005000000", "U", 1, 10.0],
                              ["S-3", "Z01", "Uyd Baska Ad", "7007000000", "U", 1, 10.0]],  # yükleme öncesi VKN → Ted C
              h=SH, m=SM, dt="orders")
    assert dict(_q(db_path, "SELECT order_no, supplier_id FROM purchase_orders")) == {"S-1": 1, "S-2": 1, "S-3": 2}
    assert _q(db_path, "SELECT vkn FROM suppliers WHERE id=1")[0][0] == "5005000000"
    assert (j["tedarikci_doldurulan"], j["tedarikci_catisma"]) == (1, 0)
