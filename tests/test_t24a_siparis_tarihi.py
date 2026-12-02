"""Tur 24-A — Sipariş Tarihi (purchase_orders.order_date; şema onaylı 2026-10-02). Tüm veri UYDURMA.

Göç       eski şemalı veritabanına sütun eklenir, mevcut satırlar birebir kalır (NULL), ikinci koşu bir şey yapmaz.
Eşleme    "Sipariş Tarihi"/"Belge Tarihi"/"Order Date" → order_date; "Sipariş Onay Tarihi"/"Onay Tarihi" → approval_date;
          ikisi aynı dosyada birbirini çalmaz.
Yükleme   üç tarih doğru alana; 1975 yer tutucu boş; güncellemede eşlenmemiş sipariş tarihi KORUNUR (Tur 17 K1).
Analiz    talep → sipariş, sipariş → onay: beklenen (elle) ↔ program; firma göstergeleri = firma çekmecesi = Süreç =
          Excel; sipariş tarihi yoksa kilitli (0 değil).
"""
import io
import sqlite3

import pytest

BASLIK = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Talep Tarihi", "Sipariş Tarihi",
          "Sipariş Onay Tarihi", "Miktar", "Birim Fiyat", "Tutar"]
TAM = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "request_date": 4, "order_date": 5,
       "approval_date": 6, "quantity": 7, "unit_price": 8, "amount_excl_tax": 9}
TARIHSIZ = {k: v for k, v in TAM.items() if k != "order_date"}
ONAYSIZ = {k: v for k, v in TAM.items() if k != "order_date"}

# Elle hesap (gün): talep → sipariş | sipariş → onay
#  S1 01: 01.01 → 03.01 → 05.01            2 | 2
#  S2 01: 02.01 → 07.01 → 10.01            5 | 3
#  S3 01: 05.01 → 06.01 → 1975 (yer tut.)  1 | — (onay boş)
#  S6 01: ——    → 20.01 → 15.01            — | −5 (aralık dışı, sayılmaz)
#  S4 02: 10.01 → 12.01 → 22.01            2 | 10
#  S5 02: ——    → 2100 (yer tut.) → 15.01  — | — (yer tutucu hiçbir süreye girmez)
SATIRLAR = [
    ["S1", "01", "Uyd Ted A", "Uyd Urun 1", "01.01.2026", "03.01.2026", "05.01.2026", "1", "10", "10"],
    ["S2", "01", "Uyd Ted A", "Uyd Urun 2", "02.01.2026", "07.01.2026", "10.01.2026", "1", "10", "10"],
    ["S3", "01", "Uyd Ted B", "Uyd Urun 3", "05.01.2026", "06.01.2026", "01.01.1975", "1", "10", "10"],
    ["S6", "01", "Uyd Ted B", "Uyd Urun 4", "", "20.01.2026", "15.01.2026", "1", "10", "10"],
    ["S4", "02", "Uyd Ted C", "Uyd Urun 5", "10.01.2026", "12.01.2026", "22.01.2026", "1", "10", "10"],
    ["S5", "02", "Uyd Ted C", "Uyd Urun 6", "", "01.01.2100", "15.01.2026", "1", "10", "10"],
]
BEKLENEN = {  # firma kodu → (talep→sipariş medyan, n, sipariş→onay medyan, n)
    "01": (2, 3, 2.5, 2),
    "02": (2, 1, 10, 1),
}
GRUP = (2, 4, 3, 3)   # tüm görünür veri: talep→sipariş [2,5,1,2], sipariş→onay [2,3,10]


def _metin(satirlar, baslik=BASLIK):
    return "".join("\t".join(r) + "\r\n" for r in [baslik] + satirlar)


def _yapistir(c, satirlar, esleme, baslik=BASLIK):
    r = c.post("/api/import/paste/apply", json={
        "metin": _metin(satirlar, baslik), "ilk_satir_baslik": True, "data_type": "orders", "mapping": esleme,
        "mode": "merge", "match_key": "order_no", "dry_run": False, "binlik_nokta": False, "gerekce": "",
        "replace_onay": False})
    assert r.status_code == 200, r.text[:600]
    return r.json()


def _tarihler(db_path):
    c = sqlite3.connect(db_path)
    try:
        return {r[0]: r[1:] for r in c.execute(
            "SELECT order_no, request_date, order_date, approval_date FROM purchase_orders ORDER BY order_no")}
    finally:
        c.close()


def _firma_id(db_path, kod):
    c = sqlite3.connect(db_path)
    try:
        return c.execute("SELECT id FROM companies WHERE code=?", (kod,)).fetchone()[0]
    finally:
        c.close()


