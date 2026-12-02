"""DETEKTÖR (AĞIR kademe): firma bazlı yetki — A firmasına yetkili izleyici B firmasının HİÇBİR
verisini göremez (karar 2026-09-25: çok firmalı yapıda sessiz sızıntı kabul edilemez).

Uç listesi SABİT DEĞİL: uygulamanın kendi rotalarından (app.routes) okunur; her GET /api/** ucu,
yol parametrelerine A ve B kimlikleri ayrı ayrı konarak ve bilinen sorgu varyantlarıyla gezilir.
Yanıt gövdesinde (JSON / xlsx hücreleri / csv metni) ve X-Basis başlığında:
  - B'ye özgü işaretlerden hiçbiri geçmez (tedarikçi, ürün, sipariş no, teklif, cari, serbest alan,
    VKN, tutar 777777.77, firma adı, kategori, talepçi);
  - ESIK'i aşan hiçbir sayı geçmez: A'nın tüm tutarları küçük, B'ninkiler 777777.77 — B tutarı
    bir TOPLAMA karışırsa (ör. ortak tedarikçinin harcaması) işaret metni görünmese de yakalanır.
company_id=B → 403 (açık ret); B'ye ait kimlikle detay → 404 ya da var olmayan kimlikle BİREBİR
aynı yanıt (varlığı bile sızmaz). Yeni uç eklenince otomatik kapsanır; gezilemeyen uç (422/500)
detektörü kırmızıya çevirir.

SÜTUN BAZLI VERİ YETKİSİ (Tur 5 F): aynı gezgin, A firmasında kural dışı (evrak tipi başka) ve kısıtlı alanı BOŞ
siparişlerle (GIZLI-B-S… işaretli, 777777 tutarlı) iki senaryoda koşar — (1) firma A + evrak tipi ∈ {PO001},
(2) TÜM firmalar + talep eden ∈ {Ali} VE evrak tipi ∈ {PO001} (firma kısıtı olmayan yol: gölge görünümler yalnız sütun kuralıyla kurulur).
Kısıt dışı ya da boş değerli kayıt herhangi bir uçtan sızarsa kırmızı."""
import io
import json
import re
import sqlite3

import openpyxl
import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

A, B = 1, 2
SUP_A, SUP_ORTAK, SUP_B = 1, 2, 3
URUN_A, URUN_ORTAK, URUN_B = 1, 2, 3
PO_A1, PO_A2, PO_B, PO_B_ORTAK = 1, 2, 3, 4
YOK = 999999                      # var olmayan kimlik (karşılaştırma için)
ESIK = 100_000                    # A verisinde bu büyüklükte sayı YOK; görünürse B karışmıştır

ISARETLER = ["GIZLI-B", "GIZLI-B-BASLIK", "B-SIPARIS-9999", "B-SIPARIS-9998", "9999999999", "777777", "B-TALEP-7"]

# Tur 31-C: Ekip (kişi KPI) uçları için satınalmacı + onay zinciri — iki firmada AYNI ad (ortak kişi; B tutarı onun
# toplamına karışırsa ESIK yakalar) ve B'ye özgü kişiler (GIZLI-B-… adları işaret listesine zaten uyar).
ALICI_ORTAK, ONAYCI_ORTAK = "Uyd Ortak Alici", "Uyd Ortak Onayci"
ONAY_A1 = f"1 - {ONAYCI_ORTAK} / 26.02.2025 10:00:00 || 2 - Uyd Onayci A / 01.03.2025 09:00:00"
ONAY_A2 = "1 - Uyd Onayci A / 30.03.2025 10:00:00"
ONAY_B = "1 - GIZLI-B-ONAYCI / 01.03.2025 10:00:00"
ONAY_B_ORTAK = f"1 - {ONAYCI_ORTAK} / 01.04.2025 10:00:00 || 2 - GIZLI-B-ONAYCI / 02.04.2025 10:00:00"
EKIP_ROLLERI = ("satinalmaci", "talepci", "onayci")
EKIP_A_KISILERI = (ALICI_ORTAK, "Uyd Alici A", ONAYCI_ORTAK, "Uyd Onayci A", "Ali")
EKIP_B_KISILERI = ("GIZLI-B-ALICI", "GIZLI-B-ONAYCI", "GIZLI-B-TALEPCI")


