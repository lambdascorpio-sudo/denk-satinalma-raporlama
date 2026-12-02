"""Tur 11 T11A — sade boş şablon seti (KAPI kararı: iç kayıt).

Şablon yalnız karardaki sütunları, karardaki sırayla yazar; içe aktarma motoru DEĞİŞMEZ — şablondan çıkarılan bir
sütun dökümde varsa önizleme onu yine tanır. Fixture uydurmadır.
"""
import io
from urllib.parse import unquote

import openpyxl
import pytest

from app.services.importer import CODE_FIELDS, DATE_FIELDS, DATA_TYPES, NUMERIC_FIELDS, suggest_mapping

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

SIPARIS = [
    "Sipariş No", "Firma Kodu", "Firma Açıklaması", "Tesis Kodu", "Tesis Açıklaması",                  # Tur 77: 33 → 36
    "Tedarikçi Adı", "Malzeme/Hizmet Adı", "VKN/TCKN", "Malzeme Kodu", "Talep Tarihi",
    "Sipariş Tarihi",                                                       # Tur 24-A: 32 → 33
    "Sipariş Onay Tarihi", "Sipariş Tipi", "Miktar", "Birim", "Birim Fiyat", "Para Birimi", "Kur", "Tutar (KDV Hariç)",
    "Ödeme Şekli", "Ödeme Koşulu", "Teslim Durumu", "Fatura Durumu", "Gelen Miktar", "Stok Giriş Tarihi",
    "Fatura Tarihi", "Talepçi Adı", "Onay Bilgileri",
    # Tur 13 (şema sözleşmesi §5): 27 → 32
    "Söz Verilen Teslim Tarihi", "Fatura Tutarı", "Fatura No", "Sipariş Durumu", "Kapanma/İptal Tarihi",
    "Talep No", "Teklif No", "Dahili Sipariş No",
]
BEKLENEN = {
    "orders": ("Siparişler", SIPARIS),
    "requisitions": ("Talepler", ["Talep No", "Firma Kodu", "Firma Açıklaması", "Tesis Kodu", "Tesis Açıklaması",
                                  "Malzeme Kodu", "Malzeme Adı", "Miktar", "Birim", "Tarih",
                                  "Oluşturan", "Departman", "İstek Tipi"]),
    "quotes": ("Teklifler", ["Dahili Sipariş No", "Firma Kodu", "Firma Açıklaması", "Tesis Kodu", "Tesis Açıklaması",
                             "Tedarikçi Adı", "RFQ / Teklif İsteği No",
                             "Malzeme Adı", "Fiyat", "Miktar", "Birim", "Para Birimi", "Teklif Tarihi",
                             "Malzeme Kodu", "Tedarikçi VKN"]),      # Tur 13 §5: 10 → 12
    "ledger": ("Borç-Alacak", ["Firma Kodu", "Cari Kod", "Cari Adı", "VKN/TCKN", "Borç TL", "Alacak TL",
                               "Bakiye TL"]),
}
ZORUNLU = {
    "Siparişler": {"Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme/Hizmet Adı"},
    "Talepler": {"Talep No", "Firma Kodu"},
    "Teklifler": {"Dahili Sipariş No", "Firma Kodu", "Tedarikçi Adı"},
    "Borç-Alacak": {"Firma Kodu", "Cari Kod", "Cari Adı"},
}
BAGLANTI = {"Talep No", "Teklif No", "Dahili Sipariş No"}


def _sablon(admin_client, dt):
    r = admin_client.get(f"/api/import/template/{dt}")
    assert r.status_code == 200, r.text
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).active
    satir1 = [c.value for c in ws[1]]
    notlar = [c.comment.text if c.comment else None for c in ws[1]]
    return r, ws, satir1, notlar