# ─── Göç ───────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_goc_eski_semaya_sutun_ekler_veri_birebir_idempotent(db_path):
    import app.database as D
    D.init_db()
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1, '01', 'Uyd Firma')")
    c.execute("INSERT INTO purchase_orders(order_no, company_id, request_date, approval_date, order_key) "
              "VALUES('E1', 1, '2026-01-01', '2026-01-05', 'E1')")
    c.execute("DROP INDEX idx_orders_donem")                              # eski şema (T24A öncesi): sanal sütun,
    c.execute("ALTER TABLE purchase_orders DROP COLUMN donem_tarihi")     # dizini ve sipariş tarihi yok
    c.execute("ALTER TABLE purchase_orders DROP COLUMN order_date")
    c.commit()
    once = c.execute("SELECT * FROM purchase_orders").fetchall()
    c.close()
    D.init_db()
    D.init_db()                                                           # ikinci koşu: değişiklik yok
    c = sqlite3.connect(db_path)
    cols = [r[1] for r in c.execute("PRAGMA table_info(purchase_orders)")]
    xcols = [(r[1], r[6]) for r in c.execute("PRAGMA table_xinfo(purchase_orders)")]
    sonra = c.execute(f"SELECT {', '.join(cols)} FROM purchase_orders").fetchall()
    assert cols.count("order_date") == 1 and cols[-1] == "order_date"    # sona eklenir (eski sütun sırası aynı)
    assert xcols[-1] == ("donem_tarihi", 2)                               # sanal (hidden=2), table_info'da yok
    assert [r[:-1] for r in sonra] == once and all(r[-1] is None for r in sonra)
    # mevcut kayıtta order_date NULL → dönem tarihi == onay tarihi BİREBİR
    assert c.execute("SELECT COUNT(*) FROM purchase_orders WHERE donem_tarihi IS NOT approval_date").fetchone()[0] == 0
    assert c.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='idx_orders_donem'").fetchone()
    assert D.goc_t24a_siparis_tarihi(c) is False
    c.close()


def test_yer_tutucu_temizligi_siparis_tarihini_kapsar(db_path):
    import app.database as D
    assert "order_date" in D._DATE_COLUMNS["purchase_orders"]
    D.init_db()
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1, '01', 'Uyd Firma')")
    c.execute("INSERT INTO purchase_orders(order_no, company_id, order_date) VALUES('E1', 1, '1975-01-01')")
    c.commit()
    c.close()
    D.init_db()
    assert _tarihler(db_path)["E1"] == (None, None, None)


# ─── Eşleme ────────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("basliklar, beklenen", [
    (["Sipariş Tarihi", "Sipariş Onay Tarihi", "Talep Tarihi"],
     {"order_date": "Sipariş Tarihi", "approval_date": "Sipariş Onay Tarihi", "request_date": "Talep Tarihi"}),
    (["Siparis Tarihi"], {"order_date": "Siparis Tarihi"}),
    (["Belge Tarihi", "Onay Tarihi"], {"order_date": "Belge Tarihi", "approval_date": "Onay Tarihi"}),
    (["Sipariş Oluşturma Tarihi", "Onay Tarihi"], {"order_date": "Sipariş Oluşturma Tarihi", "approval_date": "Onay Tarihi"}),
    (["Order Date", "Approval Date"], {"order_date": "Order Date", "approval_date": "Approval Date"}),
    (["Sipariş Onay Tarihi"], {"approval_date": "Sipariş Onay Tarihi"}),
    (["Onay Tarihi"], {"approval_date": "Onay Tarihi"}),
])
def test_eslesme_siparis_ve_onay_tarihi_birbirini_calmaz(basliklar, beklenen):
    from app.services.importer import suggest_mapping_detay
    oneri, supheli = suggest_mapping_detay(basliklar, "orders")
    bulunan = {f: basliklar[i] for f, i in oneri.items() if i is not None}
    assert bulunan == beklenen and not supheli


def test_siparis_tarihi_alan_tanimi():
    from app.services.importer import DATA_TYPES, DATE_FIELDS, PO_KAYNAK
    f = DATA_TYPES["orders"]["fields"]["order_date"]
    # T25A: her alan `kaynak` taşır (dosya = bu raporda beklenen)
    assert f == {"label": "Sipariş Tarihi", "required": False, "kaynak": "dosya"}
    assert "order_date" in DATE_FIELDS and PO_KAYNAK["order_date"] == ("order_date",)


# ─── Yükleme ───────────────────────────────────────────────────────────────────────────────────────────────────────

def test_yukleme_uc_tarih_dogru_alanda_guncelleme_bozmaz(admin_client, db_path):
    _yapistir(admin_client, SATIRLAR, TAM)
    t = _tarihler(db_path)
    assert t["S1"] == ("2026-01-01", "2026-01-03", "2026-01-05")
    assert t["S3"] == ("2026-01-05", "2026-01-06", None)                  # 1975 onay → boş
    assert t["S5"] == (None, "2100-01-01", "2026-01-15")
    ilk = dict(t)
    # ikinci yükleme: aynı dosya → değişmez
    _yapistir(admin_client, SATIRLAR, TAM)
    assert _tarihler(db_path) == ilk
    # güncelleme: Sipariş Tarihi EŞLENMEDEN (K1) → mevcut sipariş tarihi korunur, diğer tarihler dosyadan
    _yapistir(admin_client, SATIRLAR, TARIHSIZ)
    assert _tarihler(db_path) == ilk
    # güncelleme: Sipariş Tarihi değişti → yalnız o alan güncellenir
    yeni = [r[:5] + ["04.01.2026"] + r[6:] if r[0] == "S1" else r for r in SATIRLAR]
    _yapistir(admin_client, yeni, TAM)
    t2 = _tarihler(db_path)
    assert t2["S1"] == ("2026-01-01", "2026-01-04", "2026-01-05")
    assert {k: v for k, v in t2.items() if k != "S1"} == {k: v for k, v in ilk.items() if k != "S1"}