def _seed(db_path):
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Firma A'), ({B}, 'B02', 'GIZLI-B-FIRMA'),
                                                     (3, 'C03', 'Firma C');
        INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES
            ({SUP_A}, 'Tedarikci A', '1111', 'TA'), ({SUP_ORTAK}, 'Ortak Tedarikci', '2222', 'TO'),
            ({SUP_B}, 'GIZLI-B-TEDARIKCI', '9999999999', 'GIZLI-B-KOD');
        INSERT INTO product_categories(id, name) VALUES (1, 'Kategori A'), (2, 'GIZLI-B-KATEGORI');
        INSERT INTO products(id, code, name, category_id, unit, extra) VALUES
            ({URUN_A}, 'UA-1', 'Urun A', 1, 'AD', NULL), ({URUN_ORTAK}, 'OU-1', 'Ortak Urun', 1, 'AD', NULL),
            ({URUN_B}, 'GIZLI-B-URUNKODU', 'GIZLI-B-URUN', 2, 'AD', '{{"p_serbest":"GIZLI-B-EXTRA"}}');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date,
            order_type, payment_terms, payment_method, currency, exchange_rate, source, approval_info,
            internal_req_no, rfq_no, requestor, extra, buyer) VALUES
            ({PO_A1}, 'A-SIPARIS-1', {A}, {SUP_A}, '2025-02-25', '2025-03-01', 'PO001', '30 GUN', 'HAVALE',
             'TRY', 1.0, 'SA', '{ONAY_A1}', 'A-TALEP-1', 'A-RFQ', 'Ali', '{{"po_serbest":"a-po"}}', '{ALICI_ORTAK}'),
            ({PO_A2}, 'A-SIPARIS-2', {A}, {SUP_ORTAK}, '2025-03-25', '2025-04-01', 'PO001', '30 GUN', 'HAVALE',
             'TRY', 1.0, 'SA', '{ONAY_A2}', 'A-TALEP-2', NULL, 'Ali', NULL, 'Uyd Alici A'),
            ({PO_B}, 'B-SIPARIS-9999', {B}, {SUP_B}, '2025-02-25', '2025-03-01', 'GIZLI-B-TIP', 'GIZLI-B-VADE',
             'GIZLI-B-ODEME', 'TRY', 1.0, 'SA', '{ONAY_B}', 'B-TALEP-7', 'GIZLI-B-RFQ',
             'GIZLI-B-TALEPCI', '{{"po_serbest":"GIZLI-B-EXTRA"}}', 'GIZLI-B-ALICI'),
            ({PO_B_ORTAK}, 'B-SIPARIS-9998', {B}, {SUP_ORTAK}, '2025-03-25', '2025-04-01', 'PO001', '30 GUN',
             'HAVALE', 'TRY', 1.0, 'SD', '{ONAY_B_ORTAK}', NULL, NULL, 'GIZLI-B-TALEPCI', NULL, '{ALICI_ORTAK}');
        INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax,
            amount_incl_tax, delivery_status, invoice_status, received_qty, stock_entry_date, waybill_no,
            invoice_date, req_no, rfq_no, extra) VALUES
            ({PO_A1}, {URUN_A}, 10, 'AD', 100, 1000, 1180, 'OK', 'OK', 10, '2025-03-10', 'IRS-A1',
             '2025-03-12', 'A-TALEP-1', 'A-RFQ', '{{"serbest":"a-deger"}}'),
            ({PO_A2}, {URUN_ORTAK}, 5, 'AD', 100, 500, 590, 'Kısmen', 'Hiç', 2, '2025-04-20', 'IRS-A2',
             NULL, 'A-TALEP-2', NULL, NULL),
            ({PO_B}, {URUN_B}, 1, 'AD', 777777.77, 777777.77, 777777.77, 'Hiç', 'OK', 0, NULL,
             'GIZLI-B-IRSALIYE', '2025-03-05', 'B-TALEP-7', 'GIZLI-B-RFQ',
             '{{"serbest":"GIZLI-B-EXTRA","gizli_b_alan":"b-deger"}}'),
            ({PO_B_ORTAK}, {URUN_ORTAK}, 1, 'AD', 777777.77, 777777.77, 777777.77, 'OK', 'Hiç', 1,
             '2025-04-02', 'GIZLI-B-IRS2', NULL, NULL, NULL, NULL);
        INSERT INTO requisitions(req_no, company_id, product_id, quantity, unit, request_date, requestor,
            dept, req_type, notes) VALUES
            ('A-TALEP-1', {A}, {URUN_A}, 10, 'AD', '2025-02-25', 'Ali', 'Uretim', 'Normal', 'not a'),
            ('B-TALEP-7', {B}, {URUN_B}, 1, 'AD', '2025-02-25', 'GIZLI-B-TALEPCI', 'GIZLI-B-BOLUM',
             'Normal', 'GIZLI-B-NOT');
        INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity,
            unit, currency, quote_date, notes, extra) VALUES
            ('A-RFQ', 'A-TALEP-1', {SUP_A}, {A}, {URUN_A}, 100, 10, 'AD', 'TRY', '2025-02-20', 'a', NULL),
            ('A-RFQ', 'A-TALEP-1', {SUP_ORTAK}, {A}, {URUN_A}, 110, 10, 'AD', 'TRY', '2025-02-21', 'a', NULL),
            ('GIZLI-B-RFQ', 'B-TALEP-7', {SUP_B}, {B}, {URUN_B}, 777777.77, 1, 'AD', 'TRY', '2025-02-20',
             'GIZLI-B-TEKLIF', '{{"q":"GIZLI-B-EXTRA"}}'),
            ('GIZLI-B-RFQ', 'B-TALEP-7', {SUP_ORTAK}, {B}, {URUN_B}, 777777.78, 1, 'AD', 'TRY', '2025-02-21',
             'GIZLI-B-TEKLIF', NULL),
            -- S43 (DENETİM-43 #6): ORTAK üründe B'nin teklifi — ürün teklif geçmişi / ortak ürün uçları firma
            -- yetkisini atlarsa sızar (ürün kimliği A'ya da görünür; yalnız B ürünündeki teklif bunu sınamaz)
            ('GIZLI-B-RFQ3', NULL, {SUP_ORTAK}, {B}, {URUN_ORTAK}, 777777.79, 1, 'AD', 'TRY', '2025-03-20',
             'GIZLI-B-TEKLIF', NULL);
        INSERT INTO ledger_balances(supplier_id, company_id, cari_code, debt, credit, balance, currency,
            debt_tl, credit_tl, balance_tl, period) VALUES
            ({SUP_ORTAK}, {A}, 'A-CARI', 10, 0, 10, 'TRY', 10, 0, 10, 'latest'),
            ({SUP_B}, {B}, 'GIZLI-B-CARI', 777777.77, 0, 777777.77, 'TRY', 777777.77, 0, 777777.77, 'latest'),
            ({SUP_ORTAK}, {B}, 'GIZLI-B-CARI2', 777777.77, 0, 777777.77, 'TRY', 777777.77, 0, 777777.77,
             'latest');
        INSERT INTO field_registry(key, label, entity, source) VALUES
            ('serbest', 'Serbest Alan', 'order_items', 'serbest'),
            ('po_serbest', 'PO Serbest', 'purchase_orders', 'serbest'),
            ('p_serbest', 'Urun Serbest', 'products', 'serbest'),
            ('q', 'Teklif Serbest', 'quotes', 'serbest'),
            ('gizli_b_alan', 'GIZLI-B-BASLIK', 'order_items', 'serbest');
    """)
    c.commit()
    c.close()


def _giris(client, ad, sifre, yeni):
    client.post("/api/auth/logout")
    r = client.post("/api/auth/login", json={"username": ad, "password": sifre})
    assert r.status_code == 200, r.text
    if yeni:
        r = client.post("/api/auth/change-password", json={"old_password": sifre, "new_password": yeni})
        assert r.status_code == 200, r.text


def _izleyici_ac(admin, ad, firmalar=None, tum=False):
    r = admin.post("/api/auth/users", json={"username": ad, "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == ad)
    if firmalar is not None or tum:
        _firma_ver(admin, uid, firmalar or [], tum=tum)
    return uid


def _firma_ver(admin, uid, firmalar, tum=False, beklenen=200):
    """Kullanıcının ÖZEL kapsam profilinin firma kapsamını değiştirir (kurallar + ekranlar aynen kalır). Tur 37-C: eski
    `PUT /users/{uid}/firmalar` kaldırıldı (arayüzde çağıran yoktu); aynı iş profil düzenlemesiyle (`PUT /api/auth/profiller/{id}`)."""
    u = next(x for x in admin.get("/api/auth/users").json() if x["id"] == uid)
    assert u["profil"]["tur"] == "ozel", u["profil"]
    pid = u["profil"]["id"]
    p = admin.get(f"/api/auth/profiller/{pid}").json()
    r = admin.put(f"/api/auth/profiller/{pid}", json={
        "ad": p["ad"], "aciklama": p.get("aciklama"), "tum_firmalar": tum, "firmalar": list(firmalar),
        "kurallar": [{"field": k["field"], "values": [v["value"] for v in k["values"]]} for k in p["kurallar"]],
        "ekranlar": list(p["ekranlar"]) + list(p["ozel_anahtarlar"])})
    if beklenen is not None:
        assert r.status_code == beklenen, r.text
    return r


def _gizli_ekranlari_ac(admin, uid):
    """Tur 36-E: varsayılan gizli ekranlar (Yönetici Göstergeleri) izleyicinin özel profiline açılır — gezgin o uçları da
    A kapsamında gezer (kapalı kalsaydı 403 ile körlemesine geçilirdi)."""
    from app import yetki_profili as YP
    u = next(x for x in admin.get("/api/auth/users").json() if x["id"] == uid)
    p = admin.get(f"/api/auth/profiller/{u['profil']['id']}").json()
    govde = {"ad": p["ad"], "aciklama": p.get("aciklama"), "tum_firmalar": p["tum_firmalar"],
             "firmalar": [f["id"] for f in p["firmalar"]],
             "kurallar": [{"field": k["field"], "values": [v["value"] for v in k["values"]]} for k in p["kurallar"]],
             "ekranlar": sorted(set(p["ekranlar"]) | set(p["ozel_anahtarlar"]) | YP.GIZLI_EKRANLAR)}
    r = admin.put(f"/api/auth/profiller/{p['id']}", json=govde)
    assert r.status_code == 200, r.text


@pytest.fixture
def ortam(admin_client, db_path):
    """(admin istemcisi, A'ya yetkili izleyici istemcisi) — aynı veritabanı, ayrı çerezler."""
    _seed(db_path)
    uid = _izleyici_ac(admin_client, "izle_a", [A])
    _gizli_ekranlari_ac(admin_client, uid)
    from app.main import app
    izleyici = TestClient(app)
    _giris(izleyici, "izle_a", "Gecici-1234", "Izleyici-A-2026")
    _listeleri_kur(admin_client, izleyici)
    return admin_client, izleyici


def _listeleri_kur(admin, izleyici):
    """Tur 14B kayıtlı listeler (kişisel): liste 1 izleyicinin (B ürünü görünmediği için yazılmaz), liste 2 yöneticinin
    (B ürünlü) — izleyici için var olmayanla aynı yanıt (404) olmalı."""
    r = izleyici.post("/api/listeler/", json={"ad": "Liste A", "tur": "urun", "kayit_ids": [URUN_A, URUN_B]})
    assert r.status_code == 200 and r.json()["id"] == 1, r.text
    r = admin.post("/api/listeler/", json={"ad": "GIZLI-B-LISTE", "tur": "urun", "kayit_ids": [URUN_B]})
    assert r.status_code == 200 and r.json()["id"] == 2, r.text


# ── Rota gezgini ──────────────────────────────────────────────────────────────

def _sorgu_adlari(dep):
    out = [q.name for q in dep.query_params]
    for s in dep.dependencies:
        out += _sorgu_adlari(s)
    return out


def _get_rotalari():
    from app.main import app
    out = []
    for r in app.routes:
        if isinstance(r, APIRoute) and r.path.startswith("/api/") and "GET" in r.methods:
            adlar = set(_sorgu_adlari(r.dependant))
            if r.path == "/api/products/":
                adlar.add("urun")          # ürün sekmeleri (tedarikçi sekmeleri değil)
            out.append((r.path, [p.name for p in r.dependant.path_params], adlar))
    return out


def _anahtar(cid, req, pid):
    from app.routers.quotes import make_key
    return make_key(cid, req, pid)


# Yol parametresi → (A'ya ait / izinli değerler, B'ye ait değerler)
def _yol_degerleri(ad):
    if ad.endswith("order_id"):
        return [PO_A1, PO_A2], [PO_B, PO_B_ORTAK]
    if ad.endswith("supplier_id"):
        return [SUP_A, SUP_ORTAK], [SUP_B]
    if ad.endswith("product_id"):
        return [URUN_A, URUN_ORTAK], [URUN_B]
    if ad == "req_id":                  # Tur 36-B talep çekmecesi: talepler tohum sırasıyla 1 A, 2 B
        return [1], [2]
    if ad == "item_id":                 # Tur 5 A içgörü ucu: kalemler tohum sırasıyla 1-2 A, 3-4 B
        return [1, 2], [3, 4]
    if ad == "company_id":              # Tur 5 A firma içgörü ucu (yol parametresi)
        return [A], [B]
    if ad == "category_id":             # Tur 36-E kategori paneli: 1 A ürünlü, 2 yalnız B ürünlü (görünmez → 404)
        return [1], [2]
    if ad == "key":
        return [_anahtar(A, "A-TALEP-1", URUN_A)], [_anahtar(B, "B-TALEP-7", URUN_B)]
    if ad == "data_type":
        return ["orders"], []
    if ad == "liste_id":                # Tur 14B: 1 izleyicinin listesi, 2 yöneticinin (B ürünlü) listesi
        return [1], [2]
    if ad == "kisi_id":                 # Tur 31-C: Ekip kişi çekmecesi — A kişileri (ortak ad dahil) / B'ye özgü kişiler
        from app.services.ekip.kisi import kisi_kimligi
        return [kisi_kimligi(x) for x in EKIP_A_KISILERI], [kisi_kimligi(x) for x in EKIP_B_KISILERI]
    if ad in ("rapor_id", "gelen_id"):    # Raporlar 3/3: kişisel kayıt — gezgin izleyicisinin yok; hepsi 404 olmalı
        return [], [1, 2, 3, 4]
    if ad == "tablo":                   # Mesaj 30: tablo kataloğu / değer listesi — her tablo gezilir
        from app.services.tablo_filtre import TABLOLAR, YONETICI_TABLOLARI
        # Z4: yönetici tabloları (Denetim kaydı) izleyiciye YOK — 404 olmalı listesinde (sıkılaştırma, KAPI onaylı)
        return [t for t in TABLOLAR if t not in YONETICI_TABLOLARI], list(YONETICI_TABLOLARI)
    if ad == "hazir_id":                # Mesaj 28 (Raporlar 1/3): hazır raporların HEPSİ gezilir (her biri ekran uçlarını çağırır)
        from app.services.hazir_raporlar import RAPOR
        return list(RAPOR), []
    # Bilinmeyen yeni parametre: tüm kimlikler denenir (işaret denetimi yine koşar)
    return [1, 2, 3, 4], []


def _yok_degeri(ad):
    return _anahtar(A, "YOK-TALEP", YOK) if ad == "key" else YOK


RAPOR_TANIMLARI = [
    {"taban": "kalem", "gruplar": ["firma", "tedarikci"], "olculer": ["harcama", "kalem_sayisi", "otif", "teslim_suresi"]},
    {"taban": "siparis", "gruplar": ["kategori"], "olculer": ["siparis_sayisi", "tedarikci_sayisi"]},
    {"taban": "urun", "gruplar": ["alan:serbest"], "siralama": {"alan": "etiket", "yon": "artan"}},
    {"taban": "tedarikci", "gruplar": ["para_birimi", "ay"]},
    {"taban": "firma", "pivot": {"satir": "tedarikci", "sutun": "ay", "deger": "harcama"}},
    {"taban": "kalem", "pivot": {"satir": "alan:po_serbest", "sutun": "siparis_tipi", "deger": "kalem_sayisi"}},
    {"taban": "firma", "suzgec": {"f": ["tedarikci:3"]}, "gruplar": ["tedarikci"]},
    {"taban": "firma", "suzgec": {"f": ["firma_kodu:B02"]}},
    {"taban": "tedarikci", "suzgec": {"firma": B}},
    {"taban": "kalem", "gruplar": ["alan:gizli_b_alan"]},
    {"taban": "tedarikci", "gruplar": ["odeme_yontemi"], "karsilastirma": {"c1": {"bas": "2025-03-01", "bit": "2025-03-31"},
                                                                          "c2": {"bas": "2025-04-01", "bit": "2025-04-30"}}},
    # Tur 5 G3: teklif tabanı — tüm teklif boyutları/ölçüleri; B firması süzgeci (400); kural altında kapsam dışı
    {"taban": "teklif", "gruplar": ["firma", "talep_no"],
     "olculer": ["teklif_sayisi", "teklif_tedarikci_sayisi", "teklif_tutari"]},
    {"taban": "teklif", "gruplar": ["tedarikci", "urun"], "olculer": ["teklif_tutari"], "suzgec": {"yil": 2025}},
    {"taban": "teklif", "gruplar": ["para_birimi", "ay"], "siralama": {"alan": "etiket", "yon": "artan"}},
    {"taban": "teklif", "suzgec": {"firma": B}},
    # Tur 43 T2: teklif birim fiyatı (teklif tabanı) + kalem tabanı teklif fiyatı (firma + ürün çifti, geçici tablo)
    {"taban": "teklif", "gruplar": ["urun"], "olculer": ["teklif_en_dusuk_fiyat", "teklif_ort_fiyat", "teklif_medyan_fiyat"]},
    {"taban": "urun", "olculer": ["kalem_teklif_en_dusuk", "kalem_teklif_ort", "kalem_teklif_medyan", "kalem_teklif_veren"],
     "suzgec": {"yil": 2025}},
    {"taban": "kalem", "gruplar": ["firma"], "olculer": ["kalem_teklif_ort"], "suzgec": {"firma": B}},
    # Tur 77: teklif tabanının tesis boyutu (rapor_motoru.TEKLIF_BOYUTLAR). Gezginde kapı kapalıdır (motor 400 verir);
    # gerçek koşu kapı açıkken: teklif_tesis_kapisi_ac kullanan testler.
    {"taban": "teklif", "gruplar": ["tesis"]},
]


def _sorgu_varyantlari(adlar, path=None):
    v = [{}]
    # Tur 19A1: ekran tablosu Excel'leri (export.EKRAN_EXCEL_UCLARI) — HER sekme ayrı tablo/kaynak uç olduğu için her
    # sekme gezilir (genel `sekme` varyantları bu uçlarda geçersiz sekmedir); gecikmiş kalem sekmesi B tedarikçi/firma
    # sekme süzgeciyle de; Performans "Önceki" (geçen yıl karnesi) yolu da.
    from app.routers.export import EKRAN_EXCEL_UCLARI
    if path in EKRAN_EXCEL_UCLARI:
        v += [{"sekme": s} for s in EKRAN_EXCEL_UCLARI[path]]
        if "gecikmis_kalem" in EKRAN_EXCEL_UCLARI[path]:
            v += [{"sekme": "gecikmis_kalem", "supplier_id": SUP_B, "firma_id": B},
                  {"sekme": "gecikmis_kalem", "supplier_id": SUP_ORTAK}]
        if "onceki" in adlar:
            v += [{"year": 2025, "onceki": True}, {"year": 2026, "onceki": True, "min_kalem": 1}]
        # Tur 19A2: Fiyat'ın açık anomali listesi (ek sayfa) ve Harcama'nın ABC eşiği yolu da gezilir
        if "liste" in adlar:
            from app.routers.export import FIYAT_LISTELERI
            v += [{"liste": x} for x in FIYAT_LISTELERI] + [{"liste": "suphe", "year": 2025}]
        if "esik" in adlar:
            v.append({"esik": "70/90"})
        adlar = adlar - {"sekme"}
    if "sutun" in adlar:                # Mesaj 30 değer listesi: tablolara göre geçerli sütunlar (geçersizi 400)
        v += [{"sutun": x} for x in ("supplier_name", "order_no", "name", "talep_eden", "product_code", "company_code",
                                      "amount_try", "total_try", "total_spend")]
        v += [{"sutun": "supplier_name", "year": 2025}, {"sutun": "company_code", "company_id": A}]
    if "tf" in adlar:                   # Mesaj 30 tablo filtresi: B değeri koşulu hiçbir B satırı/sayısı açmamalı
        v += [{"tf": "supplier_name:icerir:gizli"}, {"tf": "name:icerir:gizli"}, {"tf": "talep_eden:icerir:gizli"}]
    if "year" in adlar:
        v.append({"year": 2025})
    # Tur 39 U2: ürün tarih aralığı (liste, Excel, değer listesi; Tur 40 R2: ürün çekmecesi, Fiyat) — aralık yıl yerine
    # geçer; B verisi yine gelmez
    if "bas" in adlar and "bit" in adlar:
        v += [{"bas": "2020-01-01", "bit": "2030-12-31"}, {"bas": "2025-01-01", "bit": "2025-12-31", "year": 2024},
              {"bas": "2020-01-01", "bit": "2030-12-31", "company_id": A}]
    if "company_id" in adlar:
        v.append({"company_id": A})
    if "supplier_id" in adlar:
        v += [{"supplier_id": SUP_B}, {"supplier_id": SUP_ORTAK}]
    if "dim" in adlar:
        from app.services.capabilities import STANDARD_DIMS
        v += [{"dim": d} for d in STANDARD_DIMS]
        v += [{"dim": "alan:serbest"}, {"dim": "alan:gizli_b_alan"}, {"dim": "alan:po_serbest"}, {"dim": "alan:p_serbest"},
              {"dim": "firma", "dim2": "tedarikci"}]
    if "sort_by" in adlar:
        v.append({"sort_by": "total_spend"})
    # Tur 4 M1: risk süzgeçleri, sekmeler, sayfa — yeni parametreli uçlar da gezilir
    for ad in ("gecikmis", "faturasiz", "tek_kaynak"):
        if ad in adlar:
            v.append({ad: True})
    if "sekme" in adlar and "product_ids" not in adlar and "urun" not in adlar:
        v += [{"sekme": "stratejik"}, {"sekme": "tek_kaynakli"}]
    # Tur 5 İş B: ürün listesi sekmeleri (liste ucu + Excel; ikisi de `urun`/`product_ids` işaretiyle ayrılır)
    if "urun" in adlar or "product_ids" in adlar:
        from app.routers.products import SEKMELER as URUN_SEKMELERI
        v += [{"sekme": s} for s in URUN_SEKMELERI] + [{"sort_by": "deviation_pct"}, {"search": "GIZLI"}]
    if "offset" in adlar:
        v.append({"limit": 1, "offset": 1})
    # Tur 4 M1b: tasarruf / kalem / teklif durum süzgeçleri
    if "product_id" in adlar:
        v += [{"product_id": URUN_ORTAK}, {"product_id": URUN_B}, {"product_id": URUN_A}]
    if "currency" in adlar:
        v.append({"currency": "TRY"})
    if "status" in adlar:
        v.append({"status": "rekabet_yok"})
    if "yon" in adlar:
        v.append({"yon": "ust", "min_sapma": 0})
    # Tur 5 D: alan süzgeci (?f=) — B'nin firma kodu / tedarikçisi / B'ye özgü serbest alan seçilse de B
    # verisi gelmez (0 kayıt ya da 400 — alan A kapsamında yok). Değerler işaret İÇERMEZ (Excel süzgeci
    # adıyla yazar; işaret aramasını kullanıcının kendi girdisi kirletmesin).
    if "f" in adlar:
        v += [{"f": "firma_kodu:B02"}, {"f": ["tedarikci:3", "evrak_tipi:PO001|"]},
              {"f": "alan:gizli_b_alan:b-deger"}, {"f": ["alan:serbest:|a-deger", "kategori:2"]}]
    # Tur 5 D3b: rapor motoru (?tanim=) — B firmasını/tedarikçisini/serbest alanını adlayan ya da gruplayan tanımlar
    # da B verisi getirmez (0 kayıt ya da 400); pivot, ara toplam, Ç1/Ç2 ve tüm tabanlar gezilir.
    if "tanim" in adlar:
        v += [{"tanim": json.dumps(t)} for t in RAPOR_TANIMLARI]
    # Tur 14B: karşılaştır / toplu analiz (?id= tekrarlı; B kimlikleri karışık) · teklif grubu (?key=) · seçim kapsamı
    # (?secim= — B tedarikçisi/siparişi seçilse de B verisi gelmez: yalnız daraltır)
    if "id" in adlar:
        ids = [{"id": [1, 2]}, {"id": [1, 3]}, {"id": [3, 4]}, {"id": [1, 2, 3, 4]}]
        v += [{**x, "tur": t} for x in ids for t in ("urun", "tedarikci", "siparis", "kalem")] if "tur" in adlar else ids
    elif "tur" in adlar:
        v += [{"tur": t} for t in ("urun", "tedarikci", "siparis", "kalem")]
    if "key" in adlar:
        v.append({"key": [_anahtar(A, "A-TALEP-1", URUN_A), _anahtar(B, "B-TALEP-7", URUN_B)]})
    if "secim" in adlar:
        v += [{"secim": f"tedarikci:{SUP_B}|{SUP_ORTAK}"}, {"secim": f"siparis:{PO_B}|{PO_B_ORTAK}|{PO_A1}"}]
    # Tur 18E2: seçili teklif grubu Excel'i (?keys= tekrarlı; seçim süzgeçten bağımsız) — B grubu seçilse de gelmez
    if "keys" in adlar:
        v.append({"keys": [_anahtar(A, "A-TALEP-1", URUN_A), _anahtar(B, "B-TALEP-7", URUN_B)]})
    # Tur 77: tesis karşılaştırma (?tesis= tekrarlı, 2-6): parametresiz 400 döner, ucu görmek için kimlik çifti şart.
    # 100/200: çekirdek detektör tohumu; 501-503: yetki detektörü tohumu (A-01, A-02, B-01).
    if "tesis" in adlar:
        v += [{"tesis": c} for c in ([100, 200], [501, 502], [501, 503], [502, 503], [501, 502, 503])]
        v.append({"tesis": [501, 503], "yil": 2025})
    # Tur 31-C: Ekip uçları her rolle (rol değişince başka kayıt kümesi: satınalmacı / talep / onay zinciri)
    if "rol" in adlar and path and path.startswith("/api/ekip/"):
        v += [{"rol": r} for r in EKIP_ROLLERI] + [{"rol": r, "year": 2025, "company_id": A} for r in EKIP_ROLLERI]
    # Tur 47-H: Açık siparişler (liste + Excel) — her kuyruk, her fatura alt sekmesi, her bağlanma kuralı; gruplu ve
    # B / ortak tedarikçi süzgeciyle; yıl + firma A kapsamıyla (varsayılan kuyruk=gelecek tek başına yetmez)
    if path and path.startswith("/api/acik-siparisler/") and "kuyruk" in adlar:
        from app.services.analytics.acik_siparis import FATURA_ALT, KURALLAR as ACIK_KURALLAR, KUYRUKLAR
        v += ([{"kuyruk": q} for q in KUYRUKLAR] + [{"kuyruk": "fatura", "alt": a} for a in FATURA_ALT]
              + [{"kuyruk": "baglanti", "kural": x} for x in ACIK_KURALLAR]
              + [{"kuyruk": q, "grupla": True, "supplier_id": s} for q in KUYRUKLAR for s in (SUP_B, SUP_ORTAK)]
              + [{"kuyruk": q, "year": 2025, "company_id": A} for q in KUYRUKLAR])
    # Tur 36-D: sayfalı uçlar ikinci sayfayla da gezilir (sayfa kesiti kapsam dışı kayıt getirmesin)
    if "sayfa" in adlar:
        v += [{**x, "sayfa": 2, "sayfa_boyu": 1} for x in list(v)]
    # Tur 36-D: bulgu kanıt ucu (kural ZORUNLU) — her kural, her varyantla
    if path == "/api/bulgular/kanit":
        from app.services.bulgular import KURALLAR
        v = [{**x, "kural": k} for x in v for k in KURALLAR]
    if "field" in adlar:
        alanlar = ["evrak_tipi", "tedarikci", "firma_kodu", "talep_eden", "kategori", "odeme_yontemi",
                   "alan:serbest", "alan:po_serbest", "alan:p_serbest", "alan:gizli_b_alan", "alan:q"]
        v = [{**x, "field": a} for x in v for a in alanlar]
    # Raporlar 3/3: "Onun gözüyle" — tüm firmalı yöneticiyi (1) hedefleyen izleyici her hazır raporu KENDİ kapsamıyla
    # görmeli (hedef ∩ bakan); "Tüm kullanıcılar" (profil 0) sayı vermez
    if path == "/api/raporlar/alici-gorunumu":
        from app.services.hazir_raporlar import RAPOR
        tab = {"hedef_tur": "kullanici", "hedef_id": 1, "tam": 1}
        v = ([{**tab, "hazir_id": h} for h in RAPOR] + [{**tab, "hazir_id": h, "year": 2025, "company_id": A} for h in RAPOR]
             + [{"hedef_tur": "profil", "hedef_id": 0, "hazir_id": "tedarikci-harcama"}])
    if path == "/api/raporlar/zamanlamalar/onizle":     # Tur 78: zorunlu sorgu; veri okumaz
        v = [{"siklik": "gunluk", "saat": "08:00", "kayan_donem": "dun"}]
    # Tur 33-A: kapsamlı arama — B işaretleri her türde ve etiketle aranır (sonuç da sayı da sızmamalı)
    if path == "/api/ara":
        v += [{"q": x} for x in ("GIZLI", "gizli-b", "B-SIPARIS", "B-TALEP-7", "9999999999", "777777", "GIZLI-B-RFQ",
                                  "ted: gizli", "urun: gizli", "kategori: gizli", "firma: gizli", "kisi: gizli",
                                  "talep: b-talep", "teklif: gizli", "siparis: b-siparis, tedarikci: gizli")]
        v += [{"q": "gizli", "tur": t} for t in ("tedarikci", "urun", "siparis", "talep", "teklif", "firma", "kisi",
                                                   "grup", "ekran")] + [{"q": "gizli", "year": 2025, "company_id": A}]
    return v


def _metin_ve_sayilar(resp):
    """Yanıt gövdesi + X-Basis → (aranabilir metin, sayılar)."""
    sayilar, parcalar = [], []
    basis = resp.headers.get("X-Basis")
    govdeler = []
    if basis:
        parcalar.append(basis)
        govdeler.append(json.loads(basis))
    ct = resp.headers.get("content-type", "")
    if "spreadsheetml" in ct:
        wb = openpyxl.load_workbook(io.BytesIO(resp.content))
        for ws in wb.worksheets:
            for row in ws.iter_rows(values_only=True):
                for v in row:
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        sayilar.append(v)
                    if v is not None:
                        parcalar.append(str(v))
    elif "json" in ct:
        govdeler.append(resp.json())
        parcalar.append(resp.text)
    else:
        metin = resp.content.decode("utf-8", errors="replace")
        parcalar.append(metin)
        sayilar += [float(x) for x in re.findall(r"(?<![\w-])\d{6,}(?:\.\d+)?", metin)]

    def yuru(x):
        if isinstance(x, bool) or x is None:
            return
        if isinstance(x, (int, float)):
            sayilar.append(x)
        elif isinstance(x, dict):
            for k, v in x.items():
                yuru(v)
        elif isinstance(x, list):
            for v in x:
                yuru(v)
    for g in govdeler:
        yuru(g)
    return "\n".join(parcalar), sayilar


class _AraSonucu:
    """Tur 33-A: /api/ara yanıtının YALNIZ sonuç kısmı (gruplar). `q` / `terimler` kullanıcının kendi yazdığını geri
    söyler (aranan "B-TALEP-7" yanıtta da "B-TALEP-7"dir) — veri değildir; sızıntı yalnız sonuçlarda aranır."""

    def __init__(self, r):
        self.status_code, self.headers = r.status_code, r.headers
        self._g = {"gruplar": r.json().get("gruplar", [])}
        self.text = json.dumps(self._g, ensure_ascii=False)
        self.content = self.text.encode("utf-8")

    def json(self):
        return self._g


class _DegerSonucu(_AraSonucu):
    """Mesaj 30 değer listesi: `esikler` (10k/100k/1 Mn/10 Mn) sözleşme SABİTİDİR, veri değil — B tutarı sayılmaz.
    Geri kalan her şey (değerler, sayılar, min/max/çeyrekler, eşik üstü sayıları) denetlenir."""

    def __init__(self, r):
        self.status_code, self.headers = r.status_code, r.headers
        self._g = {k: v for k, v in r.json().items() if k != "esikler"}
        self.text = json.dumps(self._g, ensure_ascii=False)
        self.content = self.text.encode("utf-8")


def _sizinti(resp, isaretler=None):
    metin, sayilar = _metin_ve_sayilar(resp)
    bulgu = [m for m in (ISARETLER if isaretler is None else isaretler) if m in metin]
    buyuk = [s for s in sayilar if abs(s) >= ESIK]
    if buyuk:
        bulgu.append(f"B tutarı karışmış sayı: {buyuk[:3]}")
    return bulgu


def _kimliksiz(resp, kimlik: str):
    """Yanıtı (gövde + X-Basis) karşılaştırılabilir yapar: istekte verilen kimliğe EŞİT değerler '#'."""
    def esitle(x):
        if isinstance(x, dict):
            return {k: esitle(v) for k, v in x.items()}
        if isinstance(x, list):
            return [esitle(v) for v in x]
        if not isinstance(x, bool) and str(x) == kimlik:
            return "#"
        return x
    try:
        govde = esitle(resp.json())
    except ValueError:
        govde = resp.content
    basis = resp.headers.get("X-Basis")
    return govde, esitle(json.loads(basis)) if basis else None


def _gez(izleyici, yol_degerleri=None):
    """Her (yol, sorgu) çağrısı → (url, params, yanıt, B'ye ait mi). Yol parametreleri doldurulur."""
    yol_degerleri = yol_degerleri or _yol_degerleri
    for path, yol_adlari, sorgu_adlari in _get_rotalari():
        if yol_adlari:
            a_vals, b_vals = yol_degerleri(yol_adlari[0])
            hedefler = [(v, False) for v in a_vals] + [(v, True) for v in b_vals]
        else:
            hedefler = [(None, False)]
        for val, b_mi in hedefler:
            url = path
            for ad in yol_adlari:
                url = url.replace("{" + ad + "}", str(val))
            for q in _sorgu_varyantlari(sorgu_adlari, path):
                if "sutun" in sorgu_adlari and "sutun" not in q:    # Mesaj 30 değer listesi: sütun zorunlu
                    q = {**q, "sutun": _DEGER_SUTUNU.get(str(val), "company_code")}
                yield path, yol_adlari, url, q, izleyici.get(url, params=q), b_mi, val


# Mesaj 30: değer listesi gezisinde tablo başına B verisi taşıyabilen bir sütun (diğer varyantlar sütunu kendisi verir)
_DEGER_SUTUNU = {"siparisler": "supplier_name", "kalemler": "supplier_name", "tedarikciler": "name",
                 "urunler": "name", "teklifler": "product_code", "talepler": "talep_eden"}


def test_detektor_rota_listesi_genis():
    assert len(_get_rotalari()) >= 45


def test_detektor_urun_tarih_araligi_uclarini_gezer():
    """Tur 39 U2: `bas`/`bit` alan uçlar (ürün listesi, Excel, değer listesi) aralık varyantlarıyla gezilir.
    Tur 40 R2: ürün çekmecesi (detay + siparişler) ve Fiyat analizi de."""
    rotalar = {p: adlar for p, _, adlar in _get_rotalari()}
    for yol in ("/api/products/", "/api/export/products.xlsx", "/api/tablolar/{tablo}/degerler",
                "/api/analytics/product/{product_id}", "/api/analytics/product/{product_id}/siparisler",
                "/api/analiz/fiyat",
                # Tur 43 T1: tasarruf + fiyat geçmişi tarih aralığı; ürün teklif geçmişi (liste + Excel)
                "/api/quotes/savings", "/api/products/{product_id}/fiyat-gecmisi", "/api/products/{product_id}/teklifler",
                "/api/export/products/{product_id}/teklifler.xlsx"):
        assert {"bas", "bit"} <= rotalar[yol], yol
        assert any("bas" in q for q in _sorgu_varyantlari(rotalar[yol], yol)), yol


def test_detektor_acik_siparis_kuyruk_alt_kural_gezer():
    """Tur 47-H: Açık siparişler liste + Excel uçları her kuyruk × fatura alt sekmesi × bağlanma kuralıyla gezilir (yeni
    kuyruk/alt/kural eklenirse otomatik; varyant düşerse bu test kırmızı)."""
    from app.services.analytics.acik_siparis import FATURA_ALT, KURALLAR as ACIK_KURALLAR, KUYRUKLAR
    rotalar = {p: adlar for p, _, adlar in _get_rotalari()}
    for yol in ("/api/acik-siparisler/liste", "/api/acik-siparisler/excel"):
        qs = _sorgu_varyantlari(rotalar[yol], yol)
        assert {q.get("kuyruk") for q in qs} >= set(KUYRUKLAR), yol
        assert {q.get("alt") for q in qs if q.get("kuyruk") == "fatura"} >= set(FATURA_ALT), yol
        assert {q.get("kural") for q in qs if q.get("kuyruk") == "baglanti"} >= set(ACIK_KURALLAR), yol
        assert any(q.get("supplier_id") == SUP_B and q.get("grupla") for q in qs), yol


def test_detektor_yeni_uclari_ve_teklif_tabanini_tarar():
    """Tur 5 G3: Bulgular Excel ucu rota listesinden OTOMATİK gezilir (yıl/firma/alan süzgeci varyantlarıyla); rapor
    uçları teklif tabanının TÜM boyut ve ölçüleriyle gezilir (yeni boyut/ölçü eklenirse bu test kırmızı)."""
    from app.services.rapor_motoru import TEKLIF_BOYUTLAR, TEKLIF_OLCULER
    rotalar = {p: adlar for p, _, adlar in _get_rotalari()}
    assert {"year", "company_id", "f"} <= rotalar["/api/bulgular/excel"]
    assert "tanim" in rotalar["/api/raporlar/calistir"] and "tanim" in rotalar["/api/raporlar/excel"]
    teklif = [t for t in RAPOR_TANIMLARI if t.get("taban") == "teklif"]
    assert {g for t in teklif for g in t.get("gruplar", [])} == set(TEKLIF_BOYUTLAR)
    assert {o for t in teklif for o in t.get("olculer", [])} == set(TEKLIF_OLCULER)


def test_detektor_t60a_pano_excel_uclarini_gezer():
    """Tur 60-A: Nakliye · Veri kapsamı · Yönetici pano Excel'leri rota listesinde ve yıl / company_id=A varyantlarıyla
    gezilir (B işareti sızarsa ana detektör kırmızı); company_id=B açık ret test_detektor_company_id_b_acik_ret_403'te
    (her rota)."""
    rotalar = {p: adlar for p, _, adlar in _get_rotalari()}
    for yol in ("/api/export/nakliye.xlsx", "/api/export/veri-kapsami.xlsx", "/api/export/yonetici.xlsx"):
        assert {"year", "company_id"} <= rotalar[yol], yol
        qs = _sorgu_varyantlari(rotalar[yol], yol)
        assert any(q.get("company_id") == A for q in qs) and any("year" in q for q in qs), yol


def test_detektor_t60a2_yonetici_excel_uclarini_gezer():
    """Tur 60-A2: Yönetici › Pazarlık kartı / Kategori paneli Excel'leri rota listesinde; yol kimliği A (görünür) ve
    B (görünmez → 404, var olmayanla aynı) değerleriyle, yıl / company_id=A varyantlarıyla gezilir."""
    rotalar = {p: (yol, adlar) for p, yol, adlar in _get_rotalari()}
    for yol, ad, b in (("/api/export/yonetici/pazarlik/{supplier_id}.xlsx", "supplier_id", SUP_B),
                       ("/api/export/yonetici/kategori/{category_id}.xlsx", "category_id", 2)):
        yol_adlari, adlar = rotalar[yol]
        assert yol_adlari == [ad], yol
        assert {"year", "company_id"} <= adlar, yol
        a_degerleri, b_degerleri = _yol_degerleri(ad)
        assert a_degerleri and b in b_degerleri, yol
        qs = _sorgu_varyantlari(adlar, yol)
        assert any(q.get("company_id") == A for q in qs) and any("year" in q for q in qs), yol


def test_detektor_cekmece_kapsam_uclarini_yil_firma_ile_gezer():
    """Tur 22-D: çekmece uçları yıl/firma aldı → gezgin onları yıl ve company_id=A/B varyantlarıyla gezer (B → 403,
    A kapsamında B verisi sızmaz). Bu uçlardan parametre düşerse bu test kırmızı. Tur 23-A: içgörü uçları da."""
    rotalar = {p: adlar for p, _, adlar in _get_rotalari()}
    for yol in ("/api/suppliers/{supplier_id}", "/api/analytics/product/{product_id}", "/api/analytics/companies",
                "/api/icgoru/tedarikci/{supplier_id}", "/api/icgoru/urun/{product_id}",
                "/api/icgoru/siparis/{order_id}"):
        assert {"year", "company_id"} <= set(rotalar[yol]), yol


def test_detektor_hicbir_get_ucu_b_verisi_sizdirmaz(ortam):
    _, izleyici = ortam
    _detektor_gez_ve_denetle(izleyici)


def test_detektor_sozluk_adlari_hicbir_uc_sizdirmaz(ortam):
    """Tur 38: firma ad katmanı (companies görünümü) + sipariş tipi/ödeme koşulu adı (filters.kod_adi). B firmasının ve
    B'ye özgü kodların Kod sözlüğü ADI (GIZLI-B-… → işaret listesine uyar) hiçbir uçta görünmez; A'nın adı görünür
    (ad katmanı gerçekten devrede — boş geçen tarama değil)."""
    admin, izleyici = ortam
    for alan, kod, ad in (("firma_kodu", "B02", "GIZLI-B-FIRMA-ADI"), ("evrak_tipi", "GIZLI-B-TIP", "GIZLI-B-TIP-ADI"),
                          ("odeme_kosulu", "GIZLI-B-VADE", "GIZLI-B-VADE-ADI"), ("firma_kodu", "A01", "Uyd A Firma Adi"),
                          ("evrak_tipi", "PO001", "Uyd Tip Adi")):
        r = admin.post("/api/settings/sozluk", json={"field": alan, "code": kod, "label": ad})
        assert r.status_code == 200, r.text
    assert "Uyd A Firma Adi" in izleyici.get("/api/analytics/companies").text
    assert "GIZLI-B-FIRMA-ADI" in admin.get("/api/analytics/companies").text       # yönetici görür (katman devrede)
    _detektor_gez_ve_denetle(izleyici)


def _sayfa_kesiti_farki(ilk, ikinci, yol="$"):
    """Tur 36-D2 (DENETIM-36D Ş1): `sayfa=2&sayfa_boyu=1` yanıtı, AYNI sorgunun `sayfa=1&sayfa_boyu=2` yanıtının
    kesiti olmalı — sayfalı liste ikinci satır, geri kalan her alan (toplam, liste, özet…) birebir. Kapsam yalnız ilk
    sayfada uygulanıp sonrakinde kaçarsa B satırı listenin neresinde olursa olsun toplam/sıra kayar → fark. Fark yolu döner."""
    if isinstance(ilk, dict) and isinstance(ikinci, dict):
        if set(ilk) != set(ikinci):
            return f"{yol} anahtarlar"
        for k in ilk:
            if k in ("sayfa", "sayfa_boyu"):
                continue
            f = _sayfa_kesiti_farki(ilk[k], ikinci[k], f"{yol}.{k}")
            if f:
                return f
        return None
    if isinstance(ilk, list) and isinstance(ikinci, list):
        return None if ikinci == ilk or ikinci == ilk[1:2] else f"{yol} (2. sayfa ≠ 1. sayfanın 2. satırı)"
    return None if ilk == ikinci else yol


def _detektor_gez_ve_denetle(izleyici, yol_degerleri=None, isaretler=None):
    sizinti, gezilemeyen, b_detay, cagri, sayfa_kayan = [], [], [], 0, []
    for path, yol_adlari, url, q, r, b_mi, val in _gez(izleyici, yol_degerleri):
        cagri += 1
        if q.get("sayfa") == 2 and q.get("sayfa_boyu") == 1 and r.status_code == 200:
            r1 = izleyici.get(url, params={**q, "sayfa": 1, "sayfa_boyu": 2})
            fark = _sayfa_kesiti_farki(r1.json(), r.json()) if r1.status_code == 200 else f"1. sayfa {r1.status_code}"
            if fark:
                sayfa_kayan.append(f"{url} {q}: {fark}")
        if r.status_code in (422, 500) or (r.status_code == 404 and not b_mi and path != "/api/import/template/{data_type}"):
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
        if b_mi and r.status_code != 404:
            # 404 değilse yanıt, var olmayan kimlikle alınanla BİREBİR aynı olmalı (varlık sızmaz);
            # yalnız kimliğin kendisi (istekte verilen değer) eşitlenir
            yok_url = path
            for ad in yol_adlari:
                yok_url = yok_url.replace("{" + ad + "}", str(_yok_degeri(ad)))
            yok = izleyici.get(yok_url, params=q)
            ayni = (yok.status_code == r.status_code
                    and _kimliksiz(yok, str(_yok_degeri(yol_adlari[0]))) == _kimliksiz(r, str(val)))
            if not ayni:
                b_detay.append(f"{url} -> {r.status_code} (var olmayan kimlikle aynı yanıt değil)")
    assert cagri >= 100
    assert gezilemeyen == [], "detektör bu uçları gezemedi: " + "; ".join(gezilemeyen)
    assert sizinti == [], "B VERİSİ SIZDI: " + "; ".join(sizinti)
    assert b_detay == [], "B kaydının varlığı sızıyor: " + "; ".join(b_detay)
    assert sayfa_kayan == [], "sayfa kesiti kapsamı değiştiriyor: " + "; ".join(sayfa_kayan[:10])


def test_detektor_secili_kalem_excel_b_kimlikleriyle_sizdirmaz(ortam, db_path):
    """Seçili kalem Excel'i: A izleyicisi B'nin kalem kimliklerini gönderse de B verisi (satır, tutar,
    ortalamaya dolaylı etki) Excel'e girmez. Yönetici aynı kimliklerle B'yi görür (detektör körleşmemiş)."""
    admin, izleyici = ortam
    k = sqlite3.connect(db_path)
    tum = [r[0] for r in k.execute("SELECT id FROM order_items")]
    k.close()
    r = izleyici.get("/api/export/order-items.xlsx", params={"item_ids": tum + [YOK]})
    assert r.status_code == 200 and _sizinti(r) == []
    ra = admin.get("/api/export/order-items.xlsx", params={"item_ids": tum})
    assert _sizinti(ra)


def test_detektor_secili_urun_excel_b_kimlikleriyle_sizdirmaz(ortam, db_path):
    """Ürün Excel'i (Tur 5 İş B): A izleyicisi B'nin ürün kimliklerini seçse de B verisi (satır, tutar, ortalamaya
    dolaylı etki) Excel'e girmez. Yönetici aynı kimliklerle B'yi görür (detektör körleşmemiş)."""
    admin, izleyici = ortam
    k = sqlite3.connect(db_path)
    tum = [r[0] for r in k.execute("SELECT id FROM products")]
    k.close()
    r = izleyici.get("/api/export/products.xlsx", params={"product_ids": tum + [YOK]})
    assert r.status_code == 200 and _sizinti(r) == []
    ra = admin.get("/api/export/products.xlsx", params={"product_ids": tum})
    assert _sizinti(ra)


def test_detektor_yonetici_tablolari_izleyiciye_404(ortam):
    """Z4: Denetim kaydı yönetici tablosu — izleyici katalog ve değer listesinde 404 (var olmayan tabloyla aynı)."""
    from app.services.tablo_filtre import YONETICI_TABLOLARI
    izleyici = ortam[1] if isinstance(ortam, tuple) else ortam
    assert "denetim" in YONETICI_TABLOLARI
    for t in YONETICI_TABLOLARI:
        for url, q in ((f"/api/tablolar/{t}/sutunlar", {}), (f"/api/tablolar/{t}/degerler", {"sutun": "action"}),
                       (f"/api/tablolar/{t}/varsayilan-gorunum", {})):
            r = izleyici.get(url, params=q)
            assert r.status_code == 404, (url, r.status_code)


def test_detektor_company_id_b_acik_ret_403(ortam):
    _, izleyici = ortam
    acik = []
    for path, yol_adlari, sorgu in _get_rotalari():
        if path.startswith("/api/auth/") or path in KAPISIZ_SERBEST:
            continue
        url = path
        for ad in yol_adlari:
            a_vals, b_vals = _yol_degerleri(ad)       # kişisel kayıt uçlarında (rapor_id, gelen_id) A değeri yok
            url = url.replace("{" + ad + "}", str((a_vals or b_vals)[0]))
        r = izleyici.get(url, params={"company_id": B})
        if r.status_code != 403:
            acik.append(f"{url} -> {r.status_code}")
        elif _sizinti(r):
            acik.append(f"{url} 403 ama gövdede B verisi")
    assert acik == [], "company_id=B açık ret (403) vermeyen uç: " + "; ".join(acik)


def test_detektor_admin_b_verisini_gorur(ortam):
    """Detektörün kendisi doğru mu: aynı gezgin yöneticiyle koşunca B işaretlerini BULMALI
    (bulamıyorsa tohum ya da işaret listesi bozuktur ve detektör körleşmiştir)."""
    admin, _ = ortam
    bulunan = set()
    for _p, _y, url, q, r, _b, _v in _gez(admin):
        if r.status_code == 200:
            for m in _sizinti(r):
                bulunan.add(m.split(":")[0])
    for m in ["GIZLI-B", "GIZLI-B-BASLIK", "B-SIPARIS-9999", "9999999999", "777777", "B tutarı karışmış sayı"]:
        assert m in bulunan, (m, bulunan)



# ── Tur 31-C: Ekip (kişi KPI) uçları — kişi izni AÇIKKEN de B kişisi / B tutarı sızmaz ─────────────────────────────

def _kisi_iznini_ac(admin):
    """T32A: kişi izni artık profilin `ekip.kisi` anahtarı — her izleyicinin profiline Ekip + ekip.kisi eklenir
    (kapsam AYNEN korunur: firmalar ve değer kuralları profilden okunup geri yazılır)."""
    r = admin.post("/api/ekip/ayar", json={"az_veri_esik": 1, "ekip_esik": 1})
    assert r.status_code == 200, r.text
    for u in admin.get("/api/auth/users").json():
        if u.get("role") == "admin":
            continue
        p = admin.get(f"/api/auth/profiller/{u['profil']['id']}").json()
        govde = {"ad": p["ad"], "aciklama": p["aciklama"], "tum_firmalar": p["tum_firmalar"],
                 "firmalar": [f["id"] for f in p["firmalar"]],
                 "kurallar": [{"field": k["field"], "values": [v["value"] if isinstance(v, dict) else v
                                                               for v in k["values"]]} for k in p["kurallar"]],
                 "ekranlar": sorted(set(p["ekranlar"]) | set(p["ozel_anahtarlar"]) | {"ekip", "ekip.kisi"})}
        r = admin.put(f"/api/auth/profiller/{p['id']}", json=govde)
        assert r.status_code == 200, r.text


def _ekip_kor_degil(izleyici, admin):
    """Detektör körleşmemiş: izleyici her rolde A kişilerini GÖRÜR (kişi listesi + çekmece dolu) ve yönetici B
    kişilerini görür — tohum/zincir bozulup ekip uçları boş dönerse 'sızıntı yok' anlamsızdır."""
    for rol in EKIP_ROLLERI:
        d = izleyici.get("/api/ekip/ozet", params={"rol": rol}).json()
        assert d["kisi_izni"] is True and d["kisiler"], (rol, d)
        k = d["kisiler"][0]
        r = izleyici.get(f"/api/ekip/kisi/{k['kisi_id']}", params={"rol": rol})
        assert r.status_code == 200 and r.json()["bulundu"] is True, (rol, r.text)
    adlar = {k["ad"] for rol in EKIP_ROLLERI
             for k in admin.get("/api/ekip/ozet", params={"rol": rol}).json()["kisiler"]}
    assert set(EKIP_B_KISILERI) <= adlar, adlar
    # ortak kişi: yönetici iki firmanın toplamını görür (B tutarı burada GÖRÜNÜR — izleyicide görünmemeli)
    ortak = next(k for k in admin.get("/api/ekip/ozet", params={"rol": "satinalmaci"}).json()["kisiler"]
                 if k["ad"] == ALICI_ORTAK)
    assert ortak["hacim_tutar_tl"] > ESIK


def test_detektor_ekip_kisi_izni_acikken_b_kisisi_ve_tutari_sizmaz(ortam):
    """Kişi izni olan izleyici (A firması): özet (3 rol), kişi çekmecesi (A ve B kişi kimlikleriyle), onay zinciri
    gezilir; B kişisinin adı, B tutarı (ortak kişinin toplamına karışması dahil) hiçbir yanıtta görünmez, B kişi
    kimliği var olmayan kimlikle BİREBİR aynı yanıtı alır."""
    admin, izleyici = ortam
    _kisi_iznini_ac(admin)
    _ekip_kor_degil(izleyici, admin)
    _detektor_gez_ve_denetle(izleyici)


def test_detektor_ekip_kisi_izni_yokken_ekip_toplami_sizmaz(ortam):
    """Varsayılan izleyici profili (kişi izni yok): ekip toplamları yine döner — B tutarı/kişisi oraya karışmaz."""
    admin, izleyici = ortam
    for rol in EKIP_ROLLERI:
        d = izleyici.get("/api/ekip/ozet", params={"rol": rol})
        assert d.status_code == 200 and d.json()["kisi_izni"] is False and d.json()["ekip"]["kisi_sayisi"] >= 1, rol
        assert _sizinti(d) == [], (rol, _sizinti(d))
        assert izleyici.get(f"/api/ekip/kisi/{_yol_degerleri('kisi_id')[0][0]}", params={"rol": rol}).status_code == 403
    z = izleyici.get("/api/ekip/onay-zinciri")
    assert _sizinti(z) == []
    # zincir sayımı da yalnız A: izleyici 2 zincirli sipariş, yönetici 4 (detektör kör değil)
    assert z.json()["zincirli_siparis"] == 2 and admin.get("/api/ekip/onay-zinciri").json()["zincirli_siparis"] == 4

# ── Toplam tutarlılığı ───────────────────────────────────────────────────────

def test_toplam_tutarlilik_kpis_ve_tedarikci(ortam):
    admin, izleyici = ortam
    for q in ({}, {"year": 2025}):
        iz = izleyici.get("/api/analytics/kpis", params=q).json()
        ad = admin.get("/api/analytics/kpis", params={**q, "company_id": A}).json()
        assert iz["total_spend"] == ad["total_spend"] == 1500.0
        for k in ("order_count", "supplier_count", "otif_pct", "hhi"):
            assert iz[k] == ad[k], k
    lst = izleyici.get("/api/suppliers/", params={"page_size": 1000}).json()
    ids = {s["id"] for s in lst["data"]}
    assert ids == {SUP_A, SUP_ORTAK} and lst["total"] == 2
    ortak = next(s for s in lst["data"] if s["id"] == SUP_ORTAK)
    assert ortak["total_spend"] == 500 and ortak["order_count"] == 1 and ortak["current_balance_tl"] == 10
    assert sum(s["total_spend"] or 0 for s in lst["data"]) == 1500
    d = izleyici.get(f"/api/suppliers/{SUP_ORTAK}").json()
    assert [c["company_id"] for c in d["company_breakdown"]] == [A]
    assert d["balance"]["balance_tl"] == 10 and d["balance"]["company_count"] == 1
    p = izleyici.get(f"/api/analytics/product/{URUN_ORTAK}").json()
    assert sum(y["total_spend"] for y in p["spend_by_year"]) == 500


def test_firmalar_listesi_ve_me_yalniz_izinli(ortam):
    admin, izleyici = ortam
    assert [c["id"] for c in izleyici.get("/api/analytics/companies").json()] == [A]
    me = izleyici.get("/api/auth/me").json()
    assert me["tum_firmalar"] is False and [f["id"] for f in me["firmalar"]] == [A]
    me = admin.get("/api/auth/me").json()
    assert me["tum_firmalar"] is True and {f["id"] for f in me["firmalar"]} == {A, B, 3}


def test_b_detaylari_404(ortam):
    _, izleyici = ortam
    for url in [f"/api/orders/{PO_B}", f"/api/orders/{PO_B}/process", f"/api/suppliers/{SUP_B}",
                f"/api/analytics/product/{URUN_B}",
                f"/api/quotes/comparisons/{_anahtar(B, 'B-TALEP-7', URUN_B)}",
                # Tur 5 A içgörü uçları
                "/api/icgoru/kalem/3", "/api/icgoru/kalem/4", f"/api/icgoru/siparis/{PO_B}",
                f"/api/icgoru/siparis/{PO_B_ORTAK}", f"/api/icgoru/urun/{URUN_B}", f"/api/icgoru/tedarikci/{SUP_B}",
                f"/api/icgoru/firma/{B}",
                # Tur 30-B teklif karşılaştırma pop-up'ı (+ Excel'i)
                f"/api/orders/{PO_B}/teklif-karsilastirma", f"/api/export/teklif-karsilastirma/{PO_B}.xlsx",
                # Tur 31-D sipariş onay akışı
                f"/api/orders/{PO_B}/onay-akisi", f"/api/orders/{PO_B_ORTAK}/onay-akisi"]:
        r = izleyici.get(url)
        assert r.status_code == 404, (url, r.status_code)
        assert _sizinti(r) == []
    # A detayları açık
    for url in [f"/api/orders/{PO_A1}", f"/api/suppliers/{SUP_ORTAK}", f"/api/analytics/product/{URUN_A}",
                "/api/icgoru/kalem/1", f"/api/icgoru/siparis/{PO_A1}", f"/api/icgoru/urun/{URUN_ORTAK}",
                f"/api/icgoru/tedarikci/{SUP_ORTAK}", f"/api/icgoru/firma/{A}",
                f"/api/orders/{PO_A1}/teklif-karsilastirma", f"/api/orders/{PO_A1}/onay-akisi"]:
        assert izleyici.get(url).status_code == 200, url


# ── Yönetim ve varsayılanlar ─────────────────────────────────────────────────

def test_yeni_izleyici_varsayilan_hicbir_firma(admin_client, db_path):
    _seed(db_path)
    _izleyici_ac(admin_client, "yeni")
    u = next(u for u in admin_client.get("/api/auth/users").json() if u["username"] == "yeni")
    assert u["all_companies"] is False and u["firmalar"] == []
    from app.main import app
    c = TestClient(app)
    _giris(c, "yeni", "Gecici-1234", "Yeni-Izleyici-26")
    assert c.get("/api/analytics/kpis").json()["order_count"] == 0
    assert c.get("/api/suppliers/").json()["total"] == 0
    assert c.get("/api/analytics/companies").json() == []
    assert c.get("/api/auth/me").json()["firmalar"] == []
    assert c.get("/api/analytics/kpis", params={"company_id": A}).status_code == 403


def test_tum_firmalar_bayragi_ve_yonetim_ucu(admin_client, db_path):
    _seed(db_path)
    uid = _izleyici_ac(admin_client, "hepsi", tum=True)
    # Tur 37-C: firma kapsamı yalnız profil düzenlemesiyle yazılır; doğrulama aynı (_govde)
    _firma_ver(admin_client, uid, [77], beklenen=400)
    pid = next(u for u in admin_client.get("/api/auth/users").json() if u["id"] == uid)["profil"]["id"]
    assert admin_client.put(f"/api/auth/profiller/{pid}", json={"ad": "x", "tum_firmalar": "evet", "firmalar": [],
                            "kurallar": [], "ekranlar": []}).status_code == 400
    # T37I: gövde TAM (eksik-anahtar 400'ü değil) — 400 yalnız firmalar tip kontrolünden (_govde tamsayı koşulu)
    for kusurlu in (["1"], [float(A)]):
        r = admin_client.put(f"/api/auth/profiller/{pid}", json={"ad": "x", "tum_firmalar": False, "firmalar": kusurlu,
                             "kurallar": [], "ekranlar": []})
        assert r.status_code == 400 and "tamsayı" in r.json()["detail"], (kusurlu, r.text)
    assert admin_client.put("/api/auth/profiller/999999", json={"ad": "x", "tum_firmalar": True, "firmalar": [],
                            "kurallar": [], "ekranlar": []}).status_code == 404
    from app.main import app
    c = TestClient(app)
    _giris(c, "hepsi", "Gecici-1234", "Hepsi-Izleyici-26")
    assert c.get("/api/analytics/kpis").json()["total_spend"] == 1500 + 2 * 777777.77
    assert c.put(f"/api/auth/profiller/{pid}", json={"ad": "x", "tum_firmalar": True, "firmalar": [],
                 "kurallar": [], "ekranlar": []}).status_code == 403
    # Yetki daraltılınca oturum yenilemeden hemen geçerli
    _firma_ver(admin_client, uid, [B])
    assert c.get("/api/analytics/kpis").json()["total_spend"] == 2 * 777777.77
    assert c.get("/api/analytics/kpis", params={"company_id": A}).status_code == 403
    k = sqlite3.connect(db_path)
    kayit = k.execute("SELECT detail, ok FROM audit_log WHERE action='profil_duzenle' ORDER BY id").fetchall()
    k.close()
    assert len(kayit) == 2 and all(ok == 1 for _, ok in kayit)
    assert json.loads(kayit[-1][0])["firmalar"] == [B]


def test_firma_silinince_yetki_duser(admin_client, db_path):
    """Firma (tüm türleriyle `sil`) silinince yetkisi de düşer — kimlik yeniden kullanılınca BAŞKA firmaya kaymaz.
    Tur 28-A: sıfırlama artık firmayı silmez (aşağıdaki test); firma yalnız `sil` ile ya da fabrikada gider."""
    _seed(db_path)
    uid = _izleyici_ac(admin_client, "silinen", [A])
    kapsam = {"islem": "sil", "turler": ["siparis", "talep", "teklif", "cari"], "firmalar": [A]}
    sj = admin_client.post("/api/settings/veri/sayim", json=kapsam).json()
    assert "companies" in {x["tablo"] for x in sj["tablolar"]}, sj
    assert admin_client.post("/api/settings/veri/uygula", json=dict(kapsam, onay=sj["onay_metni"],
                                                                    beklenen_toplam=sj["toplam"],
                                                                    beklenen_geri_donen=0)).status_code == 200
    k = sqlite3.connect(db_path)
    # Tur 32-A: kaynak profil — kullanıcının (özel) profilinden firma satırı CASCADE ile düştü; firmasız kalan
    # profil tüm firmalara GENİŞLEMEZ (tum_firmalar=0)
    assert k.execute("SELECT COUNT(*) FROM access_profile_companies pc JOIN users u ON u.profile_id = pc.profile_id WHERE u.id=?", (uid,)).fetchone()[0] == 0
    assert k.execute("SELECT p.tum_firmalar FROM access_profiles p JOIN users u ON u.profile_id = p.id WHERE u.id=?",
                     (uid,)).fetchone()[0] == 0
    assert k.execute("SELECT COUNT(*) FROM companies WHERE id=?", (A,)).fetchone()[0] == 0
    k.close()


def test_sifirla_firma_yetkisini_korur(admin_client, db_path):
    """Tur 28-A (karar 2026-10-02): "veriyi komple sil" firmaları ve firma yetkilerini korur; izleyici sıfırlamadan
    sonra da yalnız yetkili olduğu firmaya erişir (yetki başka firmaya kaymaz, kopuk yetki kalmaz)."""
    _seed(db_path)
    uid = _izleyici_ac(admin_client, "korunan", [A])
    sj = admin_client.post("/api/settings/veri/sayim", json={"islem": "sifirla"}).json()
    assert admin_client.post("/api/settings/veri/uygula", json={"islem": "sifirla", "onay": "SIFIRLA",
                                                              "beklenen_toplam": sj["toplam"]}).status_code == 200
    k = sqlite3.connect(db_path)
    assert k.execute("SELECT pc.company_id FROM access_profile_companies pc JOIN users u ON u.profile_id = pc.profile_id WHERE u.id=?", (uid,)).fetchall() == [(A,)]
    assert k.execute("SELECT code FROM companies WHERE id=?", (A,)).fetchone()[0] == "A01"
    assert k.execute("SELECT COUNT(*) FROM access_profile_companies WHERE company_id NOT IN (SELECT id FROM companies)"
                     ).fetchone()[0] == 0
    k.close()
    from app.main import app
    iz = TestClient(app)
    _giris(iz, "korunan", "Gecici-1234", "Izleyici-K-2026")
    assert iz.get("/api/analytics/kpis", params={"company_id": A}).status_code == 200
    assert iz.get("/api/analytics/kpis", params={"company_id": B}).status_code == 403


def test_migration_mevcut_izleyici_tum_firmalar(db_path):
    """Eski şemalı veritabanı: mevcut izleyici all_companies=1 alır (bugünkü davranış); idempotent."""
    from app import database
    c = sqlite3.connect(db_path)
    c.executescript(database.SCHEMA)
    c.execute("INSERT INTO users(username, password_hash, salt, role) VALUES('eski','h','s','viewer')")
    c.commit()
    c.close()
    database.init_db()
    database.init_db()
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT all_companies FROM users WHERE username='eski'").fetchone()[0] == 1
    c.execute("INSERT INTO users(username, password_hash, salt, role) VALUES('sonra','h','s','viewer')")
    c.commit()
    c.close()
    database.init_db()
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT all_companies FROM users WHERE username='sonra'").fetchone()[0] == 0
    assert {r[1] for r in c.execute("PRAGMA table_info(user_companies)")} == {"user_id", "company_id"}
    c.close()


def test_geri_donus_yetkiyi_korur_ve_kayan_kimligi_duser(admin_client, db_path):
    _seed(db_path)
    uid = _izleyici_ac(admin_client, "yedekli", [A, B])
    r = admin_client.post("/api/settings/backups")
    assert r.status_code == 200, r.text
    ad = r.json().get("name") or r.json().get("backup", {}).get("name")
    # Yedekten sonra: B'nin yetkisi geri alınır; A'nın kodu değişir (kimlik 1 artık başka firma)
    _firma_ver(admin_client, uid, [A])
    k = sqlite3.connect(db_path)
    k.execute("UPDATE companies SET code='A01-YENI' WHERE id=?", (A,))
    k.commit()
    k.close()
    r = admin_client.post(f"/api/settings/backups/{ad}/restore")
    assert r.status_code == 200, r.text
    k = sqlite3.connect(db_path)
    kalan = [x[0] for x in k.execute("SELECT pc.company_id FROM access_profile_companies pc JOIN users u ON u.profile_id = pc.profile_id WHERE u.id=?", (uid,))]
    k.close()
    # B yetkisi dirilmedi; A'nın kimliği geri dönüşte farklı koda (firmaya) döndü → yetki düştü
    assert kalan == []


def test_po_filter_yetkiyi_her_zaman_uygular(client, db_path):
    """İkinci kilit: po_filter izinli kümeyi (verilmezse isteğinkini) HER ZAMAN uygular — gölge
    görünüm olmayan (ham) bağlantıda da yalnız izinli firmanın satırı döner."""
    from app.database import firma_kapsami_ayarla
    from app.filters import po_filter
    _seed(db_path)
    ham = sqlite3.connect(db_path)

    def say(sql, params):
        return ham.execute(f"SELECT COUNT(*) FROM purchase_orders po WHERE 1=1 {sql}", params).fetchone()[0]
    try:
        assert say(*po_filter(izinli=None)) == 4
        assert say(*po_filter(izinli=frozenset({A}))) == 2
        assert say(*po_filter(2025, izinli=frozenset())) == 0
        assert say(*po_filter(2025, B, izinli=frozenset({A}))) == 0
        firma_kapsami_ayarla({B})
        sql, params = po_filter(2025)
        assert "po.company_id IN (?)" in sql and params == ["2025", B] and say(sql, params) == 2
    finally:
        firma_kapsami_ayarla(None)
        ham.close()


def test_serbest_alan_basligi_yalniz_izinli_kapsamda_dolu_olan(ortam):
    """Başka firmaya özgü serbest alan BAŞLIĞI (değeri yalnız B'de dolu) izleyicide görünmez;
    izinli kapsamda dolu olan başlık görünür (görünüm aşırı süzmüyor)."""
    admin, izleyici = ortam
    iz = {f["key"] for f in izleyici.get("/api/capabilities").json()["fields"]}
    ad = {f["key"] for f in admin.get("/api/capabilities").json()["fields"]}
    assert "serbest" in iz and "po_serbest" in iz
    assert "gizli_b_alan" not in iz and "p_serbest" not in iz and "q" not in iz
    assert {"gizli_b_alan", "p_serbest", "q"} <= ad
    assert izleyici.get("/api/analytics/breakdown", params={"dim": "alan:gizli_b_alan"}).status_code == 400
    wb = openpyxl.load_workbook(io.BytesIO(izleyici.get("/api/export/orders.xlsx").content))
    baslik = [c.value for c in wb["Siparişler"][1]]
    assert "Serbest Alan" in baslik and "GIZLI-B-BASLIK" not in baslik
    wb = openpyxl.load_workbook(io.BytesIO(admin.get("/api/export/orders.xlsx").content))
    assert "GIZLI-B-BASLIK" in [c.value for c in wb["Siparişler"][1]]


def test_kategori_agaci_toplu_sayilar_izinli_kapsamda(ortam, db_path):
    admin, izleyici = ortam
    k = sqlite3.connect(db_path)
    k.execute("INSERT INTO settings(key, value) VALUES('category_state', ?)",
              (json.dumps({"keys": {}, "manual": {str(URUN_B): 2, str(URUN_A): 1}, "renamed": []}),))
    k.commit()
    k.close()
    # Tur 32-C (DENETIM-32A bulgu 2): kategori ağacını arayüzde yalnız Ayarlar › Kategoriler okur → uç Ayarlar ekranına
    # bağlı; izleyici (Ayarlar her zaman kapalı) artık hiç okuyamaz (önce: izinli kapsamda sayılar — Tur 3-F)
    r = izleyici.get("/api/categories/")
    assert r.status_code == 403 and r.json()["ekran_kapali"] is True
    ad = admin.get("/api/categories/").json()
    assert ad["manual_assignments"] == 2 and ad["products"] == 3


# ── YAPISAL DETEKTÖR: her /api/** rotası firma kapısından ya da yönetici kapısından geçer ─────
# Kişinin kendi hesabı (veri görmez; /me firma listesini izinli_firmalar'dan kendisi süzer)
# Tur 32-A: ekran kataloğu (veri yok, yalnız ekran adları) ve önizlemeden çıkış (kendi oturumu) da kişisel
KAPISIZ_SERBEST = {"/api/auth/login", "/api/auth/logout", "/api/auth/change-password", "/api/auth/me",
                   "/api/auth/ekranlar", "/api/auth/profil-onizle/cik",
                   # Tur 94-C: ilk açılış kurulumu — oturumsuz, yalnız yerel istek (auth.yerel_istek_mi), tamamsa 409
                   "/api/auth/kurulum",
                   # Tur 94-A: Hakkında — oturumlu, firma verisi yok (ürün adı, sürüm, kaynak SHA)
                   "/api/surum"}


def _bagimliliklar(dep):
    out = [dep.call]
    for s in dep.dependencies:
        out += _bagimliliklar(s)
    return out


def _kapisiz_rotalar(app):
    from app.auth import firma_kapsami, require_admin
    acik = []
    for r in app.routes:
        if not isinstance(r, APIRoute) or not r.path.startswith("/api/") or r.path in KAPISIZ_SERBEST:
            continue
        zincir = _bagimliliklar(r.dependant)
        if firma_kapsami not in zincir and require_admin not in zincir:
            acik.append(f"{sorted(r.methods)} {r.path}")
    return acik


def test_yapisal_her_api_rotasi_firma_ya_da_yonetici_kapisinda():
    """_auth listesi (main.py) olmadan eklenen router burada KIRMIZI olur — rota hangi HTTP
    yöntemiyle olursa olsun, veri ucu firma kapısı (firma_kapsami) ya da require_admin olmadan açılamaz."""
    from app.main import app
    assert len([r for r in app.routes if isinstance(r, APIRoute) and r.path.startswith("/api/")]) >= 60
    assert _kapisiz_rotalar(app) == []


def test_yapisal_detektor_kapisiz_routeri_yakalar():
    """Detektörün kendisi: _auth'suz eklenmiş bir router'ı gerçekten yakalıyor mu."""
    from fastapi import APIRouter, FastAPI
    from app.routers import orders
    deneme = FastAPI()
    deneme.include_router(orders.router, prefix="/api/orders")
    assert "['GET'] /api/orders/" in _kapisiz_rotalar(deneme)


# ── KAPI: taze-göz DÜŞÜK bulguları ─────────────────────────────────────────────

@pytest.mark.parametrize("deger", [f"{B}.0", f"{B}.00", f" {B}", f"+{B}"])
def test_company_id_ondalik_ve_bicim_varyantlari_da_acik_ret(ortam, deger):
    _, izleyici = ortam
    r = izleyici.get("/api/analytics/kpis", params={"company_id": deger})
    assert r.status_code == 403, (deger, r.status_code)


@pytest.mark.parametrize("yontem,yol,govde", [
    ("put", "/api/auth/users/{uid}/firmalar", {"tum": True}),
    ("put", "/api/auth/users/{uid}/firmalar", {}),
    ("post", "/api/auth/users/{uid}/veri-yetkisi/onizleme", {"kurallar": []}),
])
def test_eski_yetki_uclari_kaldirildi_izinleri_silmez(ortam, yontem, yol, govde):
    """Tur 37-C: eski yetki modelinin çağıransız uçları kaldırıldı (404/405); istek izinleri değiştirmez."""
    admin, _ = ortam
    uid = next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == "izle_a")
    r = getattr(admin, yontem)(yol.format(uid=uid), json=govde)
    assert r.status_code in (404, 405), (yol, r.status_code)
    u = next(u for u in admin.get("/api/auth/users").json() if u["id"] == uid)
    assert u["all_companies"] is False and u["firmalar"] == [A]
    from app.main import app
    assert not [r.path for r in app.routes if isinstance(r, APIRoute)
                and r.path in ("/api/auth/users/{uid}/firmalar", "/api/auth/users/{uid}/veri-yetkisi/onizleme")]


# ── SÜTUN BAZLI VERİ YETKİSİ (Tur 5 F) — aynı gezgin, kural dışı + boş değerli kayıtlar ─────────────────────
SUP_S, URUN_S = 4, 4                  # yalnız gizli (kural dışı) siparişlerde geçen tedarikçi / ürün
PO_S_TIP, PO_S_BOS = 5, 6             # A firmasında: evrak tipi başka / evrak tipi BOŞ (talep eden de uyumsuz)
KALEM_S = (5, 6)
# Senaryo 2'de firma yetkisi YOK (tüm firmalar): B firmasının ADI meşru görünür → genel "GIZLI-B" yerine
# kayda özgü işaretler (firma adı hariç her B/gizli değer).
ISARETLER_TUM_FIRMA = ["GIZLI-B-TEDARIKCI", "GIZLI-B-KOD", "GIZLI-B-URUN", "GIZLI-B-KATEGORI", "GIZLI-B-EXTRA",
                       "GIZLI-B-BASLIK", "GIZLI-B-TIP", "GIZLI-B-VADE", "GIZLI-B-ODEME", "GIZLI-B-ONAY",
                       "GIZLI-B-RFQ", "GIZLI-B-TALEPCI", "GIZLI-B-IRS", "GIZLI-B-CARI", "GIZLI-B-TEKLIF",
                       "GIZLI-B-BOLUM", "GIZLI-B-NOT", "GIZLI-B-S", "B-SIPARIS-9999", "B-SIPARIS-9998",
                       "9999999999", "777777", "S-SIPARIS-"]   # Tur 49-Y2: B-TALEP-7 teklif grubunda meşru (fikstür notu)


def _seed_sutun(db_path):
    _seed(db_path)
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES
            ({SUP_S}, 'GIZLI-B-S-TEDARIKCI', '9999999998', 'GIZLI-B-S-KOD');
        INSERT INTO products(id, code, name, category_id, unit, extra) VALUES
            ({URUN_S}, 'GIZLI-B-S-URUNKODU', 'GIZLI-B-S-URUN', 1, 'AD', NULL);
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date,
            order_type, payment_terms, payment_method, currency, exchange_rate, source, approval_info,
            internal_req_no, rfq_no, requestor, extra) VALUES
            ({PO_S_TIP}, 'S-SIPARIS-1', {A}, {SUP_S}, '2025-02-25', '2025-03-01', 'GIZLI-B-S-TIP', 'GIZLI-B-S-VADE',
             'GIZLI-B-S-ODEME', 'TRY', 1.0, 'SA', '1 - GIZLI-B-S-ONAYCI / 02.03.2025 10:00:00', NULL, NULL, NULL,
             '{{"po_serbest":"GIZLI-B-S-EXTRA"}}'),
            ({PO_S_BOS}, 'S-SIPARIS-2', {A}, {SUP_ORTAK}, '2025-03-25', '2025-04-01', '  ', '30 GUN', 'HAVALE',
             'TRY', 1.0, 'SA', 'GIZLI-B-S-ONAY', NULL, NULL, 'GIZLI-B-S-TALEPCI', NULL);
        INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax,
            amount_incl_tax, delivery_status, invoice_status, received_qty, stock_entry_date, waybill_no,
            invoice_date, req_no, rfq_no, extra) VALUES
            ({KALEM_S[0]}, {PO_S_TIP}, {URUN_S}, 1, 'AD', 777777.77, 777777.77, 777777.77, 'OK', 'OK', 1,
             '2025-03-05', 'GIZLI-B-S-IRS', '2025-03-06', NULL, NULL, '{{"serbest":"GIZLI-B-S-EXTRA"}}'),
            ({KALEM_S[1]}, {PO_S_BOS}, {URUN_ORTAK}, 1, 'AD', 777777.77, 777777.77, 777777.77, 'Hiç', 'OK', 0,
             NULL, 'GIZLI-B-S-IRS2', '2025-04-06', NULL, NULL, NULL);
    """)
    c.commit()
    c.close()


def _kural_ver(admin, uid, kurallar, beklenen=200):
    """Kullanıcının ÖZEL kapsam profilinin kurallarını TOPTAN değiştirir (firma + ekranlar aynen kalır). Tur 35-A: eski
    `PUT /users/{uid}/veri-yetkisi` kaldırıldı; aynı iş profil düzenlemesiyle (`PUT /api/auth/profiller/{id}`)."""
    u = next(x for x in admin.get("/api/auth/users").json() if x["id"] == uid)
    assert u["profil"]["tur"] == "ozel", u["profil"]
    pid = u["profil"]["id"]
    p = admin.get(f"/api/auth/profiller/{pid}").json()
    r = admin.put(f"/api/auth/profiller/{pid}", json={
        "ad": p["ad"], "aciklama": p.get("aciklama"), "tum_firmalar": p["tum_firmalar"],
        "firmalar": [f["id"] for f in p["firmalar"]], "kurallar": kurallar,
        "ekranlar": list(p["ekranlar"]) + list(p["ozel_anahtarlar"])})
    if beklenen is not None:
        assert r.status_code == beklenen, r.text
    return r


def _sutun_izleyici(admin_client, db_path, ad, firmalar, tum, kurallar):
    _seed_sutun(db_path)
    uid = _izleyici_ac(admin_client, ad, firmalar, tum=tum)
    _kural_ver(admin_client, uid, kurallar)
    from app.main import app
    c = TestClient(app)
    _giris(c, ad, "Gecici-1234", "Sutun-Izleyici-26")
    _listeleri_kur(admin_client, c)
    return c


def _yol_sutun_firma_a(ad):
    """Senaryo 1 (firma A + evrak tipi): gizli siparişler B listesine eklenir. Tur 49-Y2 (karar C): teklif/talepte sipariş
    tipi alanı yok → kural onlara girmez; A'nın teklif grubu ve talebi görünür, B'ninki firma yetkisiyle gizli."""
    if ad == "key":
        return [_anahtar(A, "A-TALEP-1", URUN_A)], [_anahtar(B, "B-TALEP-7", URUN_B)]
    if ad == "req_id":                  # T36B talep çekmecesi: 1 A (görünür), 2 B (firma yetkisi → 404)
        return [1], [2]
    a, b = _yol_degerleri(ad)
    if ad.endswith("order_id"):
        return a, b + [PO_S_TIP, PO_S_BOS]
    if ad.endswith("supplier_id"):
        return a, b + [SUP_S]
    if ad.endswith("product_id"):
        return a, b + [URUN_S]
    if ad == "item_id":
        return a, b + list(KALEM_S)
    return a, b


def _yol_sutun_tum_firma(ad):
    """Senaryo 2 (tüm firmalar + talep eden): firma B'nin kendisi yetkili (siparişi görünmez) → firma yolu A listesinde.
    Tur 49-Y2 (karar C): teklif tablosunda kural alanı yok → B'nin teklif grubu (tüm firma yetkisi) GÖRÜNÜR (fikstürde
    işaretsizleştirildi, ortak ürün); talep eden talepte VAR → B-TALEP-7 (talep eden GIZLI-B-TALEPCI) gizli."""
    if ad == "company_id":
        return [A, B], []
    if ad == "key":
        return [_anahtar(A, "A-TALEP-1", URUN_A), _anahtar(B, "B-TALEP-7", URUN_ORTAK)], [_anahtar(B, "B-TALEP-7", URUN_B)]
    return _yol_sutun_firma_a(ad)


@pytest.fixture
def sutun_firma_a(admin_client, db_path):
    return admin_client, _sutun_izleyici(admin_client, db_path, "sutun_a", [A], False,
                                         [{"field": "evrak_tipi", "values": ["PO001"]}])


@pytest.fixture
def sutun_tum_firma(admin_client, db_path):
    # İKİ kural (VE): B'nin PO001 siparişi (PO_B_ORTAK) evrak tipine uyar ama talep edene uymaz — kurallar VEYA ile
    # birleşseydi sızardı (mutasyon M5 detektörün kendisinde kırmızı).
    c = _sutun_izleyici(admin_client, db_path, "sutun_tum", None, True,
                        [{"field": "talep_eden", "values": ["Ali"]}, {"field": "evrak_tipi", "values": ["PO001"]}])
    # Tur 49-Y2 (karar C): tüm firma yetkili izleyici B'nin TEKLİFLERİNİ meşru görür (teklifte kural alanı yok). İşaretler
    # sipariş/talep/cari gizliliğini ölçsün diye B teklifleri işaretsizleştirilir: ortak tedarikçi + ortak ürün + küçük
    # fiyat (B'ye özgü tedarikçi/ürün/kategori yalnız gizli sipariş ve caride kalır). Talep no B-TALEP-7 teklif grubunda
    # meşru görünür → ISARETLER_TUM_FIRMA'da değil (talep gizliliği GIZLI-B-BOLUM/NOT/TALEPCI ile ölçülür).
    b_teklif_isaretsiz(db_path)
    return admin_client, c


def b_teklif_isaretsiz(db_path, talep=False):
    """Tur 49-Y2 (karar C): tüm firma yetkili kurallı izleyicide B'nin teklifi (ve `talep`=True ise talebi — talepte
    karşılığı olan kural yoksa) MEŞRU görünür; işaretler sipariş/cari gizliliğini ölçsün diye bu kayıtlar ortak
    tedarikçi/ürün ve işaretsiz metinle yeniden yazılır."""
    h = sqlite3.connect(db_path)
    h.execute(f"UPDATE quotes SET supplier_id={SUP_ORTAK}, product_id={URUN_ORTAK}, price=50 + id, rfq_no='B-RFQ', "
              f"notes='b-teklif', extra=NULL WHERE company_id={B}")
    if talep:
        h.execute(f"UPDATE requisitions SET product_id={URUN_ORTAK}, requestor='b-talepci', dept='b-bolum', "
                  f"notes='b-not' WHERE company_id={B}")
    h.commit()
    h.close()


def test_detektor_sutun_yetkisi_firma_ve_evrak_tipi_hicbir_uc_sizdirmaz(sutun_firma_a):
    _, izleyici = sutun_firma_a
    _detektor_gez_ve_denetle(izleyici, _yol_sutun_firma_a)


TESIS_A, TESIS_B = 100, 200
TESIS_A_AD, TESIS_B_AD = "A-TESIS-AD", "GIZLI-B-TESIS"
TESISLI_TEKLIF = {"taban": "teklif", "gruplar": ["tesis"]}


def teklif_tesis_kapisi_ac(db_path):
    """Tesis kapısı yalnız bu girdiyi koşan testte açılır (genel gezgin kapı kapalı kalır): `boyut_acik` iki koşul —
    ayar + atanmış kalem. Her firmanın kalemleri kendi tesisine, B'nin teklifleri B tesisine, A'nın tek teklifi A tesisine
    atanır; A'nın öteki teklifi atanmamış kovayı sınar."""
    h = sqlite3.connect(db_path)
    h.executemany("INSERT OR IGNORE INTO tesisler(id, company_id, tesis_kodu, tesis_anahtari, ad_panel) "
                  "VALUES(?, ?, '01', '01', ?)", ((TESIS_A, A, TESIS_A_AD), (TESIS_B, B, TESIS_B_AD)))
    for firma, tesis in ((A, TESIS_A), (B, TESIS_B)):
        h.execute("UPDATE order_items SET tesis_id = ? WHERE order_id IN "
                  "(SELECT id FROM purchase_orders WHERE company_id = ?)", (tesis, firma))
    h.execute("UPDATE quotes SET tesis_id = ? WHERE company_id = ?", (TESIS_B, B))
    h.execute("UPDATE quotes SET tesis_id = ? WHERE id = (SELECT MIN(id) FROM quotes WHERE company_id = ?)", (TESIS_A, A))
    h.execute("INSERT INTO settings(key, value) VALUES('tesis_boyutu', 'acik') "
              "ON CONFLICT(key) DO UPDATE SET value = 'acik'")
    h.commit()
    h.close()


