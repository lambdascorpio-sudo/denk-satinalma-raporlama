"""Sipariş kalemi yenileme (Tur 6 importer-fix, yüzey: içe aktarma motoru). Tüm veri UYDURMA.

Hata: birleştirme (merge — ekranın varsayılan modu) aynı dökümü yeniden yükleyince sipariş başlığı güncelleniyor
ama kalem koşulsuz yeniden ekleniyordu → kalemler ve harcama İKİ KATINA çıkıyordu.
Kural (`importer.KalemYenileme`): dosya, içindeki siparişlerin kalemleri için tek doğruluk kaynağıdır — mevcut
sipariş çalıştırmada ilk görüldüğünde eski kalemleri silinir, sonraki satırları eklenir; dosyada olmayan
siparişe dokunulmaz; REPLACE değişmez. Silinen/eklenen sayılar yanıtta (önizleme = kuru çalıştırma dahil).
"""
import io
import json
import sqlite3

import openpyxl

BASLIK = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Kodu", "Malzeme Adı", "Onay Tarihi",
          "Tutar (KDV Hariç)", "Miktar", "Dahili Sipariş No"]
ESLEME = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_code": 3, "product_name": 4,
          "approval_date": 5, "amount_excl_tax": 6, "quantity": 7, "internal_req_no": 8}

# Üç kalemli A (firma 01), tek kalemli B (firma 01), aynı numaralı A başka firmada (02): numaralar firma başına
# 1'den başlar — bir firmanın yeniden yüklenmesi diğerinin aynı numaralı siparişine dokunmamalı.
A3 = [["UYD-A", "01", "Uyd Ted 1", "UK-1", "Uyd Urun 1", "05.01.2026", "100", "1", "UD-1"],
      ["UYD-A", "01", "Uyd Ted 1", "UK-2", "Uyd Urun 2", "05.01.2026", "200", "2", "UD-1"],
      ["UYD-A", "01", "Uyd Ted 1", "UK-3", "Uyd Urun 3", "05.01.2026", "300", "3", "UD-1"]]
B1 = [["UYD-B", "01", "Uyd Ted 2", "UK-4", "Uyd Urun 4", "06.01.2026", "40", "4", "UD-2"]]
A_02 = [["UYD-A", "02", "Uyd Ted 3", "UK-5", "Uyd Urun 5", "07.01.2026", "7", "1", "UD-9"]]


def _metin(satirlar):
    return "".join("\t".join(r) + "\r\n" for r in [BASLIK] + satirlar)


def _yapistir(c, satirlar, *, mode="merge", dry_run=False, data_type="orders", match_key="order_no",
              esleme=None):
    r = c.post("/api/import/paste/apply", json={
        "metin": _metin(satirlar), "ilk_satir_baslik": True, "data_type": data_type,
        "mapping": esleme or ESLEME, "mode": mode, "replace_onay": mode == "replace", "match_key": match_key, "dry_run": dry_run,
        "binlik_nokta": False})
    assert r.status_code == 200, r.text[:500]
    j = r.json()
    assert j["errors"] == [], j["errors"]
    return j


def _dosya(c, satirlar, *, mode="merge"):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(BASLIK)
    for s in satirlar:
        ws.append(s)
    b = io.BytesIO()
    wb.save(b)
    r = c.post("/api/import/apply", files={"file": ("uyd.xlsx", b.getvalue(), "application/octet-stream")},
               data={"data_type": "orders", "mapping_json": json.dumps(ESLEME), "mode": mode, "replace_onay": str(mode == "replace").lower(),
                     "match_key": "order_no", "dry_run": "false"})
    assert r.status_code == 200, r.text[:500]
    return r.json()


def _db(db_path):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    return c


def _ozet(db_path):
    """(kalem sayısı, toplam tutar, sipariş sayısı)"""
    c = _db(db_path)
    try:
        n, t = c.execute("SELECT COUNT(*), ROUND(COALESCE(SUM(amount_excl_tax), 0), 2) FROM order_items").fetchone()
        return n, t, c.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0]
    finally:
        c.close()


def _kalemler(db_path, order_no, firma="01", source="SA"):
    c = _db(db_path)
    try:
        return [dict(r) for r in c.execute(
            "SELECT oi.id, oi.amount_excl_tax AS tutar, p.code AS urun FROM order_items oi "
            "JOIN purchase_orders po ON po.id = oi.order_id JOIN companies co ON co.id = po.company_id "
            "LEFT JOIN products p ON p.id = oi.product_id "
            "WHERE po.order_no=? AND co.code=? AND po.source=? ORDER BY oi.id", (order_no, firma, source))]
    finally:
        c.close()