# ─── Analiz: beklenen ↔ program ────────────────────────────────────────────────────────────────────────────────────

def test_sureler_elle_hesapla_ayni_ekran_cekmece_surec_excel(admin_client, db_path):
    _yapistir(admin_client, SATIRLAR, TAM)
    fg = admin_client.get("/api/analiz/firma-gostergeleri").json()
    assert fg["siparis_tarihi"] is True
    by = {s["company_code"]: s["performans"] for s in fg["satirlar"]}
    for kod, (ts, ts_n, so, so_n) in BEKLENEN.items():
        p = by[kod]
        assert (p["talep_siparis"]["deger"], p["talep_siparis"]["n"]) == (ts, ts_n), kod
        assert (p["siparis_onay"]["deger"], p["siparis_onay"]["n"]) == (so, so_n), kod
        assert p["talep_siparis"]["kilitli"] is False
        # firma çekmecesi: AYNI sayı (firma medyanı + görebildiğiniz grup)
        cid = _firma_id(db_path, kod)
        items = {i["key"]: i for i in admin_client.get(f"/api/icgoru/firma/{cid}").json()["items"]}
        a, b = items["donu_talep_siparis"]["basis"], items["donu_siparis_onay"]["basis"]
        assert (a["firma_medyan"], a["records"], a["grup_medyan"]) == (ts, ts_n, GRUP[0])
        assert (b["firma_medyan"], b["records"], b["grup_medyan"]) == (so, so_n, GRUP[2])
    # Süreç çizelgesi (S1): adım açık, aralıklar + firma 01 medyanı
    c = sqlite3.connect(db_path)
    oid = c.execute("SELECT id FROM purchase_orders WHERE order_no='S1'").fetchone()[0]
    c.close()
    s = admin_client.get(f"/api/orders/{oid}/process").json()["surec"]
    adim = {a["key"]: a for a in s["adimlar"]}
    assert adim["siparis_olusturma"]["durum"] == "var" and adim["siparis_olusturma"]["tarih"] == "2026-01-03"
    assert [a["key"] for a in s["adimlar"]] == ["talep", "siparis_olusturma", "onay", "teslim", "fatura", "odeme"]
    ar = {a["key"]: a for a in s["araliklar"]}
    assert (ar["talep_siparis"]["gun"], ar["talep_siparis"]["medyan"]) == (2, 2.0)
    assert (ar["siparis_onay"]["gun"], ar["siparis_onay"]["medyan"]) == (2, 2.5)
    assert ar["talep_onay"]["gun"] == 4                                    # mevcut aralık değişmedi
    # Excel (Performans › Sipariş süreleri): ekranla aynı sayılar
    import openpyxl
    r = admin_client.get("/api/export/performans.xlsx")
    assert r.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    ad = {s["company_code"]: s["company_name"] or s["company_code"] for s in fg["satirlar"]}
    # Tur 65-A: ekran Excel başlığı kısa olabilir, tam ad "Açıklamalar" sayfasında (kısa → tam)
    tam = {r[0]: r[1] for r in wb["Açıklamalar"].iter_rows(values_only=True) if r and r[0]} if "Açıklamalar" in wb.sheetnames else {}
    ws = next(w for w in wb.worksheets if w.title != "Açıklamalar" and any(tam.get(c, c) == "Talep → sipariş (medyan gün)" for row in w.iter_rows(values_only=True)
                                               for c in row))
    satir = {row[0]: row[1:5] for row in ws.iter_rows(values_only=True) if row and row[0] in set(ad.values())}
    for kod, beklenen in BEKLENEN.items():
        assert tuple(satir[ad[kod]]) == beklenen, kod