def _teklif_tesis_gez(istemci, isaretler=None):
    """`?tanim=` alan her yol parametresiz uç, teklif tabanı tesis grubuyla: gezilir (400 geçmez) ve işaret taşımaz."""
    yollar = [p for p, yol_adlari, adlar in _get_rotalari() if "tanim" in adlar and not yol_adlari]
    assert {"/api/raporlar/calistir", "/api/raporlar/excel"} <= set(yollar)
    for yol in yollar:
        r = istemci.get(yol, params={"tanim": json.dumps(TESISLI_TEKLIF)})
        assert r.status_code == 200, (yol, r.text[:300])
        assert _sizinti(r, isaretler) == [], yol


def test_detektor_teklif_tesis_grubu_kapi_acikken_sizdirmaz(ortam, db_path):
    """Kapı açık: A izleyicisi yalnız A'nın teklif tesislerini görür (B tesisinin adı, B teklifi, B tutarı yok); B firması ve
    B tesisi süzgeci B verisi getirmez. Yönetici aynı tanımla B tesisini görür: detektör kör değil."""
    admin, izleyici = ortam
    teklif_tesis_kapisi_ac(db_path)
    _teklif_tesis_gez(izleyici)
    b = izleyici.get("/api/raporlar/calistir", params={"tanim": json.dumps(TESISLI_TEKLIF)}).json()
    h = sqlite3.connect(db_path)
    a_teklif, tum_teklif = h.execute(f"SELECT SUM(company_id = {A}), COUNT(*) FROM quotes").fetchone()
    h.close()
    satirlar = json.dumps(b["satirlar"], ensure_ascii=False)
    assert TESIS_A_AD in satirlar and "Tesis atanmamış" in satirlar, satirlar
    assert b["toplam"]["kalem"] == a_teklif, b["toplam"]
    y = admin.get("/api/raporlar/calistir", params={"tanim": json.dumps(TESISLI_TEKLIF)}).json()
    assert TESIS_B_AD in json.dumps(y["satirlar"], ensure_ascii=False), y["satirlar"]
    assert y["toplam"]["kalem"] == tum_teklif and tum_teklif > a_teklif, y["toplam"]
    for suzgec, kod in (({"firma": B}, (400,)), ({"f": [f"tesis:{TESIS_B}"]}, (200, 400))):
        r = izleyici.get("/api/raporlar/calistir", params={"tanim": json.dumps({**TESISLI_TEKLIF, "suzgec": suzgec})})
        assert r.status_code in kod, (suzgec, r.status_code)
        assert _sizinti(r) == [], suzgec        # B tesisinin adı GIZLI-B işaretini taşır