@pytest.mark.parametrize("dt", list(BEKLENEN))
def test_sablon_basliklari_ve_sirasi(admin_client, dt):
    ad, basliklar = BEKLENEN[dt]
    r, ws, satir1, notlar = _sablon(admin_client, dt)
    assert satir1 == basliklar
    assert len(set(satir1)) == len(satir1), "şablonda mükerrer sütun"
    assert ws.title == ad
    # T11B: veri sayfasında YALNIZ başlık satırı (2. satır veri sayılıyordu — DENETIM-T11 B3)
    assert ws.max_row == 1, "şablonun 2. satırı dolu: içe aktarma onu veri sayar"
    wb = ws.parent
    assert wb.sheetnames == [ad, "Açıklama"] and wb.active.title == ad, "veri sayfası ilk ve etkin sayfa olmalı"
    for c, b, n in zip(ws[1], satir1, notlar):
        if b in ZORUNLU[ad]:
            assert n.startswith("ZORUNLU") and c.font.b and c.fill.fgColor.rgb.endswith("2563EB"), b
        else:
            assert not c.font.b and not c.fill.fgColor.rgb.endswith("2563EB"), b
            if ad == "Siparişler" and b in BAGLANTI:
                assert n.startswith("yalnız talep/teklif dosyası da yüklenecekse"), b
            else:
                assert n.startswith("opsiyonel"), b
    ac = wb["Açıklama"]
    assert [c.value for c in ac[1]] == ["Sütun", "Zorunlu mu", "Ne açar"]
    satirlar = [[c.value for c in r_] for r_ in ac.iter_rows(min_row=2)]
    assert [x[0] for x in satirlar] == basliklar
    for sutun, zor, ne in satirlar:
        assert (zor == "ZORUNLU") == (sutun in ZORUNLU[ad]), sutun
        assert ne and ne.strip(), f"'{sutun}' için 'ne açar' boş"
    cd = r.headers["content-disposition"]
    assert unquote(cd.split("filename*=UTF-8''")[1]) == f"Boş şablon - {ad}.xlsx"
    assert 'filename="bos-sablon-' in cd


def test_toplam_61_sutun_4_dosya(admin_client):
    """Tur 13 §5: 54 → 61 (Siparişler +5, Teklifler +2). Tur 24-A: 61 → 62 (Siparişler + Sipariş Tarihi).
    Tur 77: 62 → 71 (Siparişler, Talepler, Teklifler +3: firma açıklaması, tesis kodu, tesis açıklaması)."""
    icerik = {}
    for dt in BEKLENEN:
        r, _, s1, _ = _sablon(admin_client, dt)
        icerik[BEKLENEN[dt][0]] = tuple(s1)
    assert len(icerik) == 4 and sum(len(v) for v in icerik.values()) == 71


# Beklenen alan anahtarları şablon sırasıyla — uygulama kodundan TÜRETİLMEZ (T11B, DENETIM-T11 B2: "her başlık bir
# alana gitti" ölçümü req_no↔rfq_no takasını yakalamıyordu; burada her başlığın KENDİ alanı sınanır).
SIPARIS_ALAN = [
    "order_no", "company_code", "company_name", "tesis_kodu", "tesis_aciklamasi",      # Tur 77
    "supplier_name", "product_name", "supplier_vkn", "product_code", "request_date",
    "order_date",                                                           # Tur 24-A
    "approval_date", "order_type", "quantity", "unit", "unit_price", "currency", "exchange_rate", "amount_excl_tax",
    "payment_method", "payment_terms", "delivery_status", "invoice_status", "received_qty", "stock_entry_date",
    "invoice_date", "requestor", "approval_info",
    "termin_tarihi", "fatura_tutari", "fatura_no", "siparis_durumu", "kapanma_tarihi",     # Tur 13 §5
    "req_no", "rfq_no", "internal_req_no",
]
BEKLENEN_ALAN = {
    "orders": SIPARIS_ALAN,
    "requisitions": ["req_no", "company_code", "company_name", "tesis_kodu", "tesis_aciklamasi",
                     "product_code", "product_name", "quantity", "unit", "request_date",
                     "requestor", "dept", "req_type"],
    "quotes": ["internal_req_no", "company_code", "company_name", "tesis_kodu", "tesis_aciklamasi",
               "supplier_name", "rfq_no", "product_name", "price", "quantity",
               "unit", "currency", "quote_date", "product_code", "supplier_vkn"],
    "ledger": ["company_code", "cari_code", "supplier_name", "supplier_vkn", "debt_tl", "credit_tl", "balance_tl"],
}


@pytest.mark.parametrize("dt", ["orders", "requisitions", "quotes", "ledger"])
def test_sablon_basliklari_kendi_alanina_eslenir(admin_client, dt):
    """Gidiş-dönüş: şablonun her başlığı, aynı türde yüklenince KENDİ alanına eşlenir (başka alana ya da serbest
    alana değil). Mutasyon (öneride req_no↔rfq_no takası) bu testi kırar."""
    _, _, s1, _ = _sablon(admin_client, dt)
    assert len(s1) == len(BEKLENEN_ALAN[dt])
    m = suggest_mapping(s1, dt)
    for i, (baslik, alan) in enumerate(zip(s1, BEKLENEN_ALAN[dt])):
        assert m.get(alan) == i, f"'{baslik}' (sütun {i}) {alan} alanına eşlenmedi: {alan} → {m.get(alan)}"