def test_siparis_tarihi_yoksa_kilitli_sifir_degil(admin_client, db_path):
    _yapistir(admin_client, SATIRLAR, ONAYSIZ)
    fg = admin_client.get("/api/analiz/firma-gostergeleri").json()
    assert fg["siparis_tarihi"] is False
    for s in fg["satirlar"]:
        for k in ("talep_siparis", "siparis_onay"):
            v = s["performans"][k]
            assert v["deger"] is None and v["n"] is None and v["kilitli"] is True and "Sipariş Tarihi" in v["neden"]
    cid = _firma_id(db_path, "01")
    items = {i["key"]: i for i in admin_client.get(f"/api/icgoru/firma/{cid}").json()["items"]}
    assert items["donu_talep_siparis"]["status"] == "kilitli" and items["donu_siparis_onay"]["status"] == "kilitli"
    assert items["donu_talep_onay"]["status"] == "hesaplandi"             # mevcut süre aynen
    caps = admin_client.get("/api/capabilities").json()
    a = next(x for x in caps["analyses"] if x["key"] == "siparis_sureleri")
    assert a["status"] == "kapali"
    c = sqlite3.connect(db_path)
    oid = c.execute("SELECT id FROM purchase_orders WHERE order_no='S1'").fetchone()[0]
    c.close()
    s = admin_client.get(f"/api/orders/{oid}/process").json()["surec"]
    adim = {x["key"]: x for x in s["adimlar"]}
    assert adim["siparis_olusturma"]["durum"] == "kilitli"
    assert [x["key"] for x in s["araliklar"]] == ["talep_onay", "onay_teslim", "teslim_fatura"]


def test_kapsam_siparis_tarihi_dolu_sayimi(admin_client, db_path):
    _yapistir(admin_client, SATIRLAR, TAM)
    caps = admin_client.get("/api/capabilities").json()
    a = next(x for x in caps["analyses"] if x["key"] == "siparis_sureleri")
    assert a["status"] == "acik"
    alan = next(f for f in caps["basis"]["standard_fields"] if f.get("field") == "siparis.siparis_tarihi"
                or f.get("key") == "siparis.siparis_tarihi")
    assert alan["filled"] == 6                                             # 2100 yer tutucu dolu sayılır (onayla aynı kural)


# ─── Yedek / geri alma yolu ────────────────────────────────────────────────────────────────────────────────────────

def test_yukleme_geri_al_siparis_tarihini_onceki_degerine_dondurur(admin_client, db_path):
    r1 = _yapistir(admin_client, SATIRLAR, TAM)["import_run_id"]
    yeni = [r[:5] + ["04.01.2026"] + r[6:] if r[0] == "S1" else r for r in SATIRLAR]
    r2 = _yapistir(admin_client, yeni, TAM)["import_run_id"]
    assert r2 != r1 and _tarihler(db_path)["S1"][1] == "2026-01-04"
    s = admin_client.post("/api/settings/veri/sayim", json={"islem": "geri_al", "run_id": r2})
    assert s.status_code == 200, s.text
    sj = s.json()
    r = admin_client.post("/api/settings/veri/uygula", json={"islem": "geri_al", "run_id": r2, "onay": sj["onay_metni"],
                                                              "beklenen_toplam": sj["toplam"],
                                                              "beklenen_geri_donen": sj["toplam_geri_donen"]})
    assert r.status_code == 200, r.text
    assert _tarihler(db_path)["S1"] == ("2026-01-01", "2026-01-03", "2026-01-05")


# ═══ T24A DEVAM — KAPI kararları 1–3 (dönem tarihi · eş anlamlar R1 · çevirme gün) ════════════════════════════════
# Dönem tarihi = COALESCE(sipariş, onay) — ÖNCE sipariş tarihi (KAPI düzeltmesi: Canias onay tarihi çoğu kez 1975). Elle:
#  D1 01: talep 01.03.2026 → sipariş 05.03.2026 → onay 10.03.2026   dönem 2026-03-05 · çevirme 4
#  D2 01: talep 01.12.2025 → sipariş 20.12.2025 → onay 1975 (boş)    dönem 2025-12-20 (YENİ: eskiden yıla düşmezdi) · çevirme 19
#  D3 01: tarih yok                                                  dönem yok → "dışarıda" 1 kalem (yıl seçiliyken de)
DONEM = [
    ["D1", "01", "Uyd Ted A", "Uyd Urun 1", "01.03.2026", "05.03.2026", "10.03.2026", "1", "100", "100"],
    ["D2", "01", "Uyd Ted A", "Uyd Urun 2", "01.12.2025", "20.12.2025", "01.01.1975", "2", "10", "20"],
    ["D3", "01", "Uyd Ted B", "Uyd Urun 3", "", "", "", "1", "7", "7"],
]


def _oid(db_path, no):
    c = sqlite3.connect(db_path)
    try:
        return c.execute("SELECT id FROM purchase_orders WHERE order_no=?", (no,)).fetchone()[0]
    finally:
        c.close()