def test_detektor_teklif_tesis_grubu_tum_firma_kurali_kapsam_disi(kapali_tablolar, sutun_tum_firma, db_path):
    """Tüm firma + talep eden kuralı, kapı açık: teklif raporu kapsam dışı; satır yok, B tesisinin adı hiçbir uçta yok."""
    _, izleyici = sutun_tum_firma
    teklif_tesis_kapisi_ac(db_path)
    _teklif_tesis_gez(izleyici, ISARETLER_TUM_FIRMA + [TESIS_B_AD])
    b = izleyici.get("/api/raporlar/calistir", params={"tanim": json.dumps(TESISLI_TEKLIF)}).json()
    assert b["kapsam_disi"]["tur"] == "teklif" and b["satirlar"] == [], b


def test_detektor_sutun_kurali_teklif_raporu_kapsam_disi_sifir_degil(kapali_tablolar, sutun_firma_a, db_path):
    """Kural altında her teklif tanımı: açık `kapsam_disi` (teklif) + tüm sayılar None — "0 teklif" iddia edilmez;
    Excel'i kapsam dışı notunu taşır. İzinsiz firma süzgeci 400 (varlık sızmaz)."""
    _, izleyici = sutun_firma_a
    for t in [x for x in RAPOR_TANIMLARI if x.get("taban") == "teklif"]:
        if "tesis" in t.get("gruplar", []):     # yalnız bu girdi kapıyı açar (dar kapsam): tesis grubu gerçekten koşsun
            teklif_tesis_kapisi_ac(db_path)
        r = izleyici.get("/api/raporlar/calistir", params={"tanim": json.dumps(t)})
        if t.get("suzgec", {}).get("firma") == B:
            assert r.status_code == 400, r.text
            continue
        b = r.json()
        assert b["kapsam_disi"]["tur"] == "teklif", t
        assert set(b["toplam"]["degerler"].values()) == {None} and b["toplam"]["kalem"] is None, t
        e = izleyici.get("/api/raporlar/excel", params={"tanim": json.dumps(t)})
        notlar = " ".join(str(v) for row in openpyxl.load_workbook(io.BytesIO(e.content))["Dayanak"].iter_rows(
            values_only=True) for v in row if v)
        assert "kapsamıyor" in notlar and "0 değil" in notlar, t


