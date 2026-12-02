"""Tur 12 T12C — sunucu açık maddeleri (bakiye kısmi toplam · tedarikçi VKN/kod doldurma · denetim temizlenmedi ·
faturasız tek fonksiyon · sipariş talep no'ları · katalog takma ad). Tüm veri UYDURMADIR."""
import io
import json
import sqlite3

import openpyxl

from tests.test_m1_api import _seed
from tests import test_t11g_yeniden_esleme_izi as G


def _x(db_path, *sqls):
    c = sqlite3.connect(db_path)
    for s in sqls:
        if isinstance(s, tuple):
            c.execute(*s)
        else:
            c.executescript(s)
    c.commit()
    c.close()


def _q(db_path, sql, *a):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in c.execute(sql, a)]
    finally:
        c.close()


def _xlsx(h, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(h)
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _yukle(c, h, rows, mapping, data_type="orders"):
    r = c.post("/api/import/apply", files={"file": ("d.xlsx", _xlsx(h, rows), "application/octet-stream")},
               data={"mapping_json": json.dumps(mapping), "data_type": data_type, "dry_run": "false",
                     "mode": "merge"})
    assert r.status_code == 200, r.text
    return r.json()


# ─── 1. Tedarikçi bakiyesi: kısmi toplam "tam" görünmez ─────────────────────────────────────────

def _bakiye_tohumla(db_path):
    _x(db_path, """
        INSERT INTO companies(id, code, name) VALUES(1, 'Z01', 'Uyd Firma');
        INSERT INTO suppliers(id, name) VALUES(1, 'Uyd Kismi'), (2, 'Uyd Hepsi Bos'), (3, 'Uyd Tam'), (4, 'Uyd Carisiz');
        INSERT INTO ledger_balances(cari_code, company_id, supplier_id, balance_tl, debt_tl, credit_tl) VALUES
            ('C1', 1, 1, 100, 40, NULL), ('C2', 1, 1, NULL, NULL, NULL),
            ('C3', 1, 2, NULL, 5, 5),    ('C4', 1, 2, NULL, NULL, 7),
            ('C5', 1, 3, 100, 1, 1),     ('C6', 1, 3, 200, 2, 2);
    """)


def test_bakiye_listesi_kismi_toplami_ve_tumu_bos_null(admin_client, db_path):
    _bakiye_tohumla(db_path)
    j = admin_client.get("/api/suppliers/?page_size=50").json()
    d = {r["name"]: (r["current_balance_tl"], r["bakiye_eksik_satir"]) for r in j["data"]}
    assert d["Uyd Kismi"] == (100, 1)            # kısmi: toplam 100 ama 1 satır toplama girmedi
    assert d["Uyd Hepsi Bos"] == (None, 2)       # hepsi boş → 0 değil null
    assert d["Uyd Tam"] == (300, 0)
    assert d["Uyd Carisiz"] == (None, 0)         # cari kaydı yok
    assert "bakiye_eksik_satir" in j["basis"]


def test_bakiye_detayi_alan_basina_eksik_satir(admin_client, db_path):
    _bakiye_tohumla(db_path)
    b = admin_client.get("/api/suppliers/1").json()["balance"]
    assert (b["balance_tl"], b["debt_tl"], b["credit_tl"]) == (100, 40, None)
    assert (b["cari_satir"], b["bakiye_eksik_satir"], b["borc_eksik_satir"], b["alacak_eksik_satir"]) == (2, 1, 1, 2)
    b2 = admin_client.get("/api/suppliers/2").json()["balance"]
    assert (b2["balance_tl"], b2["bakiye_eksik_satir"], b2["debt_tl"], b2["borc_eksik_satir"]) == (None, 2, 5, 1)
    b3 = admin_client.get("/api/suppliers/3").json()["balance"]
    assert (b3["balance_tl"], b3["bakiye_eksik_satir"], b3["borc_eksik_satir"]) == (300, 0, 0)
    assert admin_client.get("/api/suppliers/4").json()["balance"] is None


# ─── 2. Normal içe aktarma: yalnız BOŞ VKN/kod doldurulur, dolu değer = çatışma ─────────────────

SH = ["Siparis", "Firma", "Ted", "Kod", "VKN", "Urun", "Miktar", "Tutar"]
SM = {"order_no": 0, "company_code": 1, "supplier_name": 2, "supplier_code": 3, "supplier_vkn": 4,
      "product_name": 5, "quantity": 6, "amount_excl_tax": 7}


def _ted(db_path):
    return {r["name"]: (r["vkn"], r["supplier_code"]) for r in _q(db_path, "SELECT name, vkn, supplier_code FROM suppliers")}


def test_normal_yukleme_bos_vkn_kodu_doldurur_doluyu_ezmez(admin_client, db_path):
    _x(db_path, """
        INSERT INTO suppliers(id, name, supplier_code, vkn) VALUES
            (1, 'Uyd Bos', NULL, NULL), (2, 'Uyd Dolu', 'K-9', '9001000008'), (3, 'Uyd Diger', NULL, '7777000000'),
            (4, 'Uyd BosMetin', '', '');
    """)
    rows = [["S-1", "Z01", "Uyd Bos", "K-1", "1001000009", "Uyd Vida", 1, 10.0],      # kod + VKN dolar
            ["S-2", "Z01", "Uyd Dolu", "K-99", "9002000007", "Uyd Vida", 1, 10.0],   # ad aynı, VKN FARKLI → yeni tedarikçi
            ["S-3", "Z01", "Uyd Dolu", "K-99", "9002000007", "Uyd Vida", 1, 10.0],   # aynı VKN → aynı yeni tedarikçi
            ["S-4", "Z01", "Uyd Bos", None, "7777000000", "Uyd Vida", 1, 10.0],      # VKN önce: Diger'e bağlanır (kimlik aynı)
            ["S-5", "Z01", "Uyd Yeni Ad", None, "1001000009", "Uyd Vida", 1, 10.0],  # T17C: VKN önce → Uyd Bos (VKN 1001)
            ["S-6", "Z01", "Uyd BosMetin", "K-4", "4004000000", "Uyd Vida", 1, 10.0]]  # '' de boş sayılır
    j = _yukle(admin_client, SH, rows, SM)
    # T17C (K5 — VKN her zaman önce; KAPI emri Tur 17): birebir ad FARKLI dolu VKN'yi ezmez → S-2/S-3 yeni tedarikçi
    # (eskiden Uyd Dolu'ya bağlanıp 2 çatışma sayılıyordu); 1001 iki adla gelse de tek tedarikçi (Uyd Bos) — T12F B2
    # kuralı kalktı. Önceki beklenti (3, 4) · S-5 → yeni VKN'siz "Uyd Yeni Ad".
    assert (j["tedarikci_doldurulan"], j["tedarikci_catisma"]) == (4, 0)
    t = {(r["id"], r["name"]): (r["vkn"], r["supplier_code"])
         for r in _q(db_path, "SELECT id, name, vkn, supplier_code FROM suppliers")}
    assert t == {(1, "Uyd Bos"): ("1001000009", "K-1"), (2, "Uyd Dolu"): ("9001000008", "K-9"),       # dolu ÜZERİNE YAZILMADI
                 (3, "Uyd Diger"): ("7777000000", None), (4, "Uyd BosMetin"): ("4004000000", "K-4"),
                 (5, "Uyd Dolu"): ("9002000007", "K-99")}
    sid = {r["order_no"]: r["supplier_id"] for r in _q(db_path, "SELECT order_no, supplier_id FROM purchase_orders")}
    assert (sid["S-1"], sid["S-2"], sid["S-3"], sid["S-4"], sid["S-5"], sid["S-6"]) == (1, 5, 5, 3, 1, 4)


def test_vkn_baska_tedarikcideyse_yazilmaz_catisma(admin_client, db_path):
    """Ad eşleşen tedarikçinin VKN'si boş ama dosyadaki VKN başka tedarikçide: kimlik VKN önce kuralıyla o tedarikçiye
    bağlanır (doldurma denemesi yok) — ikinci tedarikçi aynı VKN'yi alamaz. (T12F: `tedarikci_doldur`un "VKN başka
    tedarikçide" dalı bu yüzden erişilemezdi ve kaldırıldı; bu test o durumun kimlik yolunu kilitler.)"""
    _x(db_path, "INSERT INTO suppliers(id, name, vkn) VALUES (1, 'Uyd A', NULL), (2, 'Uyd B', '5005000000');")
    j = _yukle(admin_client, SH, [["S-1", "Z01", "Uyd A", None, "5005000000", "Uyd Vida", 1, 10.0]], SM)
    assert _ted(db_path)["Uyd A"] == (None, None)
    assert _q(db_path, "SELECT COUNT(*) n FROM suppliers WHERE vkn='5005000000'")[0]["n"] == 1
    assert j["tedarikci_doldurulan"] == 0


def test_cari_yuklemesi_bos_vkn_doldurur_doluyu_ezmez(admin_client, db_path):
    _x(db_path, "INSERT INTO suppliers(id, name, vkn) VALUES (1, 'Uyd Cari Bos', NULL), (2, 'Uyd Cari Dolu', '3003000000');")
    h = ["Cari", "Firma", "Ted", "VKN", "Bakiye"]
    m = {"cari_code": 0, "company_code": 1, "supplier_name": 2, "supplier_vkn": 3, "balance_tl": 4}
    j = _yukle(admin_client, h, [["C-1", "Z01", "Uyd Cari Bos", "2002000000", 5.0],
                                 ["C-2", "Z01", "Uyd Cari Dolu", "3999000000", 6.0]], m, data_type="ledger")
    # T17C (K5): ad aynı, VKN farklı → yeni tedarikçi. T82: cari kod da boş koda dolar (Bos: VKN + kod = 2), yeni kayıt kodla açılır
    assert (j["tedarikci_doldurulan"], j["tedarikci_catisma"]) == (2, 0)
    assert [(r["id"], r["name"], r["vkn"]) for r in _q(db_path, "SELECT id, name, vkn FROM suppliers ORDER BY id")] == [
        (1, "Uyd Cari Bos", "2002000000"), (2, "Uyd Cari Dolu", "3003000000"), (3, "Uyd Cari Dolu", "3999000000")]
    assert [(r["id"], r["supplier_code"]) for r in _q(db_path, "SELECT id, supplier_code FROM suppliers ORDER BY id")] == [
        (1, "C-1"), (2, None), (3, "C-2")]


# ─── 3. Yeniden eşleme denetim kaydı temizlenmedi sayısını taşır ────────────────────────────────

def test_yeniden_esleme_denetim_kaydi_temizlenmedi(admin_client, db_path):
    rid = G._yukle(admin_client, G.SATIRLAR[:1], G.YANLIS, store_unmapped=False)
    g = G._esle(admin_client, rid, G.DOGRU, dry=False)
    assert g.status_code == 200, g.text
    tm = g.json()["yeniden_esleme"]["temizlenmedi"]
    d = json.loads(_q(db_path, "SELECT detail FROM audit_log WHERE action='yeniden_esle' ORDER BY id DESC")[0]["detail"])
    assert d["temizlenmedi"] == sum(t["kayit"] for t in tm) == 1
    assert [(a["tablo"], a["alan"], a["kayit"]) for a in d["temizlenmedi_alanlar"]] == \
        [("purchase_orders", "alan:departman", 1)]
    assert "degerler" not in d["temizlenmedi_alanlar"][0]        # değerler denetime yazılmaz (yükleme kaydında)
    assert d["tedarikci_catisma"] == 0


# ─── 4. Faturası gelmemiş tutar: tek fonksiyon ──────────────────────────────────────────────────

def test_faturasiz_iki_uc_tek_fonksiyondan(admin_client, db_path, monkeypatch):
    """Mutasyon kanıtı: fonksiyonun döndürdüğü her değer iki uca da aynen geçer (satır içi ikinci hesap yok)."""
    from app.services.analytics import metrikler as M
    _seed(db_path)
    monkeypatch.setattr(M, "faturasiz_ozet", lambda conn, kapsam, params: {"kalem": 7, "tutar_try": 123.45,
                                                                           "kur_yok_kalem": 2})
    o = admin_client.get("/api/orders/?page_size=1&ozet=true").json()["ozet"]["faturasiz"]
    r = admin_client.get("/api/analytics/risk").json()
    assert o == {"kalem": 7, "tutar_try": 123.45, "kur_yok_kalem": 2}
    assert r["totals"]["late_invoice_suppliers"]["amount"] == 123.45
    assert r["totals"]["late_invoice_suppliers"]["item_count"] == r["basis"]["late_invoice_suppliers"]["item_count"] == 7
    assert r["basis"]["late_invoice_suppliers"]["missing_rate"] == 2


def test_faturasiz_kusuratli_tutar_iki_ucta_ayni(admin_client, db_path):
    _seed(db_path)
    oi = ("INSERT INTO order_items(order_id, product_id, quantity, amount_excl_tax, delivery_status, invoice_status) "
          "VALUES(?,?,?,?,?,?)")
    _x(db_path, (oi, (1, 1, 1, 0.1, "OK", "Hiç")), (oi, (1, 1, 1, 0.2, "Kısmen", "Hiç")), (oi, (2, 1, 1, 1.005, "OK", "Hiç")))
    for q in ("", "company_id=1", "company_id=2"):
        o = admin_client.get(f"/api/orders/?page_size=1&ozet=true&{q}").json()["ozet"]["faturasiz"]
        r = admin_client.get(f"/api/analytics/risk?{q}").json()
        assert o["tutar_try"] == r["totals"]["late_invoice_suppliers"]["amount"] == \
            r["basis"]["late_invoice_suppliers"]["total_amount"]
        assert o["kalem"] == r["basis"]["late_invoice_suppliers"]["item_count"]


# ─── 5. Sipariş başlığında kalemlerin tüm talep no'ları ─────────────────────────────────────────

def test_siparis_detayi_tum_talep_nolari(admin_client, db_path):
    _x(db_path, """
        INSERT INTO companies(id, code, name) VALUES(1, 'Z01', 'Uyd Firma');
        INSERT INTO purchase_orders(id, order_no, company_id, internal_req_no, approval_date) VALUES
            (1, 'S-1', 1, 'D-2', '2025-01-01'), (2, 'S-2', 1, NULL, '2025-01-02');
        INSERT INTO order_items(order_id, req_no) VALUES (1, 'T-2'), (1, 'T-1'), (1, 'T-2'), (1, NULL), (1, '  '),
            (1, ' T-3 ');
        INSERT INTO order_items(order_id, req_no) VALUES (2, NULL);
        INSERT INTO requisitions(req_no, company_id) VALUES ('T-1', 1), ('T-2', 1);
    """)
    d = admin_client.get("/api/orders/1").json()["order"]
    assert d["talep_nolari"] == ["T-1", "T-2", "T-3"] and d["internal_req_no"] == "D-2"
    p = admin_client.get("/api/orders/1/process").json()
    assert p["order"]["talep_nolari"] == ["T-1", "T-2", "T-3"]
    assert sorted(r["req_no"] for r in p["linked_requisitions"]) == ["T-1", "T-2"]   # bağ sayımı değişmedi
    assert admin_client.get("/api/orders/2").json()["order"]["talep_nolari"] == []


# ─── 6. Katalog: tanınan termin_tarihi / masraf_merkezi sütunu "var"; analiz hesabı yoksa kilit açılmaz ───

KH = ["Siparis", "Firma", "Ted", "Urun", "Miktar", "Tutar", "Termin", "Masraf"]
KM = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "quantity": 4, "amount_excl_tax": 5,
      "termin_tarihi": 6, "masraf_merkezi": 7}