def test_donem_tarihi_onay_bos_siparis_dolu_yil_suzgeci_egilim_ozet_ayni_kume(admin_client, db_path):
    import json as _json
    _yapistir(admin_client, DONEM, TAM)
    c = admin_client
    c2 = sqlite3.connect(db_path)
    assert dict(c2.execute("SELECT order_no, donem_tarihi FROM purchase_orders").fetchall()) == {
        "D1": "2026-03-05", "D2": "2025-12-20", "D3": None}
    c2.close()
    for yil, beklenen_no, tutar, ay in ((2025, ["D2"], 20.0, "2025-12"), (2026, ["D1"], 100.0, "2026-03")):
        liste = c.get(f"/api/orders/?year={yil}").json()                                   # Siparişler listesi
        k = c.get(f"/api/analytics/kpis?year={yil}").json()                                 # Özet
        tr = c.get(f"/api/analytics/monthly-trend?year={yil}")                              # eğilim
        assert sorted(o["order_no"] for o in liste["data"]) == beklenen_no and liste["total"] == len(beklenen_no)
        assert (k["order_count"], k["total_spend"]) == (len(beklenen_no), tutar)
        assert [(m["month"], m["total_spend"], m["order_count"]) for m in tr.json()] == [(ay, tutar, 1)]
        # dışarıda kalan: dönem tarihi boş (D3) — yıl seçiliyken de sayılır, sessiz değil
        assert _json.loads(tr.headers["x-basis"])["excluded_missing_donem_tarihi"] == 1
    assert k["basis"]["date_range"] == {"min": "2026-03-05", "max": "2026-03-05"}
    hepsi = c.get("/api/analytics/monthly-trend").json()
    assert [m["month"] for m in hepsi] == ["2025-12", "2026-03"]
    assert c.get("/api/analytics/kpis").json()["total_spend"] == 127.0          # yıl yok: üç sipariş (D3 dahil)
    # önceki yıl verisi: 2025 yalnız sipariş tarihinden geliyor → karşılaştırma açılır
    b = c.get("/api/analiz/portfoy?year=2026").json()["basis"]
    assert b["karsilastirma"]["onceki_yil_verisi"] is True
    # sipariş çekmecesi: onay boş ama sipariş (dönem) tarihi var
    d2 = c.get(f"/api/orders/{_oid(db_path, 'D2')}").json()["order"]
    assert (d2["order_date"], d2["approval_date"], d2["donem_tarihi"]) == ("2025-12-20", None, "2025-12-20")
    assert c.get(f"/api/icgoru/siparis/{_oid(db_path, 'D2')}").status_code == 200


def test_goc_donem_tanimi_degisince_sanal_sutun_yeniden_kurulur(db_path):
    """Dal içi ara sürüm (COALESCE(approval_date, order_date)) ile kurulmuş veritabanı: sanal sütun yeni tanımla kurulur,
    saklı veri birebir (sanal sütun diske yazılmaz)."""
    import app.database as D
    D.init_db()
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1, '01', 'Uyd Firma')")
    c.execute("INSERT INTO purchase_orders(order_no, company_id, order_date, approval_date, order_key) "
              "VALUES('E1', 1, '2026-01-02', '2026-01-09', 'E1')")
    c.execute("DROP INDEX idx_orders_donem")
    c.execute("ALTER TABLE purchase_orders DROP COLUMN donem_tarihi")
    c.execute("ALTER TABLE purchase_orders ADD COLUMN donem_tarihi TEXT GENERATED ALWAYS AS "
              "(COALESCE(approval_date, order_date)) VIRTUAL")
    c.execute("CREATE INDEX idx_orders_donem ON purchase_orders(donem_tarihi)")
    c.commit()
    assert c.execute("SELECT donem_tarihi FROM purchase_orders").fetchone()[0] == "2026-01-09"
    once = c.execute("SELECT * FROM purchase_orders").fetchall()
    c.close()
    D.init_db()
    D.init_db()
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT donem_tarihi FROM purchase_orders").fetchone()[0] == "2026-01-02"
    assert [r[:-1] for r in c.execute("SELECT * FROM purchase_orders").fetchall()] == [r[:-1] for r in once]
    assert c.execute("SELECT 1 FROM sqlite_master WHERE type='index' AND name='idx_orders_donem'").fetchone()
    c.close()


# Canias dökümü dağılımını taklit eden uydurma döküm: sipariş tarihi HER satırda dolu, onay tarihinin çoğu 01.01.1975
# yer tutucu (ERP'nin boş tarihi → içe aktarmada boş). Elle: 10 sipariş, talep = ayın 1'i, sipariş = ayın 3'ü;
# 7'sinde onay 1975 (onay YOK), 3'ünde onay = ayın 8'i.
#   dönem: 10/10 sipariş 2026'da (sipariş tarihinden) · talep → sipariş: 10 × 2 gün → medyan 2, n 10
#   sipariş → onay: yalnız 3 gerçek onay × 5 gün → medyan 5, n 3 · talep → onay: 3 × 7 gün → 7, n 3
#   yer tutucu onay hiçbir süreye girmez: negatif / 0 gün YOK; 7 sipariş "onay tarihi yok" sayılır
CANIAS_BENZERI = [[f"C{i}", "01", "Uyd Ted A", f"Uyd Urun {i}", f"01.{1 + i % 9:02d}.2026", f"03.{1 + i % 9:02d}.2026",
                   ("08." + f"{1 + i % 9:02d}" + ".2026") if i < 3 else "01.01.1975", "1", "10", "10"]
                  for i in range(10)]