def test_detektor_sutun_yetkisi_tum_firma_ve_talep_eden_hicbir_uc_sizdirmaz(sutun_tum_firma):
    _, izleyici = sutun_tum_firma
    _detektor_gez_ve_denetle(izleyici, _yol_sutun_tum_firma, ISARETLER_TUM_FIRMA)


# ── Tur 49-Z (DOĞRULAMA-49Y2 SARI-2): GÖRÜNEN talep/teklif → kural DIŞI sipariş (karar C'nin açtığı saldırı yüzeyi) ──
# Sipariş tipi kurallı izleyici (firma A + PO001): A'da görünen talep + iki teklif, tipi kural dışı PO_S_TIP'e bağlanır.
# Gezgin tüm GET uçlarını dolaşır → kural dışı siparişin no / tutar / tedarikçi / ürün / tip / vade / irsaliye değerleri
# (S-SIPARIS-1, 777777, GIZLI-B-S-…) hiçbir yanıtta yok; durum "Siparişe döndü · yetki dışı" (Bekliyor / bağlantı yok
# DEĞİL — KAPI kararı b), dönüş günü yöneticininkiyle aynı.
TALEP_S = "A-TALEP-S"
REQ_S = 3
KALEM_S_ORTAK = 7


def gorunen_talep_teklif_kural_disi_siparise(db_path):
    """Tohum eki: talep A-TALEP-S (A, ortak ürün, talep eden Ali, TRY — kural talebe girmez, görünür) + A'da ortak üründe
    iki teklif (SUP_A / SUP_ORTAK, dahili no A-TALEP-S — görünür). Kural dışı PO_S_TIP'in kalemi talep no + dahili no
    taşır; teklif bağı (aynı ürün) için siparişe ortak üründe ikinci kalem (tutar 777777 — işaret + ESIK)."""
    h = sqlite3.connect(db_path)
    h.executescript(f"""
        INSERT INTO requisitions(id, req_no, company_id, product_id, quantity, unit, request_date, requestor, dept,
            req_type, notes, currency) VALUES
            ({REQ_S}, '{TALEP_S}', {A}, {URUN_ORTAK}, 1, 'AD', '2025-02-20', 'Ali', 'Uretim', 'Normal', 'not s', 'TRY');
        INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit,
            currency, quote_date, notes, extra) VALUES
            ('A-RFQ-S', '{TALEP_S}', {SUP_A}, {A}, {URUN_ORTAK}, 55, 1, 'AD', 'TRY', '2025-02-21', 'a', NULL),
            ('A-RFQ-S', '{TALEP_S}', {SUP_ORTAK}, {A}, {URUN_ORTAK}, 60, 1, 'AD', 'TRY', '2025-02-22', 'a', NULL);
        UPDATE order_items SET req_no = '{TALEP_S}', internal_req_no = '{TALEP_S}' WHERE id = {KALEM_S[0]};
        INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax,
            amount_incl_tax, delivery_status, invoice_status, received_qty, waybill_no, req_no, internal_req_no) VALUES
            ({KALEM_S_ORTAK}, {PO_S_TIP}, {URUN_ORTAK}, 1, 'AD', 777777.77, 777777.77, 777777.77, 'OK', 'OK', 1,
             'GIZLI-B-S-IRS3', '{TALEP_S}', '{TALEP_S}');
    """)
    h.commit()
    h.close()