def _katalog(c):
    k = c.get("/api/capabilities/katalog").json()
    return {s["key"]: s for s in k["sutunlar"]}, {a["key"]: a for a in k["analizler"]}


def test_katalog_takma_ad_sutun_var_analiz_kilitli_nedenli(admin_client, db_path):
    s0, a0 = _katalog(admin_client)
    assert s0["soz_teslim_tarihi"]["durum"] == "yok" and "kilit_nedeni" not in a0["kalem_gecikme"]
    _yukle(admin_client, KH, [["S-1", "Z01", "Uyd Ted", "Uyd Vida", 1, 10.0, "2025-03-01", "MM-1"],
                              ["S-2", "Z01", "Uyd Ted", "Uyd Pul", 1, 5.0, "2025-03-05", "MM-2"]], KM)
    s, a = _katalog(admin_client)
    assert (s["soz_teslim_tarihi"]["durum"], s["soz_teslim_tarihi"]["filled"], s["soz_teslim_tarihi"]["total"]) == \
        ("var", 2, 2)
    assert s["masraf_merkezi_butce"]["durum"] == "var"
    for k in ("butce_asimi",):                             # tek sütunlu: sütun var → hesap yok → yine kilitli
        assert a[k]["durum"] == "kilitli" and a[k]["kilit_nedeni"] == "sütun var, analiz bu sürümde yok"
        assert a[k]["eksik"] == []
    # T13D: kalem_gecikme'nin hesabı yazıldı (katalog hesap_yok kalktı) → "hesap yok" kilidi yok; burada yalnız teslim
    # durumu sütunu eksik (hesap onu da okur) → kilitli ama nedeni eksik sütun
    assert "kilit_nedeni" not in a["kalem_gecikme"] and a["kalem_gecikme"]["eksik"] == ["teslim"]
    assert a["gecikme_cezasi"]["durum"] == "kilitli"      # ceza oranı verisi yok → hesap_yok sürer
    assert all(a[k]["durum"] != "acik" for k in ("gercek_otif", "gecikme_gunu", "gecikme_cezasi",
                                                    "teslim_guvenilirligi", "butce_gerceklesen", "departman_harcama"))


def test_t12_kilit_metni_ic_notu_tasimaz():
    """Katalog etiketindeki iç not "(tablo hazır)" kullanıcıya giden kilit metnine girmez."""
    from app.routers.analiz_ekranlari import _gorunen_etiket
    assert _gorunen_etiket("Tedarikçi bakiye dökümü (tablo hazır)") == "Tedarikçi bakiye dökümü"
    assert _gorunen_etiket("Talep dökümü (tablo hazır)") == "Talep dökümü"
    assert _gorunen_etiket("Sözleşme no") == "Sözleşme no"