def test_onay_cogu_yer_tutucu_siparis_tarihi_dolu_donem_tam_sure_negatif_yok(admin_client, db_path):
    import json as _json
    _yapistir(admin_client, CANIAS_BENZERI, TAM)
    c = admin_client
    c2 = sqlite3.connect(db_path)
    assert c2.execute("SELECT COUNT(*) FROM purchase_orders WHERE approval_date IS NULL").fetchone()[0] == 7
    c2.close()
    # dönem: tamamı 2026'da — liste = Özet = eğilim aynı küme
    assert c.get("/api/orders/?year=2026").json()["total"] == 10
    k = c.get("/api/analytics/kpis?year=2026").json()
    assert (k["order_count"], k["total_spend"]) == (10, 100.0)
    tr = c.get("/api/analytics/monthly-trend?year=2026")
    assert sum(m["order_count"] for m in tr.json()) == 10
    assert _json.loads(tr.headers["x-basis"])["excluded_missing_donem_tarihi"] == 0
    # süreler: yer tutucu onay süreye girmez, negatif yok
    p = c.get("/api/analiz/firma-gostergeleri").json()["satirlar"][0]["performans"]
    assert (p["talep_siparis"]["deger"], p["talep_siparis"]["n"]) == (2, 10)
    assert (p["siparis_onay"]["deger"], p["siparis_onay"]["n"]) == (5, 3)
    items = {i["key"]: i for i in c.get(f"/api/icgoru/firma/{_firma_id(db_path, '01')}").json()["items"]}
    assert (items["donu_talep_onay"]["basis"]["firma_medyan"], items["donu_talep_onay"]["basis"]["records"]) == (7, 3)
    karne = c.get("/api/analytics/lead-time-karne?year=2026").json()
    # Tur 47 A (T5): Talep→Sipariş = talep → SİPARİŞ tarihi (firma göstergesi talep_siparis ile aynı: 10 × 2 gün);
    # eskiden talep → onay (3 × 7) idi — ad ile hesap uyuşmuyordu
    assert karne["phases"]["req_to_order"]["count"] == 10 and karne["phases"]["req_to_order"]["median"] == 2
    assert karne["basis"]["req_to_order"]["excluded_negative"] == 0
    # Tur 47 A (T1): onay yoksa sipariş tarihi başlangıç olur → dışlanmaz; yedek kullanılan kalem sayılır (sessiz değil)
    assert karne["basis"]["excluded_missing_approval_date"] == 0 and karne["basis"]["onay_yok_kalem"] == 7
    kb = c.get("/api/analytics/kpis").json()["basis"]
    assert kb["avg_lead_time"]["excluded_negative"] == 0


def test_donem_mevcut_veride_onay_ile_birebir(admin_client, db_path):
    """Sipariş tarihi yüklenmemiş veri (bugünkü tüm veritabanları): dönem tarihi == onay tarihi, eski davranış aynen."""
    _yapistir(admin_client, DONEM, ONAYSIZ)
    c2 = sqlite3.connect(db_path)
    assert c2.execute("SELECT COUNT(*) FROM purchase_orders WHERE donem_tarihi IS NOT approval_date").fetchone()[0] == 0
    c2.close()
    assert admin_client.get("/api/orders/?year=2025").json()["total"] == 0     # D2 onaysız → eskisi gibi yıla düşmez
    assert [m["month"] for m in admin_client.get("/api/analytics/monthly-trend").json()] == ["2026-03"]


# ─── R1: eş anlamlar + kısaltmalar (tanıma motoru) ────────────────────────────────────────────────────────────────
GERCEK_BASLIK = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme/Hizmet Adı", "VKN/TCKN", "Mlz.Gr", "Malzeme Kodu",
                 "Sipariş Trh.", "Sipariş Onay Tarihi", "Sipariş Tipi", "Miktar", "Birim", "Birim Fiyat", "Para Birimi",
                 "Kur", "Tutar(KDV Hariç)", "Ödeme Şekli", "Ödeme Koşulu", "Teslim Durumu", "Fatura Durumu",
                 "Hizmet Verildi mi?", "Gelen Miktar", "Talep No", "Teklif No", "Dahili Sipariş No", "Onay Bilgileri",
                 "Stok Girişi"]
GERCEK_BEKLENEN = {  # başlık → alan (None = serbest alan)
    "Sipariş No": "order_no", "Firma Kodu": "company_code", "Tedarikçi Adı": "supplier_name",
    "Malzeme/Hizmet Adı": "product_name", "VKN/TCKN": "supplier_vkn", "Mlz.Gr": "malzeme_grubu",
    "Malzeme Kodu": "product_code", "Sipariş Trh.": "order_date", "Sipariş Onay Tarihi": "approval_date",
    "Sipariş Tipi": "order_type", "Miktar": "quantity", "Birim": "unit", "Birim Fiyat": "unit_price",
    "Para Birimi": "currency", "Kur": "exchange_rate", "Tutar(KDV Hariç)": "amount_excl_tax",
    "Ödeme Şekli": "payment_method", "Ödeme Koşulu": "payment_terms", "Teslim Durumu": "delivery_status",
    "Fatura Durumu": "invoice_status", "Hizmet Verildi mi?": None, "Gelen Miktar": "received_qty",
    "Talep No": "req_no", "Teklif No": "rfq_no", "Dahili Sipariş No": "internal_req_no",
    "Onay Bilgileri": "approval_info", "Stok Girişi": "stock_entry_date",
}