def _yol_sutun_bagli(ad):
    """Senaryo 1 + görünen talep/teklif: talep 3 ve A-TALEP-S teklif grubu A listesinde (görünür)."""
    a, b = _yol_sutun_firma_a(ad)
    if ad == "req_id":
        return a + [REQ_S], b
    if ad == "key":
        return a + [_anahtar(A, TALEP_S, URUN_ORTAK)], b
    if ad == "item_id":
        return a, b + [KALEM_S_ORTAK]
    return a, b


@pytest.fixture
def sutun_bagli(admin_client, db_path):
    admin, izleyici = admin_client, _sutun_izleyici(admin_client, db_path, "sutun_bagli", [A], False,
                                                    [{"field": "evrak_tipi", "values": ["PO001"]}])
    gorunen_talep_teklif_kural_disi_siparise(db_path)
    return admin, izleyici


def _talep_satiri(c):
    r = c.get("/api/talepler/", params={"search": TALEP_S})
    assert r.status_code == 200, r.text
    satir = [x for x in r.json()["data"] if x["talep_no"] == TALEP_S]
    assert len(satir) == 1, r.json()
    return satir[0]


def test_detektor_gorunen_talep_teklif_kural_disi_siparis_hicbir_uc_sizdirmaz(sutun_bagli):
    _, izleyici = sutun_bagli
    _detektor_gez_ve_denetle(izleyici, _yol_sutun_bagli)


def test_gorunen_talep_teklif_kural_disi_siparis_durumu_yetki_disi(sutun_bagli):
    """KAPI kararı b: durum + gün tüm siparişlerden (VAR/YOK + dönüş tarihi), sipariş ayrıntısı yok, tıklama yok."""
    admin, izleyici = sutun_bagli
    # tohum kör değil: yönetici siparişi görür
    ya = _talep_satiri(admin)
    assert ya["durum"] == "siparise_dondu" and ya["siparis_no"] == "S-SIPARIS-1", ya
    assert ya["bekleme_gun"] is not None
    # liste: Bekliyor DEĞİL; no/kimlik/sayı yok; bekleme günü yöneticininkiyle aynı (dönüş tarihinden)
    yi = _talep_satiri(izleyici)
    assert yi["durum"] == "siparise_dondu_yetki_disi", yi
    assert yi["siparis_no"] is None and yi["siparis_id"] is None and yi["siparis_sayisi"] == 0, yi
    assert yi["bekleme_gun"] == ya["bekleme_gun"] and yi["ilk_siparis_tarihi"] == ya["ilk_siparis_tarihi"], (yi, ya)
    # tablo süzgeci: yeni durum değeriyle süzülür
    r = izleyici.get("/api/talepler/", params={"tf": "durum:esit:siparise_dondu_yetki_disi"})
    if r.status_code == 200:
        assert [x["talep_no"] for x in r.json()["data"]] == [TALEP_S], r.json()
    # çekmece: sipariş listesi boş, VAR/YOK + gün; teklifler (görünür veri) yok — bağ siparişten kurulur
    ca = admin.get(f"/api/talepler/{REQ_S}").json()
    ci = izleyici.get(f"/api/talepler/{REQ_S}")
    assert ci.status_code == 200, ci.text
    ci = ci.json()
    assert ci["ozet"]["yetki_disi_siparis"] is True and ci["ozet"]["siparis"] == 0, ci["ozet"]
    assert all(g["siparisler"] == [] for g in ci["siparis_gruplari"]), ci["siparis_gruplari"]
    assert ci["yetki_disi"]["deger"] == "siparise_dondu_yetki_disi", ci["yetki_disi"]
    assert ci["ozet"]["talepten_siparise_gun"] == ca["ozet"]["talepten_siparise_gun"] is not None, (ci["ozet"], ca["ozet"])
    assert ca["ozet"]["yetki_disi_siparis"] is False and ca["yetki_disi"] is None
    # teklif grubu: "bağlantı yok" DEĞİL; kazanan/sipariş kimliği yok
    key = _anahtar(A, TALEP_S, URUN_ORTAK)
    ga = admin.get(f"/api/quotes/comparisons/{key}").json()
    gi = izleyici.get(f"/api/quotes/comparisons/{key}")
    assert gi.status_code == 200, gi.text
    gi = gi.json()
    ga_g = ga.get("group", ga)
    gi_g = gi.get("group", gi)
    assert ga_g["link_status"] != "no_order", ga_g["link_status"]
    assert gi_g["link_status"] == "yetki_disi" and gi_g["overpaid_status"] in ("yetki_disi", "no_comparable_quote"), gi_g
    assert gi_g["winner"] is None, gi_g["winner"]
    liste = izleyici.get("/api/quotes/comparisons", params={"search": TALEP_S}).json()
    grup = [g for g in liste["data"] if g["key"] == key]
    assert grup and grup[0]["link_status"] == "yetki_disi", liste["data"]
    assert izleyici.get("/api/quotes/summary").json().get("groups_yetki_disi") == 1
    # ekip talepçi dönüşümü: sayı TÜM siparişlerden (Ali: 2 talep, ikisi de döndü)
    _kisi_iznini_ac(admin)
    def donusum(c):
        k = c.get("/api/ekip/ozet", params={"rol": "talepci"}).json()["kisiler"]
        return {x["ad"]: x["kpi"].get("donusum_pct") for x in k if x["ad"] == "Ali"}
    da = donusum(admin)
    assert da.get("Ali") == 100, da                                  # Ali'nin 2 talebi de siparişe döndü
    assert donusum(izleyici) == da, (donusum(izleyici), da)



def test_detektor_sutun_yetkisi_ekip_kisi_izni_acikken_sizdirmaz(sutun_firma_a):
    """Tur 31-C: sütun kurallı izleyici + kişi izni: kural dışı siparişin satınalmacısı/onaycısı (GIZLI-B-S-…) ve
    tutarı Ekip uçlarından sızmaz."""
    admin, izleyici = sutun_firma_a
    _kisi_iznini_ac(admin)
    _detektor_gez_ve_denetle(izleyici, _yol_sutun_firma_a)
    adlar = {k["ad"] for k in admin.get("/api/ekip/ozet", params={"rol": "onayci"}).json()["kisiler"]}
    assert "GIZLI-B-S-ONAYCI" in adlar, adlar                         # yönetici görür: tohum kör değil

def test_detektor_sutun_admin_gizli_kayitlari_gorur(sutun_firma_a):
    """Detektör körleşmemiş: yönetici aynı tohumda gizli (kural dışı + boş) kayıtların işaretlerini BULUR."""
    admin, _ = sutun_firma_a
    bulunan = set()
    for _p, _y, url, q, r, _b, _v in _gez(admin, _yol_sutun_firma_a):
        if r.status_code == 200:
            metin, _ = _metin_ve_sayilar(r)
            bulunan |= {m for m in ["GIZLI-B-S-TIP", "GIZLI-B-S-TALEPCI", "S-SIPARIS-2", "GIZLI-B-S-TEDARIKCI"]
                        if m in metin}
    assert bulunan == {"GIZLI-B-S-TIP", "GIZLI-B-S-TALEPCI", "S-SIPARIS-2", "GIZLI-B-S-TEDARIKCI"}, bulunan


def test_sutun_yetkisi_toplamlar_yalniz_kural_ici(sutun_firma_a):
    """VE birleşimi: firma A VE evrak tipi PO001 → yalnız A'nın iki PO001 siparişi (1500); tüm firma VE talep eden
    Ali → aynı iki sipariş. Boş değerli sipariş (PO_S_BOS) ikisinde de yok."""
    admin, iz1 = sutun_firma_a
    uid = _izleyici_ac(admin, "sutun_tum2", tum=True)
    _kural_ver(admin, uid, [{"field": "talep_eden", "values": ["Ali"]}])
    from app.main import app
    iz2 = TestClient(app)
    _giris(iz2, "sutun_tum2", "Gecici-1234", "Sutun-Izleyici-26")
    for iz in (iz1, iz2):
        k = iz.get("/api/analytics/kpis").json()
        assert k["order_count"] == 2 and k["total_spend"] == 1500.0
        ids = {o["id"] for o in iz.get("/api/orders/", params={"page_size": 100}).json()["data"]}
        assert ids == {PO_A1, PO_A2}
        assert iz.get(f"/api/orders/{PO_S_BOS}").status_code == 404
        # Tur 49-Y2 (karar C): teklifte sipariş tipi / talep eden alanı yok → A'nın teklif grubu görünür
        assert iz.get(f"/api/quotes/comparisons/{_anahtar(A, 'A-TALEP-1', URUN_A)}").status_code == 200