def test_gecersiz_tur_400(admin_client):
    assert admin_client.get("/api/import/template/yok").status_code == 400


def _xlsx(headers, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


@pytest.mark.parametrize("dt,cikan", [
    ("orders", ["Tedarikçi Kodu", "Tutar (KDV Dahil)", "İrsaliye No", "Çevirme Gün Sayısı"]),
    ("requisitions", ["Para Birimi", "Notlar"]),
    ("quotes", ["Notlar"]),
    ("ledger", ["Borç", "Alacak", "Bakiye", "Para Birimi"]),
])
def test_cikarilan_sutun_onizlemede_yine_taninir(admin_client, dt, cikan):
    """Motor değişmedi: şablondan çıkarılan sütun dökümde varsa önizleme onu kendi alanına önerir."""
    _, _, s1, _ = _sablon(admin_client, dt)
    assert not set(cikan) & set(s1), "çıkarılan sütun şablonda kalmış"
    basliklar = s1 + cikan
    etiket = {f["label"]: k for k, f in DATA_TYPES[dt]["fields"].items()}

    def ornek(i, b):          # tür kalkanına uyan uydurma değer (sayı / tarih / kod / metin)
        k = etiket.get(b, "")
        return (i + 1.5 if k in NUMERIC_FIELDS else "2026-01-0%d" % (i % 9 + 1) if k in DATE_FIELDS
                else "ADT" if k in CODE_FIELDS else f"deger {i}")
    satir = [ornek(i, b) for i, b in enumerate(basliklar)]
    j = admin_client.post("/api/import/preview", files={"file": ("uydurma.xlsx", _xlsx(basliklar, [satir]), XLSX)}).json()
    oneri = j["suggested_mappings"][dt]
    for b in cikan:
        assert oneri[etiket[b]] == basliklar.index(b), (b, oneri)


def test_t11_sd_ortak_sablonla_yuklenince_alanlar_sutuna_yazilir(admin_client, db_path):
    """KAPI T11 + T16B: eski `orders_sd` istemcisi (şablon indirme, öneri, uygulama) hâlâ çalışır ve tek sipariş türüne
    yazar (kaynak sabit 'SA'); bağlantı ve tarih alanları serbest alana değil kendi sütunlarına yazılır."""
    import json
    import sqlite3
    _, _, s1, _ = _sablon(admin_client, "orders_sd")
    m = suggest_mapping(s1, "orders_sd")
    assert all(m.get(a) == i for i, a in enumerate(SIPARIS_ALAN)), m
    deger = {"order_no": "SD-1", "company_code": "01", "supplier_name": "Uydurma Ted SD", "product_name": "Uydurma Hizmet",
             "product_code": "QZ.SD.1", "request_date": "02.01.2026", "approval_date": "05.01.2026", "quantity": 2,
             "unit_price": 10, "currency": "TRY", "amount_excl_tax": 20, "invoice_date": "20.01.2026",
             "stock_entry_date": "15.01.2026", "received_qty": 2, "payment_terms": "30 gün", "requestor": "Uydurma Kişi",
             "req_no": "TLP-SD-1", "rfq_no": "RFQ-SD-1", "internal_req_no": "DS-SD-1"}
    sutun_alan = {i: a for a, i in m.items() if i is not None}
    satir = [deger.get(sutun_alan[i]) for i in range(len(s1))]
    r = admin_client.post("/api/import/apply", files={"file": ("uydurma.xlsx", _xlsx(s1, [satir]), XLSX)},
                          data={"data_type": "orders_sd", "mapping_json": json.dumps(m), "mode": "merge",
                                "match_key": "order_no", "dry_run": "false"})
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db_path)
    try:
        po = c.execute("SELECT source, rfq_no, internal_req_no, request_date FROM purchase_orders WHERE order_no='SD-1'").fetchone()
        oi = c.execute("SELECT req_no, invoice_date, stock_entry_date, received_qty, extra FROM order_items "
                       "WHERE order_id=(SELECT id FROM purchase_orders WHERE order_no='SD-1')").fetchone()
    finally:
        c.close()
    assert po[0] == "SA" and po[1] == "RFQ-SD-1" and po[2] == "DS-SD-1" and po[3]
    assert oi[0] == "TLP-SD-1" and oi[1] and oi[2] and oi[3] == 2
    extra = json.loads(oi[4]) if oi[4] else {}
    assert not any(k in extra for k in ("talep_no", "dahili_siparis_no", "fatura_tarihi")), extra