def _gercek_satirlar(n=40):
    """Canias dökümü dağılımı: onay tarihinin çoğu 01.01.1975 yer tutucu (Excel tarih hücresi), sipariş tarihi dolu."""
    import datetime as dt
    out = []
    for i in range(n):
        q, p = 1 + i % 9, 10 + 7 * (i % 13)
        onay = dt.datetime(2024, 1, 5 + i % 20) if i % 3 == 0 else dt.datetime(1975, 1, 1)
        out.append([f"PO{1000 + i}", "01", f"Uyd Ted {i % 7}", f"Uyd Malzeme {i % 11}", f"{1111111110 + i % 7}",
                    f"GR{i % 4}", f"MK{i % 11}", f"2024-01-{1 + i % 20:02d}", onay, "Normal", q,
                    "Adet", p, "TRY", 1, q * p, "Havale", "30 Gün", "Teslim Edildi", "Faturalandı", "Hayır", q,
                    f"T{i}", f"TK{i}", f"D{i}", "Uyd Onaylayan", f"2024-02-{1 + i % 20:02d}"])
    return out


def _tani_esleme(basliklar, satirlar, ogrenilen=None):
    from app.services.tanima.atama import KESIN, ONERI, tani
    t = tani(basliklar, satirlar, "orders", ogrenilen=ogrenilen)
    return {basliklar[r["sutun"]]: f for f, r in t.items() if r["sutun"] is not None and r["kademe"] in (KESIN, ONERI)}


def test_gercek_27_baslik_hepsi_eslesir():
    assert set(GERCEK_BEKLENEN) == set(GERCEK_BASLIK) and len(GERCEK_BASLIK) == 27
    bulunan = _tani_esleme(GERCEK_BASLIK, _gercek_satirlar())
    assert {h: bulunan.get(h) for h in GERCEK_BASLIK} == GERCEK_BEKLENEN


@pytest.mark.parametrize("baslik, alan", [
    ("Mlz.Gr", "malzeme_grubu"), ("Mlz Gr", "malzeme_grubu"), ("Malzeme Grb.", "malzeme_grubu"),
    ("Stok Girişi", "stock_entry_date"), ("Sipariş Trh.", "order_date"), ("Sipariş Tar.", "order_date"),
    ("Doc Date", "order_date"), ("Sipariş Onay Trh.", "approval_date"),
])
def test_kisaltma_ve_es_anlam(baslik, alan):
    basliklar = ["Sipariş No", "Miktar", baslik]
    deger = "2024-01-05" if alan.endswith("_date") else "GR1"
    satirlar = [[f"PO{i}", "1", deger] for i in range(20)]
    assert _tani_esleme(basliklar, satirlar).get(baslik) == alan


def test_ogrenilmis_siparis_tarihi_onay_eslemesi_bozulmaz():
    """Daha önce 'Sipariş Tarihi' → onay tarihi olarak öğrenilmiş şablon (T24A öncesi) aynen sürer."""
    from app.services.tanima.ogrenme import anahtar
    basliklar = ["Sipariş No", "Sipariş Tarihi", "Miktar"]
    satirlar = [[f"PO{i}", "2024-01-05", "1"] for i in range(20)]
    assert _tani_esleme(basliklar, satirlar).get("Sipariş Tarihi") == "order_date"
    og = {anahtar("Sipariş Tarihi"): {"approval_date": 1}}
    assert _tani_esleme(basliklar, satirlar, og).get("Sipariş Tarihi") == "approval_date"


# ─── Çevirme gün sayısı (kolon istenmez, tarihlerden) ─────────────────────────────────────────────────────────────
def test_cevirme_gun_tarihlerden_hazir_sutun_yedek(admin_client, db_path):
    from app.filters import cevirme_gun_sql
    _yapistir(admin_client, DONEM, TAM)
    c2 = sqlite3.connect(db_path)
    c2.execute("UPDATE purchase_orders SET approval_to_order_days = 99")      # hazır sütun yüklenmiş gibi
    c2.execute("INSERT INTO purchase_orders(order_no, company_id, approval_to_order_days, order_key) "
               "SELECT 'D9', company_id, 7, 'D9' FROM purchase_orders WHERE order_no='D1'")
    c2.commit()
    got = dict(c2.execute(f"SELECT po.order_no, {cevirme_gun_sql()} FROM purchase_orders po").fetchall())
    c2.close()
    # D1/D2 tarihlerden (hazır sütun 99 yok sayılır); D3, D9 tarihsiz → hazır sütun (yedek)
    assert got == {"D1": 4, "D2": 19, "D3": 99, "D9": 7}
    # Performans firma göstergeleri talep → sipariş ile AYNI sipariş değerleri (medyan [4, 19] = 11,5)
    fg = admin_client.get("/api/analiz/firma-gostergeleri").json()
    p = next(s for s in fg["satirlar"] if s["company_code"] == "01")["performans"]
    assert (p["talep_siparis"]["deger"], p["talep_siparis"]["n"]) == (11.5, 2)
    ov = admin_client.get("/api/orders/stats/overview").json()
    assert ov["avg_lead_time_days"] == pytest.approx((4 + 19 + 99 + 7) / 4)