def test_po_filter_sutun_yetkisini_her_zaman_uygular(client, db_path):
    """İkinci kilit: po_filter sütun kuralını (verilmezse isteğinkini) HER ZAMAN uygular — gölge görünüm olmayan
    ham bağlantıda da yalnız kural içi siparişler; teklif takma adında (`q`) kural varken hiçbir satır."""
    from app.database import sutun_kapsami_ayarla
    from app.filters import po_filter
    _seed_sutun(db_path)
    ham = sqlite3.connect(db_path)

    def say(sql, params, tablo="purchase_orders po"):
        return ham.execute(f"SELECT COUNT(*) FROM {tablo} WHERE 1=1 {sql}", params).fetchone()[0]
    try:
        assert say(*po_filter(izinli=None, sutun=())) == 6
        assert say(*po_filter(izinli=None, sutun=(("evrak_tipi", ("PO001",)),))) == 3
        assert say(*po_filter(izinli=frozenset({A}), sutun=(("evrak_tipi", ("PO001",)),))) == 2
        assert say(*po_filter(izinli=None, sutun=(("evrak_tipi", ()),))) == 0          # boş küme → hiçbir satır
        assert say(*po_filter(izinli=None, sutun=(("firma_kodu", ("A01",)),))) == 0    # izinsiz alan → fail-closed
        # Tur 49-Y2 (karar C): teklif takma adında yalnız teklifte karşılığı olan kural (sipariş tipi girmez, para birimi girer)
        tum_teklif = say("", [], "quotes q")
        assert tum_teklif > 0 and say(*po_filter(alias="q", izinli=None, sutun=(("evrak_tipi", ("PO001",)),)),
                                      "quotes q") == tum_teklif
        assert say(*po_filter(alias="q", izinli=None, sutun=(("para_birimi", ("USD",)),)), "quotes q") == 0
        assert say(*po_filter(alias="q", izinli=None, sutun=(("para_birimi", ("TL",)),)), "quotes q") == tum_teklif
        sutun_kapsami_ayarla([("talep_eden", ["Ali"])])
        sql, params = po_filter()
        assert say(sql, params) == 2
    finally:
        sutun_kapsami_ayarla(())
        ham.close()


# ── Kapsam dışı kayıt "yok" diye iddia edilmez (Tur 5 F denetim B1/B2) ─────────────────────────────────────
# Sütun kuralı teklif/talep/cari kayıtlarını gizler; yokluğu "Teklif alınmadı / %100 teklifsiz / 0 teklif" diye
# yazılırsa pano yalan söyler (gerçek kopyada sipariş 459: 2 teklif vardı, izleyiciye "teklif yok" dendi).
# Tohumda PO_A1'in talep no'su (A-TALEP-1) iki A teklifine bağlı → aynı durumun uydurma eşi.
_KAPSAM_METNI = re.compile(r"teklif|cari", re.IGNORECASE)


def _icgoru_satirlari(govde):
    return [i for i in (govde.get("items") or []) if isinstance(i, dict) and "status" in i and "key" in i] \
        if isinstance(govde, dict) else []


def test_detektor_kapsam_disi_kayit_yoklugu_iddia_edilmez(kapali_tablolar, sutun_firma_a):
    """Her GET ucu (rota listesi uygulamadan → yeni uç otomatik) gezilir: teklif/cari'ye değinen içgörü satırı
    ya 'kapsam dışı' nedeniyle hesaplanamaz olur ya da hiç değinmez; /api/quotes/* uçları açık `kapsam_disi`
    durumu taşır (boş liste + 0 değil); her Excel'in Dayanak sayfası kapsam dışı türleri yazar."""
    from app.auth import KAPSAM_DISI_NEDEN
    _, izleyici = sutun_firma_a
    nedenler = set(KAPSAM_DISI_NEDEN.values())
    iddia, sessiz, excel_notsuz, icgoru_n = [], [], [], 0
    for path, _y, url, q, r, _b, _v in _gez(izleyici, _yol_sutun_firma_a):
        if r.status_code != 200:
            continue
        ct = r.headers.get("content-type", "")
        if "spreadsheetml" in ct:
            wb = openpyxl.load_workbook(io.BytesIO(r.content))
            satirlar = [row for row in wb["Dayanak"].iter_rows(values_only=True)]
            if not any(row[0] == "Veri yetkisi" and "kapsam dışı: teklif, talep, cari" in str(row[1])
                       for row in satirlar):
                excel_notsuz.append(url)
            continue
        if "json" not in ct:
            continue
        govde = r.json()
        for i in _icgoru_satirlari(govde):
            icgoru_n += 1
            metin = " ".join(str(x) for x in (i.get("sentence"), i.get("reason"), (i.get("basis") or {}).get("text")))
            if not _KAPSAM_METNI.search(metin):
                continue
            if i["status"] != "hesaplanamaz" or i["reason"] not in nedenler:
                iddia.append(f"{url}: {i['key']} [{i['status']}] {i['sentence']} / {i['reason']}")
        if path.startswith("/api/quotes/"):
            kd = govde.get("kapsam_disi") if isinstance(govde, dict) else None
            if not kd or kd.get("tur") != "teklif":
                sessiz.append(f"{url} {q}")
            elif any(govde.get(k) == 0 for k in ("total", "total_groups", "groups_overpaid_positive")):
                sessiz.append(f"{url} {q}: kapsam dışıyken 0 sayısı")
    assert icgoru_n >= 20, "içgörü uçları gezilmedi"
    assert iddia == [], "KAPSAM DIŞI KAYDIN YOKLUĞU İDDİA EDİLDİ: " + "; ".join(iddia)
    assert sessiz == [], "teklif ucu sessiz boş döndü: " + "; ".join(sessiz)
    assert excel_notsuz == [], "Excel Dayanak sayfasında veri yetkisi notu yok: " + "; ".join(excel_notsuz)


def test_siparis_teklifi_varken_kisitli_kullaniciya_teklif_yok_denmez(kapali_tablolar, sutun_firma_a):
    """Sipariş 459 eşi: yönetici 2 teklif görür; evrak tipi kısıtlı izleyici 'Teklif alınmadı' DEĞİL, kapsam dışı
    görür. Firma payı: yönetici %100 değil; izleyiciye '%100 teklifsiz' denmez. Tasarruf ucu açık kapsam dışı."""
    admin, izleyici = sutun_firma_a

    def satir(c, url, key):
        r = c.get(url)
        assert r.status_code == 200, r.text
        return next(i for i in r.json()["items"] if i["key"] == key)

    y = satir(admin, f"/api/icgoru/siparis/{PO_A1}", "teklif")
    assert y["status"] == "hesaplandi" and y["value"] == 2
    i = satir(izleyici, f"/api/icgoru/siparis/{PO_A1}", "teklif")
    assert i["status"] == "hesaplanamaz" and "kapsamıyor" in i["reason"] and "alınmadı" not in i["sentence"]
    assert i["value"] is None and i["impact_try"] is None

    y = satir(admin, f"/api/icgoru/firma/{A}", "teklifsiz_pay")
    assert y["status"] == "hesaplandi" and y["value"] < 100
    i = satir(izleyici, f"/api/icgoru/firma/{A}", "teklifsiz_pay")
    assert i["status"] == "hesaplanamaz" and i["value"] is None and "kapsamıyor" in i["reason"]

    for url, key in ((f"/api/icgoru/kalem/1", "teklif"), (f"/api/icgoru/urun/{URUN_A}", "teklif_bandi"),
                     (f"/api/icgoru/tedarikci/{SUP_A}", "teklif_kazanim"),
                     (f"/api/icgoru/tedarikci/{SUP_ORTAK}", "cari_bakiye")):
        i = satir(izleyici, url, key)
        assert i["status"] == "hesaplanamaz" and "kapsamıyor (sütun kuralı)" in i["reason"], (url, i)

    s = izleyici.get("/api/quotes/savings").json()
    assert s["kapsam_disi"]["tur"] == "teklif" and s["total"] is None and s["totals_by_currency"] is None
    s = admin.get("/api/quotes/savings").json()
    assert "kapsam_disi" not in s and s["total"] >= 0


def test_kapsam_disi_tek_kaynak_kural_yoksa_bos():
    from app.auth import KAPSAM_DISI_TURLER, kapsam_disi, kapsam_disi_durumu
    from app.database import gecici_kapsam
    # Tur 49-Y2 (karar C): sipariş tipi teklif/talebi kapatmaz — yalnız cari; tabloyu kapatan geçersiz alan hepsini
    assert kapsam_disi(()) == () and kapsam_disi((("evrak_tipi", ("PO001",)),)) == ("cari",)
    assert kapsam_disi((("eski alan!", ("x",)),)) == KAPSAM_DISI_TURLER
    with gecici_kapsam(None, ()):
        assert kapsam_disi() == () and kapsam_disi_durumu("teklif") is None
    with gecici_kapsam(frozenset({A}), ()):
        assert kapsam_disi() == ()                       # yalnız firma yetkisi teklifleri gizlemez
    with gecici_kapsam(None, [("evrak_tipi", ["PO001"])]):
        assert kapsam_disi_durumu("cari")["neden"] == "veri yetkiniz cari kayıtlarını kapsamıyor (sütun kuralı)"


# ── Son tur (F2-1 · F2-2 · Ş2): teklif/talep/cari DAYANAKLI sayaç ve listeler kural altında 0/boş DÖNMEZ ──────────
# İlke (KAPI): sütun kuralı yüzünden görünmeyen veri "yok / 0 / kapalı / yükleyin" diye iddia edilmez → alan None
# (liste de None) ve yanıtta o türü anan `kapsam_disi` durumu.
# AÇIK LİSTE: (rota kalıbı, JSON yolu) → kayıt türü. Yol: "a.b" iç içe · "a[]" liste elemanları · "a[k=v]" süzgeçli.
KAPSAM_DISI_ALANLARI = {
    ("/api/products/", "counts.tasarruf"): "teklif",
    ("/api/products/", "basis.ozet.top_saving_by_currency"): "teklif",   # ağın yakaladığı (karar cümlesi fırsatı)
    ("/api/capabilities", "basis.bases.teklif.total"): "teklif",
    ("/api/capabilities", "basis.bases.cari.total"): "cari",
    ("/api/capabilities", "basis.standard_fields[base=teklif].filled"): "teklif",
    ("/api/capabilities", "basis.standard_fields[base=cari].filled"): "cari",
    ("/api/capabilities", "fields[base=teklif].filled"): "teklif",
    ("/api/capabilities", "analyses[].requires[base=teklif].filled"): "teklif",
    ("/api/capabilities", "analyses[].requires[base=cari].filled"): "cari",
    ("/api/orders/{order_id}/process", "linked_requisitions"): "talep",
    ("/api/orders/{order_id}", "order.talepler"): "talep",          # T36B: talep no → talep çekmecesi kimlikleri
    ("/api/orders/{order_id}/process", "actual_quotes"): "teklif",
    ("/api/suppliers/{supplier_id}", "balance"): "cari",
    ("/api/suppliers/", "data[].current_balance_tl"): "cari",
    ("/api/quotes/comparisons", "total"): "teklif",
    ("/api/quotes/savings", "total"): "teklif",
    ("/api/quotes/summary", "total_groups"): "teklif",
    # Tur 7: tedarikçi çekmecesi teklif uçları (tek kazanan tanımı)
    ("/api/suppliers/{supplier_id}/teklifler", "total"): "teklif",
    ("/api/suppliers/{supplier_id}/teklifler", "sayac"): "teklif",
    ("/api/suppliers/{supplier_id}/teklifler", "ozet"): "teklif",
    ("/api/suppliers/{supplier_id}/zenginlik", "elenme_farki.medyan_pct"): "teklif",
    ("/api/suppliers/{supplier_id}/zenginlik", "sadakat.olculen"): "teklif",
}
# OTOMATİK AĞ: adı teklif/talep/cari dayanağını ele veren HER anahtar (yeni uç, yeni alan dahil) kural altında 0 / [] /
# {} dönerse kırmızı. Adı bu kalıba uymayan yeni teklif dayanaklı alan AĞDAN KAÇAR → açık listeye eklenmelidir.
_KAPSAM_DISI_AD = re.compile(r"teklif|quote|tasarruf|saving|talep|requisition|cari|balance|ledger|debt|credit|rfq",
                             re.IGNORECASE)
# Adı kalıba uyan ama SİPARİŞ dayanaklı (kural altında da doğru sayı) anahtarlar — (rota, anahtar yolu).
SIPARIS_DAYANAKLI = {
    ("/api/orders/{order_id}/process", "rfq_comparison"),   # aynı rfq no'lu SİPARİŞLER (purchase_orders)
    ("/api/analytics/uyum", "talep_eden.basis.talep_eden"),   # siparişin requestor alanı (purchase_orders), talep dökümü değil
}


def _json_yolu(govde, yol):
    """JSON yolunun değerleri: (bulundu_mu, [değerler]). Liste adımı boşsa bulundu=True, değer yok."""
    adimlar = re.findall(r"([^.\[\]]+)(\[[^\]]*\])?", yol)
    dugumler = [govde]
    for ad, lst in adimlar:
        yeni = []
        for d in dugumler:
            if not isinstance(d, dict) or ad not in d:
                return False, []
            v = d[ad]
            if lst:
                if not isinstance(v, list):
                    return False, []
                suz = lst[1:-1]
                if suz:
                    k, deger = suz.split("=", 1)
                    v = [x for x in v if isinstance(x, dict) and x.get(k) == deger]
                yeni += v
            else:
                yeni.append(v)
        dugumler = yeni
    return True, dugumler


def _kapsam_disi_turleri(govde):
    """Yanıtın herhangi bir yerindeki `kapsam_disi` durumlarının türleri ({tur,neden} ya da {alan: {tur,neden}})."""
    out = set()

    def gez(d):
        if isinstance(d, dict):
            for k, v in d.items():
                if k == "kapsam_disi" and isinstance(v, dict):
                    if "tur" in v:
                        out.add(v["tur"])
                    out.update(x["tur"] for x in v.values() if isinstance(x, dict) and "tur" in x)
                gez(v)
        elif isinstance(d, list):
            for x in d:
                gez(x)
    gez(govde)
    return out


def _sessiz_sifirlar(govde, yol=""):
    """Adı teklif/talep/cari dayanaklı olup 0 / [] / {} dönen anahtarların yolları (liste indeksi '[]')."""
    out = []
    if isinstance(govde, dict):
        for k, v in govde.items():
            p = f"{yol}.{k}" if yol else str(k)
            if (_KAPSAM_DISI_AD.search(str(k)) and not isinstance(v, bool)
                    and (v == 0 or v == [] or v == {}) and v is not None):
                out.append(p)
            out += _sessiz_sifirlar(v, p)
    elif isinstance(govde, list):
        for x in govde:
            out += _sessiz_sifirlar(x, yol + "[]")
    return out


def _kapsam_disi_alanlarini_denetle(izleyici, yol_degerleri):
    sifir, eksik, gorulen = [], [], set()
    for path, _y, url, q, r, _b, _v in _gez(izleyici, yol_degerleri):
        if r.status_code != 200 or "json" not in r.headers.get("content-type", ""):
            continue
        govde = r.json()
        for p in _sessiz_sifirlar(govde):
            if (path, re.sub(r"\[\]", "", p)) not in SIPARIS_DAYANAKLI:
                sifir.append(f"{url} {q}: {p}")
        turler = _kapsam_disi_turleri(govde)
        for (kalip, yol), tur in KAPSAM_DISI_ALANLARI.items():
            if kalip != path:
                continue
            bulundu, degerler = _json_yolu(govde, yol)
            gorulen.add((kalip, yol))
            if not bulundu or any(d is not None for d in degerler) or tur not in turler:
                eksik.append(f"{url} {q}: {yol} = {degerler if bulundu else 'YOK'} · kapsam_disi {sorted(turler)}")
    return sifir, eksik, gorulen


def test_detektor_kapsam_disi_sayac_ve_listeler_sifir_donmez(kapali_tablolar, sutun_firma_a):
    """Her GET ucu gezilir (rota listesi uygulamadan): açık listedeki teklif/talep/cari dayanaklı alanlar kural
    altında None + `kapsam_disi` türü; adı bu dayanağı ele veren hiçbir anahtar 0 / boş liste dönmez."""
    _, izleyici = sutun_firma_a
    sifir, eksik, gorulen = _kapsam_disi_alanlarini_denetle(izleyici, _yol_sutun_firma_a)
    assert gorulen == set(KAPSAM_DISI_ALANLARI), f"açık listedeki uçlar gezilmedi: {set(KAPSAM_DISI_ALANLARI) - gorulen}"
    assert eksik == [], "KAPSAM DIŞI ALAN None + kapsam_disi DEĞİL: " + "; ".join(eksik)
    assert sifir == [], "KAPSAM DIŞI VERİ 0/BOŞ DİYE DÖNDÜ: " + "; ".join(sifir)


def test_kapsam_disi_alanlari_kuralsiz_izleyicide_sayi_ve_kapsam_disi_yok(ortam):
    """Kısıtsız yol DEĞİŞMEZ: aynı alanlar firma-yalnız izleyicide gerçek değer taşır, hiçbir yanıtta `kapsam_disi` yok."""
    _, izleyici = ortam
    bos, dolu = [], []
    for path, _y, url, q, r, b_mi, _v in _gez(izleyici):
        if b_mi or r.status_code != 200 or "json" not in r.headers.get("content-type", ""):
            continue
        govde = r.json()
        if _kapsam_disi_turleri(govde):
            bos.append(f"{url} {q}")
        for (kalip, yol), _tur in KAPSAM_DISI_ALANLARI.items():
            if kalip == path and not q:
                bulundu, degerler = _json_yolu(govde, yol)
                if bulundu and any(d is not None for d in degerler):
                    dolu.append((kalip, yol))
    assert bos == [], "kural yokken kapsam_disi döndü: " + "; ".join(bos)
    # cari bakiyesi olmayan tedarikçide NULL meşru; A izleyicisinin kapsamında teklif serbest alanı yok (liste boş)
    beklenen_dolu = {k for k in KAPSAM_DISI_ALANLARI if k[1] not in ("data[].current_balance_tl", "fields[base=teklif].filled")}
    assert beklenen_dolu <= set(dolu), f"kural yokken değer taşımayan alan: {beklenen_dolu - set(dolu)}"