# ─── T11B (DENETIM-T11 B3): indirilen şablon aynen yüklenince hiçbir kayıt açılmaz ─────────────────────────────────
_SAYILAN = ("companies", "suppliers", "products", "purchase_orders", "order_items", "requisitions", "quotes",
            "ledger_balances")


def _sayim(db_path):
    import sqlite3
    c = sqlite3.connect(db_path)
    try:
        return {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in _SAYILAN}
    finally:
        c.close()


def _uydurma_deger(alan):
    sabit = {"company_code": "01", "order_no": "UYD-1", "req_no": "UYD-T1", "internal_req_no": "UYD-D1",
             "rfq_no": "UYD-R1", "currency": "TRY", "supplier_vkn": "1234567890"}
    if alan in NUMERIC_FIELDS:
        return 3.5
    if alan in DATE_FIELDS:
        return "2026-01-05"
    return sabit.get(alan, "uydurma " + alan)


def _yukle(admin_client, icerik, dt):
    import json
    pre = admin_client.post("/api/import/preview", files={"file": ("sablon.xlsx", icerik, XLSX)})
    assert pre.status_code == 200, pre.text
    m = pre.json()["suggested_mappings"][dt]
    r = admin_client.post("/api/import/apply", files={"file": ("sablon.xlsx", icerik, XLSX)},
                          data={"data_type": dt, "mapping_json": json.dumps(m), "mode": "merge",
                                "match_key": "order_no", "dry_run": "false"})
    return pre.json(), r


@pytest.mark.parametrize("dt", ["orders", "requisitions", "quotes", "ledger"])
def test_t11b_bos_sablon_aynen_yuklenince_sifir_kayit(admin_client, db_path, dt):
    """Şablonu indir, hiçbir şey yazmadan yükle → 0 kayıt (eskiden 2. satırdaki "ZORUNLU" notu sipariş/firma açıyordu)."""
    r = admin_client.get(f"/api/import/template/{dt}")
    once = _sayim(db_path)
    pre, ap = _yukle(admin_client, r.content, dt)
    assert ap.status_code < 500, ap.text
    assert _sayim(db_path) == once
    assert not pre.get("preview_rows"), pre.get("preview_rows")


@pytest.mark.parametrize("dt", ["orders"])
def test_t11b_sablona_tek_satir_tam_bir_kayit_ve_turler_onerilir(admin_client, db_path, dt):
    """Şablona 1 uydurma satır yazılıp yüklenince tam 1 sipariş; önizlemede sayı/tarih alanlarının hepsi önerilir
    (not satırı örneklere girip tür çelişkisi yaratmaz)."""
    import sqlite3
    r = admin_client.get(f"/api/import/template/{dt}")
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    ws = wb.active
    ws.append([_uydurma_deger(a) for a in SIPARIS_ALAN])
    bio = io.BytesIO()
    wb.save(bio)
    once = _sayim(db_path)
    pre, ap = _yukle(admin_client, bio.getvalue(), dt)
    assert len(pre["preview_rows"]) == 1, pre["preview_rows"]
    oneri = pre["suggested_mappings"][dt]
    tur_alanlari = [a for a in SIPARIS_ALAN if a in NUMERIC_FIELDS or a in DATE_FIELDS]
    assert len(tur_alanlari) >= 9
    for a in tur_alanlari:
        assert oneri.get(a) == SIPARIS_ALAN.index(a), (a, oneri.get(a), pre["suspect_mappings"][dt].get(a))
    assert not any(v.get("tur") == "tur_celiskisi" for v in pre["suspect_mappings"][dt].values())
    assert ap.status_code == 200, ap.text
    sonra = _sayim(db_path)
    assert sonra["purchase_orders"] - once["purchase_orders"] == 1
    assert sonra["order_items"] - once["order_items"] == 1
    c = sqlite3.connect(db_path)
    try:
        assert c.execute("SELECT order_no FROM purchase_orders").fetchall() == [("UYD-1",)]
        assert not c.execute("SELECT 1 FROM companies WHERE code='ZORUNLU' OR name='ZORUNLU'").fetchall()
        assert not c.execute("SELECT 1 FROM suppliers WHERE name='ZORUNLU'").fetchall()
    finally:
        c.close()