def test_cevirme_gun_siparis_tarihi_yoksa_eski_deger_aynen(admin_client, db_path):
    _yapistir(admin_client, DONEM, ONAYSIZ)
    c2 = sqlite3.connect(db_path)
    c2.execute("UPDATE purchase_orders SET approval_to_order_days = CASE order_no WHEN 'D1' THEN 3 ELSE NULL END")
    c2.commit()
    c2.close()
    assert admin_client.get("/api/orders/stats/overview").json()["avg_lead_time_days"] == 3


# ─── Çok kalemli sipariş: başlık alanı boş/yer tutucu kalem DOLU değeri ezmez (Canias dökümü) ──────────────
# Kural (importer BASLIK_BIRLESTIRME): aynı yüklemede aynı siparişin kalemleri arasında boş (ya da 1975 → boş) değer
# önceki dolu değeri EZMEZ; birden çok farklı dolu değer → tarihlerde EN ERKEN, metinde İLK dolu. Satır sırasından ve
# yükleme kipinden (ekle/güncelle · tümünü yaz) bağımsız (tarih + boş/dolu için).
import itertools as _it

BASLIK_OK = BASLIK + ["Ödeme Koşulu"]
TAM_OK = {**TAM, "payment_terms": 10}
COK_KALEM = [
    ["K1", "01", "Uyd Ted A", "Uyd Urun 1", "", "03.02.2026", "01.01.1975", "1", "10", "10", ""],
    ["K1", "01", "Uyd Ted A", "Uyd Urun 2", "01.02.2026", "03.02.2026", "10.02.2026", "1", "10", "10", "30 Gün"],
    ["K1", "01", "Uyd Ted A", "Uyd Urun 3", "", "03.02.2026", "01.01.1975", "1", "10", "10", ""],
    ["K2", "01", "Uyd Ted A", "Uyd Urun 1", "01.02.2026", "", "12.02.2026", "1", "5", "5", ""],
    ["K2", "01", "Uyd Ted A", "Uyd Urun 2", "", "04.02.2026", "08.02.2026", "1", "5", "5", ""],
]


def _yukle_kip(c, satirlar, kip):
    r = c.post("/api/import/paste/apply", json={
        "metin": _metin(satirlar, BASLIK_OK), "ilk_satir_baslik": True, "data_type": "orders", "mapping": TAM_OK,
        "mode": kip, "match_key": "order_no", "dry_run": False, "binlik_nokta": False, "gerekce": "",
        "replace_onay": kip == "replace"})
    assert r.status_code == 200, r.text[:600]


def _baslik(db_path):
    c = sqlite3.connect(db_path)
    try:
        return {r[0]: r[1:] for r in c.execute(
            "SELECT order_no, request_date, order_date, approval_date, payment_terms FROM purchase_orders "
            "ORDER BY order_no")}
    finally:
        c.close()


BEKLENEN_BASLIK = {"K1": ("2026-02-01", "2026-02-03", "2026-02-10", "30 Gün"),
                   "K2": ("2026-02-01", "2026-02-04", "2026-02-08", None)}   # K2 onay: 12.02 ve 08.02 → en erken


@pytest.mark.parametrize("kip", ["merge", "replace"])
def test_cok_kalemli_siparis_bos_kalem_dolu_basligi_ezmez_sira_bagimsiz(admin_client, db_path, kip):
    k1, k2 = COK_KALEM[:3], COK_KALEM[3:]
    for p1 in _it.permutations(k1):
        for p2 in _it.permutations(k2):
            _yukle_kip(admin_client, list(p1) + list(p2), kip)
            assert _baslik(db_path) == BEKLENEN_BASLIK, (kip, [r[3] for r in p1 + p2])
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM order_items").fetchone()[0] == 5          # kalemler ikilenmez
    c.close()


def test_cok_kalemli_siparis_sonraki_yukleme_yeni_degeri_yazar(admin_client, db_path):
    """Kural YALNIZ aynı yüklemenin kalemleri arasında: sonraki yükleme dosyadaki (birleştirilmiş) değeri yazar."""
    _yukle_kip(admin_client, COK_KALEM, "merge")
    yeni = [r[:6] + (["15.02.2026"] if r[6] != "01.01.1975" else [r[6]]) + r[7:] if r[0] == "K1" else r
            for r in COK_KALEM]
    _yukle_kip(admin_client, yeni, "merge")
    assert _baslik(db_path)["K1"][2] == "2026-02-15"