def test_detektor_kapsam_disi_sayaclar_tum_firma_senaryosu(kapali_tablolar, sutun_tum_firma):
    """Aynı ağ, firma kısıtı olmayan yol (yalnız sütun kuralı) — gölge görünüm başka yoldan kurulur."""
    _, izleyici = sutun_tum_firma
    sifir, eksik, _g = _kapsam_disi_alanlarini_denetle(izleyici, _yol_sutun_tum_firma)
    assert eksik == [] and sifir == [], "; ".join(eksik + sifir)


def test_siparis_yoklugu_kural_altinda_veri_yetkisine_baglanir_kisitsiz_metin_ayni(sutun_tum_firma):
    """Ş1: siparişi görünmeyen firma → kural altında 'veri yetkinizde bu firmanın siparişi yok (sütun kuralı)';
    yönetici (kısıtsız) metni AYNEN eski metin. Hesap değişmez: durum ve kayıt sayısı iki yolda aynı."""
    admin, izleyici = sutun_tum_firma
    FIRMA_C = 3                                        # tohumda siparişi olmayan firma
    y = admin.get(f"/api/icgoru/firma/{FIRMA_C}").json()["items"]
    i = izleyici.get(f"/api/icgoru/firma/{FIRMA_C}").json()["items"]
    assert {r["reason"] for r in y} == {"bu dönemde firmanın siparişi yok — sıfır harcama değildir, %0 yazılmaz"}
    assert all(r["reason"].startswith("veri yetkinizde bu firmanın siparişi yok (sütun kuralı)") for r in i), i
    assert [(r["key"], r["status"], r["basis"]["records"]) for r in y] == [(r["key"], r["status"], r["basis"]["records"]) for r in i]


def test_siparis_yok_yardimcisi_kural_yoksa_eski_metin():
    from app.database import gecici_kapsam
    from app.services.analytics.icgoru import _siparis_yok
    with gecici_kapsam(frozenset({A}), ()):
        assert _siparis_yok("eski", "yeni") == "eski"     # yalnız firma yetkisi: metin değişmez
    with gecici_kapsam(None, [("evrak_tipi", ["PO001"])]):
        assert _siparis_yok("eski", "yeni") == "yeni"


def test_veri_kapsami_ve_urun_tasarrufu_kural_altinda_kapali_degil_kapsam_disi(kapali_tablolar, sutun_firma_a):
    """F2-1/F2-2: kısıtlı izleyicide teklif/cari analizleri 'kapalı · içeri aktar' DEĞİL 'kapsam_disi' (eylemsiz);
    ürün tasarruf sekmesi sayısı None. Yönetici (kısıtsız) aynı uçlarda eski sözleşme: kapalı/açık + sayı."""
    admin, izleyici = sutun_firma_a
    c = izleyici.get("/api/capabilities").json()
    an = {a["key"]: a for a in c["analyses"]}
    for key, tur in (("teklif_karsilastirma", "teklif"), ("cari_bakiye", "cari")):
        assert an[key]["status"] == "kapsam_disi" and an[key]["action"] is None, an[key]
        assert an[key]["kapsam_disi"]["tur"] == tur and "içeri aktar" not in str(an[key]).lower()
    assert c["summary"]["kapsam_disi"] == 2 and an["pareto_abc"]["status"] != "kapsam_disi"
    y = admin.get("/api/capabilities").json()
    assert "kapsam_disi" not in y["summary"] and all(a["status"] != "kapsam_disi" for a in y["analyses"])
    assert y["basis"]["bases"]["teklif"]["total"] > 0 and "kapsam_disi" not in y["basis"]["bases"]["teklif"]

    p = izleyici.get("/api/products/", params={"sekme": "tasarruf"}).json()
    assert p["counts"]["tasarruf"] is None and p["kapsam_disi"]["counts.tasarruf"]["tur"] == "teklif"
    assert isinstance(p["counts"]["tumu"], int)                       # diğer sekmeler sayı taşır
    p = admin.get("/api/products/", params={"sekme": "tasarruf"}).json()
    assert isinstance(p["counts"]["tasarruf"], int) and "kapsam_disi" not in p


def test_entegrasyon_yeni_uclar_kural_altinda_kapsam_disi_der_yok_demez(kapali_tablolar, sutun_firma_a):
    """Tur 5 entegrasyon (E2a/E2b × F): katalog sütunu/analizi, Uyum teklifsiz bantları + talep dökümü, Nakit cari kilidi
    ve Veri kapsamı talep tabanı kural altında 'yok / kilitli · yükle / tablo boş' DEĞİL, kapsam dışı (None + neden).
    Yönetici (kısıtsız) aynı uçlarda eski sözleşme: kapsam_disi hiç yok."""
    admin, izleyici = sutun_firma_a
    kz = izleyici.get("/api/capabilities/katalog").json()
    su = {c["key"]: c for c in kz["sutunlar"]}
    for key, tur in (("teklif", "teklif"), ("talep_dokumu", "talep"), ("tedarikci_bakiye", "cari")):
        c = su[key]
        assert c["durum"] == "kapsam_disi" and c["filled"] is None and c["kapsam_disi"]["tur"] == tur, c
        assert key not in kz["eksik_sutunlar"] and c["oncelik"] is None
    an = {a["key"]: a for a in kz["analizler"]}
    for key in ("teklif_karsilastirma", "tasarruf_bulucu", "cari_bakiye", "talep_donusumu"):
        assert an[key]["durum"] == "kapsam_disi" and an[key]["kapsam_disi"]["neden"].startswith("veri yetkiniz"), an[key]
    assert kz["ozet"]["kapsam_disi"] >= 4 and kz["ozet"]["kilitli"] + kz["ozet"]["kapsam_disi"] + kz["ozet"]["acik"] \
        + kz["ozet"]["kismi"] == kz["ozet"]["toplam"]
    c = izleyici.get("/api/capabilities").json()
    assert c["basis"]["bases"]["talep"]["total"] is None and c["basis"]["bases"]["talep"]["kapsam_disi"]["tur"] == "talep"
    u = izleyici.get("/api/analytics/uyum").json()
    assert u["bantlar"]["status"] == "kilitli" and u["bantlar"]["reason"].startswith("veri yetkiniz teklif")
    assert u["bantlar"]["column"] is None and u["bantlar"]["basis"]["kapsama"]["pct"] is None
    assert u["talep_dokumu"]["satir"] is None and u["talep_dokumu"]["kapsam_disi"]["tur"] == "talep" \
        and "boş" not in u["talep_dokumu"]["reason"]
    n = izleyici.get("/api/analiz/nakit").json()
    cari = [k for k in n["kilitli"] if k["key"] == "cari_bakiye"]
    assert n["cari_kayit"] is None and cari and cari[0]["neden"].startswith("veri yetkiniz cari") and n["kapsam_disi"]["tur"] == "cari"
    p = izleyici.get("/api/analiz/portfoy").json()["kazanim"]
    assert p["satirlar"] is None and p["tedarikci"] is None and p["kapsam_disi"]["tur"] == "teklif"
    # Kısıtsız yol değişmez
    for url in ("/api/capabilities/katalog", "/api/capabilities", "/api/analytics/uyum", "/api/analiz/nakit",
                "/api/analiz/portfoy"):
        assert "kapsam_disi" not in json.dumps(admin.get(url).json()), url


def test_katalog_serbest_teklif_alani_kural_altinda_kapsam_disi_yalniz_metadatadan(kapali_tablolar, sutun_firma_a, db_path):
    """Tur 5 entegre denetim D2 + O3 (KAPI: gizli kayda BAKILARAK karar verilmez): teklif varlığındaki serbest alan
    (katalog `serbest` ölçümü) sütun kuralı altında gölge kayıtta görünmez → sütun "yok" DEĞİL kapsam dışı; durum YALNIZ
    alan kaydının taban metadatasından. Kanıt: izinli firmanın tekliflerinde alan DOLU ve BOŞ iki hâlde izleyicinin
    katalog yanıtı BİREBİR aynı. Kapsam dışı analiz "eklenirse açılır"a girmez."""
    admin, izleyici = sutun_firma_a
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO field_registry(key, label, entity, source) VALUES ('teklif_no', 'Teklif no', 'quotes', 'serbest')")
    c.commit()

    def katalog(u):
        r = u.get("/api/capabilities/katalog")
        assert r.status_code == 200, r.text
        return r.json()

    def teklif_alani(dolu):
        c.execute("UPDATE quotes SET extra=? WHERE company_id=?", ('{"teklif_no":"T-1"}' if dolu else None, A))
        c.commit()
        return katalog(izleyici), katalog(admin)

    iz_dolu, ad_dolu = teklif_alani(True)
    iz_bos, ad_bos = teklif_alani(False)
    c.close()
    assert json.dumps(iz_dolu, sort_keys=True) == json.dumps(iz_bos, sort_keys=True)     # gizli veri yanıtı değiştirmez
    s = {x["key"]: x for x in iz_dolu["sutunlar"]}["teklif_vkn_no"]
    assert s["durum"] == "kapsam_disi" and s["filled"] is None and s["kapsam_disi"]["tur"] == "teklif", s
    assert "teklif_vkn_no" not in iz_dolu["eksik_sutunlar"]
    ya = {x["key"]: x for x in ad_dolu["sutunlar"]}["teklif_vkn_no"]
    assert ya["durum"] in ("var", "kismi") and "kapsam_disi" not in ya                   # kısıtsız: gerçek ölçüm
    assert {x["key"]: x for x in ad_bos["sutunlar"]}["teklif_vkn_no"]["durum"] == "yok"
    oz = iz_dolu["ozet"]
    assert oz["kapsam_disi"] > 0 and oz["acilacak_analiz"] == (oz["toplam"] - oz["acik"] - oz["kapsam_disi"]
                                                         - oz["hesap_yok"])   # T12D: hesabı yazılmamış analiz de açılmaz
    oa = ad_dolu["ozet"]
    assert "kapsam_disi" not in oa and oa["acilacak_analiz"] == oa["toplam"] - oa["acik"] - oa["hesap_yok"]   # T12D


def test_nakit_kilidi_turu_sunucudan(sutun_firma_a):
    """Nakit kilidi dayandığı kayıt türünü (`tur`) taşır; ekran kapsam dışı kilidi `kapsam_disi.tur` ile eşler (KAPI)."""
    _admin, izleyici = sutun_firma_a
    n = izleyici.get("/api/analiz/nakit").json()
    turler = {k["key"]: k["tur"] for k in n["kilitli"]}
    assert turler == {"odeme_tarihi": None, "cari_bakiye": "cari"} and n["kapsam_disi"]["tur"] == "cari"


def test_uyum_cumlesi_kural_altinda_veri_yok_demez(kapali_tablolar, sutun_firma_a):
    """KAPI 3: kural altında teklifsiz payı kapsam dışı; görünen sipariş varken karar cümlesi boş (ekranda "veri yok")
    DEĞİL, kapsam dışını söyler. Kısıtsız yönetici cümlesi bu ibareyi taşımaz."""
    admin, izleyici = sutun_firma_a
    u = izleyici.get("/api/analytics/uyum").json()
    assert u["bantlar"]["toplam"]["siparis"] > 0
    assert u["cumle"].startswith("Teklifsiz harcama payı veri yetkinizin dışında (sütun kuralı)."), u["cumle"]
    assert "veri yetkinizin" not in (admin.get("/api/analytics/uyum").json()["cumle"] or "")


# ── Tur 14H-FIX-B (DENETIM-14H-B 1d): sorgu kimliği alan uçlar + başkasının listesine yazma ─────────────────────

def _kimlik_ciftleri():
    """(url, B kimlikli istek, var olmayan kimlikli istek). Yetki dışı (B) kimlikle gelen yanıt var olmayanla BİREBİR
    aynı olmalı: veri, ad ve VARLIK (bulunamayan/görünen sayısı) sızmaz."""
    yok_key = _anahtar(A, "YOK-TALEP", URUN_A)
    out = [("/api/karsilastir/urun", {"id": [URUN_A, URUN_B]}, {"id": [URUN_A, YOK]}),
           ("/api/karsilastir/tedarikci", {"id": [SUP_A, SUP_B]}, {"id": [SUP_A, YOK]}),
           ("/api/karsilastir/kalem", {"id": [1, 3]}, {"id": [1, YOK]}),
           ("/api/karsilastir/teklif", {"key": [_anahtar(A, "A-TALEP-1", URUN_A), _anahtar(B, "B-TALEP-7", URUN_B)]},
            {"key": [_anahtar(A, "A-TALEP-1", URUN_A), yok_key]})]
    for tur, a, b in (("urun", URUN_A, URUN_B), ("tedarikci", SUP_A, SUP_B), ("siparis", PO_A1, PO_B), ("kalem", 1, 3)):
        out.append(("/api/secim/analiz", {"tur": tur, "id": [a, b]}, {"tur": tur, "id": [a, YOK]}))
        out.append(("/api/secim/analiz", {"tur": tur, "id": [b]}, {"tur": tur, "id": [YOK]}))
    return out


def _yanit(r):
    return r.status_code, (r.json() if r.status_code == 200 else r.text)


def test_detektor_sorgu_kimligi_varlik_sizdirmaz(ortam):
    admin, izleyici = ortam
    ciftler = _kimlik_ciftleri()
    kimlikli = {p for p, yol, q in _get_rotalari() if not yol and q & {"id", "key"}}
    eksik = kimlikli - {u for u, _, _ in ciftler}
    assert not eksik, f"sorgu kimliği alan yeni uç bu detektöre eklenmeli: {sorted(eksik)}"
    fark, kor = [], []
    for url, bq, yq in ciftler + [(f"/api/listeler/{2}", None, None)]:
        yok_url = url.replace("/2", f"/{YOK}") if bq is None else url
        b, y = izleyici.get(url, params=bq), izleyici.get(yok_url, params=yq)
        assert b.status_code in (200, 404), (url, bq, b.status_code, b.text[:200])
        if _yanit(b) != _yanit(y):
            fark.append(f"{url} {bq}")
        if _yanit(admin.get(url, params=bq)) == _yanit(admin.get(yok_url, params=yq)):
            kor.append(f"{url} {bq}")        # yönetici B'yi görmüyorsa sınama boş geçer
    assert kor == [], "detektör kör (B kimliği yöneticide de yok gibi): " + "; ".join(kor)
    assert fark == [], "B kaydının varlığı sızıyor (var olmayan kimlikle aynı yanıt değil): " + "; ".join(fark)


def test_detektor_baskasinin_listesine_yazma_404_ve_liste_degismez(ortam, db_path):
    admin, izleyici = ortam
    from app.main import app
    yazan = [(r.path, m) for r in app.routes if isinstance(r, APIRoute) and "{liste_id}" in r.path
             for m in r.methods if m in ("POST", "PUT", "PATCH", "DELETE")]
    assert ("/api/listeler/{liste_id}", "DELETE") in yazan
    # Tur 18E4: yeniden adlandırma ve kayıt çıkarma da aynı gezginle sınanır (rota listesi uygulamadan gelir)
    assert {("/api/listeler/{liste_id}", "PUT"), ("/api/listeler/{liste_id}/cikar", "POST")} <= set(yazan)
    # Tur 19B: yöneticinin B teklif grubunu tutan TEKLİF listesi (metin anahtar tablosu) da aynı kurala tabi
    b_grup = _anahtar(B, "B-TALEP-7", URUN_B)
    r = admin.post("/api/listeler/", json={"ad": "GIZLI-B-TEKLIF-LISTE", "tur": "teklif", "anahtarlar": [b_grup]})
    assert r.status_code == 200 and r.json()["kayit"] == 1, r.text
    tlid = r.json()["id"]

    def durum():
        c = sqlite3.connect(db_path)
        try:
            return (c.execute("SELECT id, ad, tur, sahip_kullanici FROM kayitli_listeler ORDER BY id").fetchall(),
                    c.execute("SELECT liste_id, kayit_id FROM kayitli_liste_kalemleri ORDER BY 1, 2").fetchall(),
                    c.execute("SELECT liste_id, anahtar FROM kayitli_liste_anahtarlari ORDER BY 1, 2").fetchall())
        finally:
            c.close()
    once = durum()
    admin_once = [admin.get(f"/api/listeler/{i}").json() for i in (2, tlid)]
    hatali = []
    for lid in (2, tlid):
        for govde in ({"ad": "x", "tur": "urun", "kayit_ids": [URUN_A]},
                      {"ad": "x", "tur": "teklif", "anahtarlar": [b_grup]}):
            for path, m in yazan:
                r = izleyici.request(m, path.replace("{liste_id}", str(lid)), json=govde)
                if r.status_code != 404:
                    hatali.append(f"{m} {path} ({lid}) -> {r.status_code}")
    r = izleyici.post("/api/listeler/", json={"ad": "x", "tur": "urun", "kayit_ids": [URUN_B]})
    assert r.status_code == 400, r.text                     # görünmeyen kayıtla liste kurulmaz
    r = izleyici.post("/api/listeler/", json={"ad": "x", "tur": "teklif", "anahtarlar": [b_grup]})
    assert r.status_code == 400, r.text                     # yetki dışı teklif grubuyla liste kurulmaz
    assert hatali == [], "başkasının listesine yazma 404 değil: " + "; ".join(hatali)
    assert durum() == once, "başkasının listesi DEĞİŞTİ"
    assert [admin.get(f"/api/listeler/{i}").json() for i in (2, tlid)] == admin_once, "başkasının listesi DEĞİŞTİ"
    assert "GIZLI" not in izleyici.get("/api/listeler/", params={"tur": "teklif"}).text