def _ozet_anahtar(j):
    return {k: j.get(k) for k in ("items_replaced_orders", "items_deleted", "items_inserted")}


# ── 1. Aynı döküm iki kez (varsayılan mod) → kalem ve tutar AYNI ─────────────

def test_ayni_dokum_iki_kez_birlestirme_kalem_ve_tutar_ayni(admin_client, db_path):
    satirlar = A3 + B1 + A_02
    j1 = _yapistir(admin_client, satirlar)
    once = _ozet(db_path)
    assert once == (5, 647.0, 3)
    assert _ozet_anahtar(j1) == {"items_replaced_orders": 0, "items_deleted": 0, "items_inserted": 5}

    j2 = _yapistir(admin_client, satirlar)
    assert _ozet(db_path) == once                      # eski hata: (10, 1294.0, 3)
    assert _ozet_anahtar(j2) == {"items_replaced_orders": 3, "items_deleted": 5, "items_inserted": 5}
    assert (j2["inserted"], j2["updated"]) == (0, 3)   # 17A: tekil sipariş (A, B, A/02) güncellendi (eskiden satır: 5)

    _yapistir(admin_client, satirlar)                  # üçüncü kez de aynı
    assert _ozet(db_path) == once


def test_ayni_excel_dosyasi_iki_kez_birlestirme_ayni(admin_client, db_path):
    """Dosya yolu da aynı hattan (tek yardımcı): yapıştırma ile aynı sonuç."""
    satirlar = A3 + B1
    _dosya(admin_client, satirlar)
    once = _ozet(db_path)
    j = _dosya(admin_client, satirlar)
    assert _ozet(db_path) == once == (4, 640.0, 2)
    assert _ozet_anahtar(j) == {"items_replaced_orders": 2, "items_deleted": 4, "items_inserted": 4}


def test_dahili_no_eslemesiyle_iki_kez_birlestirme_ayni(admin_client, db_path):
    satirlar = A3 + B1
    _yapistir(admin_client, satirlar, match_key="internal_req_no")
    once = _ozet(db_path)
    j = _yapistir(admin_client, satirlar, match_key="internal_req_no")
    assert _ozet(db_path) == once == (4, 640.0, 2)
    assert j["items_replaced_orders"] == 2


# ── 2. Siparişin kalem sayısı değişti (3 → 2) → sonuç 2 ─────────────────────

def test_kalem_sayisi_azalan_siparis_dosyadaki_kadar(admin_client, db_path):
    _yapistir(admin_client, A3 + B1)
    yeni = [A3[0], [*A3[2][:6], "350", "3", "UD-1"]]   # UK-2 çıktı, UK-3 tutarı değişti
    j = _yapistir(admin_client, yeni)
    a = _kalemler(db_path, "UYD-A")
    assert [(k["urun"], k["tutar"]) for k in a] == [("UK-1", 100.0), ("UK-3", 350.0)]
    assert _ozet_anahtar(j) == {"items_replaced_orders": 1, "items_deleted": 3, "items_inserted": 2}


# ── 3. Dosyada olmayan sipariş aynen kalır (başka firma / başka kaynak dahil) ─

def test_dosyada_olmayan_siparis_aynen_kalir(admin_client, db_path):
    _yapistir(admin_client, A3 + B1 + A_02)
    b_once, a02_once = _kalemler(db_path, "UYD-B"), _kalemler(db_path, "UYD-A", firma="02")
    _yapistir(admin_client, A3[:1])                    # yalnız firma 01'in A siparişi, tek kalem
    assert _kalemler(db_path, "UYD-B") == b_once       # id'ler dahil birebir
    assert _kalemler(db_path, "UYD-A", firma="02") == a02_once
    assert len(_kalemler(db_path, "UYD-A")) == 1


def test_eski_sd_yuklemesi_ayni_siparisi_gunceller(admin_client, db_path):
    """T16B: SA/SD ayrımı yok — eski `orders_sd` istemcisinin yüklemesi aynı sipariş kaydına yazar (ayrı kayıt açmaz)."""
    _yapistir(admin_client, A3, data_type="orders_sd")
    once = _kalemler(db_path, "UYD-A")
    assert once and _kalemler(db_path, "UYD-A", source="SD") == []
    _yapistir(admin_client, A3)
    _yapistir(admin_client, A3)
    assert _kalemler(db_path, "UYD-A") == once
    assert _kalemler(db_path, "UYD-A", source="SD") == []


# ── 4. Çok kalemli sipariş tek çalıştırmada tüm kalemleriyle gelir ───────────

def test_cok_kalemli_siparis_tek_calistirmada_tum_kalemler(admin_client, db_path):
    j = _yapistir(admin_client, A3)                    # yeni sipariş: silme yok
    assert [k["urun"] for k in _kalemler(db_path, "UYD-A")] == ["UK-1", "UK-2", "UK-3"]
    assert _ozet_anahtar(j) == {"items_replaced_orders": 0, "items_deleted": 0, "items_inserted": 3}
    j = _yapistir(admin_client, A3 + [[*A3[0][:3], "UK-6", "Uyd Urun 6", "05.01.2026", "60", "6", "UD-1"]])
    assert [k["urun"] for k in _kalemler(db_path, "UYD-A")] == ["UK-1", "UK-2", "UK-3", "UK-6"]  # yalnız son değil
    assert _ozet_anahtar(j) == {"items_replaced_orders": 1, "items_deleted": 3, "items_inserted": 4}


def test_dosyada_dagink_satirli_siparis_tek_kez_silinir(admin_client, db_path):
    """Aynı siparişin satırları dosyada arada başka sipariş olacak biçimde dağınık: ilk görülüşte bir kez silinir."""
    _yapistir(admin_client, A3 + B1)
    j = _yapistir(admin_client, [A3[0], B1[0], A3[1], A3[2]])
    assert [k["urun"] for k in _kalemler(db_path, "UYD-A")] == ["UK-1", "UK-2", "UK-3"]
    assert _ozet(db_path) == (4, 640.0, 2)
    assert _ozet_anahtar(j) == {"items_replaced_orders": 2, "items_deleted": 4, "items_inserted": 4}


# ── 5. REPLACE davranışı aynı ────────────────────────────────────────────────

def test_replace_davranisi_degismedi(admin_client, db_path):
    _yapistir(admin_client, A3 + B1)
    j = _yapistir(admin_client, A3[:2], mode="replace")
    assert _ozet(db_path) == (2, 300.0, 1)            # kaynak tamamen yeniden yazıldı; B gitti
    assert _ozet_anahtar(j) == {"items_replaced_orders": 0, "items_deleted": 0, "items_inserted": 2}
    j = _yapistir(admin_client, A3[:2], mode="replace")
    assert _ozet(db_path) == (2, 300.0, 1)
    assert (j["inserted"], j["updated"]) == (1, 0)   # 17A: tek sipariş açıldı; 2. satırı 'güncellendi' sayılmaz


# ── 6. Önizleme (kuru çalıştırma) sayıları gösterir, veri değişmez ───────────

def test_onizleme_sayilari_gosterir_veri_degismez(admin_client, db_path):
    _yapistir(admin_client, A3 + B1)
    once = _ozet(db_path)
    j = _yapistir(admin_client, A3[:2] + B1, dry_run=True)
    assert j["dry_run"] is True
    assert _ozet_anahtar(j) == {"items_replaced_orders": 2, "items_deleted": 4, "items_inserted": 3}
    assert _ozet(db_path) == once


def test_siparis_disi_turde_ozet_yok(admin_client, db_path):
    qm = {"internal_req_no": 8, "company_code": 1, "supplier_name": 2, "product_name": 4, "price": 6,
          "quantity": 7, "quote_date": 5}
    j = _yapistir(admin_client, A3, data_type="quotes", esleme=qm)
    assert _ozet_anahtar(j) == {"items_replaced_orders": None, "items_deleted": None, "items_inserted": None}


# ── 7. Referans bütünlüğü: kırılan bağ yok ───────────────────────────────────

def test_referans_kirilmaz(admin_client, db_path):
    """Kalem id'sine kalıcı referans veren tablo yok (bulgu durumu kural+kapsam karmasıyla, izleme listesi
    sipariş/ürün/tedarikçi id'siyle tutulur). Sipariş id'si yeniden yüklemede KORUNUR → izleme listesi bağı kalır;
    yetim kalem yok; yabancı anahtar denetimi temiz."""
    _yapistir(admin_client, A3 + B1)
    c = _db(db_path)
    oid = c.execute("SELECT id FROM purchase_orders WHERE order_no='UYD-A'").fetchone()[0]
    c.execute("INSERT INTO watchlist(entity_type, entity_id, note) VALUES('order', ?, 'uyd')", (oid,))
    c.commit()
    c.close()
    _yapistir(admin_client, A3[:2] + B1)
    c = _db(db_path)
    try:
        assert c.execute("SELECT id FROM purchase_orders WHERE order_no='UYD-A'").fetchone()[0] == oid
        assert c.execute("SELECT COUNT(*) FROM watchlist w JOIN purchase_orders po ON po.id = w.entity_id "
                         "WHERE w.entity_type='order'").fetchone()[0] == 1
        assert c.execute("SELECT COUNT(*) FROM order_items WHERE order_id NOT IN "
                         "(SELECT id FROM purchase_orders)").fetchone()[0] == 0
        assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    finally:
        c.close()
