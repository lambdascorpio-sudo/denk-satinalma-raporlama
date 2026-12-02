"""Sipariş Yükleme Tipi (karar 2026-10-04, şema onaylı: "nakliye kolon olarak siparişte gelecek, dahil mi hariç mi"):
order_items.yukleme_tipi (satır düzeyi) · teklifle AYNI takma ad + AYNI normalleştirici · göç (birebir + idempotent +
extra'dan geri kazanım) · sipariş düzeyi tek/karışık · "kime ait" tek sözlük · çekmece kesin/hariç-kalemsiz/çelişki ·
Analizler › Nakliye sipariş dağılımı (firma kapsamı) · çelişki bulgusu sipariş kaynağı · BT sütun durumu.
Veri UYDURMA; ERP dökümü yalnız BAŞLIK adıyla."""
import json
import re
import sqlite3
from pathlib import Path

import pytest

from app.services import importer as IM
from tests.test_veri_girisi import SIZINTI, _Bellek, _kural, _oneri, nakliyeli  # noqa: F401 (fixture)

KIME_AIT = {"nakliye_dahil": "Nakliye dahil", "nakliye_haric": "Nakliye hariç",
            "kendi_aracimiz": "Kendi aracımız", "kargo": "Kargo",
            "kargo_karsi_odemeli": "Kargo (karşı ödemeli)"}


def _kalem_tipi(db_path, order_id, tip, product_id=1):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET yukleme_tipi = ? WHERE order_id = ? AND product_id = ?", (tip, order_id, product_id))
    c.commit()
    c.close()


def _quote_tipi(db_path, qid, tip):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE quotes SET yukleme_tipi = ? WHERE id = ?", (tip, qid))
    c.commit()
    c.close()


# ─── Takma ad + normalleştirme (teklifle AYNI liste, AYNI fonksiyon) ─────────────────────────────────────────────

def test_siparis_yukleme_tipi_basligi_taninir_ayni_takma_ad():
    o = _oneri(["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Birim Fiyat", "Yükleme Tipi",
                "Ödeme Koşulu"], "orders")
    assert o["Yükleme Tipi"] == "yukleme_tipi"
    assert o["Ödeme Koşulu"] == "payment_terms" and o["Birim Fiyat"] == "unit_price"     # eski tanınanlar bozulmadı
    assert IM.alan_takma_adlari("yukleme_tipi", "orders") == IM.alan_takma_adlari("yukleme_tipi", "quotes")


SH = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Miktar", "Birim Fiyat", "Para Birimi", "Yükleme Tipi"]
SM = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "quantity": 4, "unit_price": 5,
      "currency": 6, "yukleme_tipi": 7}


def test_siparis_yukleme_tipi_kaleme_yazilir_bilinmeyen_sayilir(admin_client, db_path):
    rows = [["UP-1", "Z01", "Uyd Ted A", "Uyd Vida", 1, 10.0, "TRY", "NAKLİYE HARİÇ"],
            ["UP-1", "Z01", "Uyd Ted A", "Uyd Somun", 1, 5.0, "TRY", "Kargo Karşı Ödemeli"],
            ["UP-1", "Z01", "Uyd Ted A", "Uyd Pul", 1, 2.0, "TRY", "Uydurma Şart"],
            ["UP-1", "Z01", "Uyd Ted A", "Uyd Civata", 1, 3.0, "TRY", None]]
    j = IM.apply_mapping(_Bellek(SH, rows), "orders", SM)
    c = sqlite3.connect(db_path)
    try:
        r = c.execute("SELECT p.name, oi.yukleme_tipi, oi.extra FROM order_items oi JOIN products p ON p.id = oi.product_id "
                      "ORDER BY oi.id").fetchall()
    finally:
        c.close()
    assert [x[1] for x in r] == ["nakliye_haric", "kargo_karsi_odemeli", None, None]
    assert json.loads(r[2][2])["yukleme_tipi"] == "Uydurma Şart"                  # ham değer kaybolmaz
    assert r[3][2] is None or "yukleme_tipi" not in json.loads(r[3][2])          # boş hücre: sayılmaz, extra'ya düşmez
    assert j["quality"]["unknown_status"]["fields"] == {"yukleme_tipi": 1}


# ─── Göç: birebir + idempotent + extra'dan geri kazanım (ayrı fonksiyon, ayrı sayım) ─────────────────────────────

def test_goc_siparis_yukleme_birebir_idempotent_geri_kazanim(db_path):
    from app import database
    database.init_db()
    c = sqlite3.connect(db_path)
    c.execute("ALTER TABLE order_items DROP COLUMN yukleme_tipi")
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'Z01', 'Uyd Firma');
        INSERT INTO suppliers(id, name) VALUES (1, 'Uyd Ted A');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id) VALUES (1, 'UP-1', 1, 1);
        INSERT INTO field_registry(key, label, entity, source) VALUES
            ('yukleme_tipi', 'Yükleme Tipi', 'order_items', 'serbest'), ('proje_x', 'Proje X', 'order_items', 'serbest');
        INSERT INTO settings(key, value) VALUES ('goc_veri_girisi', '{"onceki": 1}');
    """)
    ex = [json.dumps({"yukleme_tipi": "Nakliye Dahil", "proje_x": "P1"}, ensure_ascii=False),
          json.dumps({"yukleme_tipi": "Uydurma Şart"}, ensure_ascii=False), None]
    for i, e in enumerate(ex, 1):
        c.execute("INSERT INTO order_items(id, order_id, unit_price, quantity, extra) VALUES (?, 1, ?, 1, ?)",
                  (i, 10.0 * i, e))
    c.commit()

    def satirlar():
        c.row_factory = sqlite3.Row
        out = {r["id"]: {k: r[k] for k in r.keys() if k not in ("yukleme_tipi", "extra")}
               for r in c.execute("SELECT * FROM order_items ORDER BY id")}
        c.row_factory = None
        return out
    once = satirlar()
    sayim = database.goc_siparis_yukleme(c)
    c.commit()
    assert satirlar() == once                                                   # birebir
    r = c.execute("SELECT id, yukleme_tipi, extra FROM order_items ORDER BY id").fetchall()
    assert r[0][:2] == (1, "nakliye_dahil") and json.loads(r[0][2]) == {"proje_x": "P1"}
    assert r[1][1] is None and json.loads(r[1][2]) == {"yukleme_tipi": "Uydurma Şart"}   # tanınmayan extra'da KALDI
    assert r[2] == (3, None, None)
    beklenen = {"order_items": {"yukleme_tipi": {"tasinan": 1, "bilinmiyor": 0, "ayristirilamadi": 1}}}
    assert sayim == beklenen
    assert json.loads(c.execute("SELECT value FROM settings WHERE key='goc_siparis_yukleme'").fetchone()[0]) == beklenen
    # önceki göçün sayımı EZİLMEDİ (ayrı anahtar)
    assert json.loads(c.execute("SELECT value FROM settings WHERE key='goc_veri_girisi'").fetchone()[0]) == {"onceki": 1}
    durum = [tuple(x) for x in c.execute("SELECT id, yukleme_tipi, extra FROM order_items ORDER BY id")]
    assert database.goc_siparis_yukleme(c) is None                              # idempotent
    database._migrate(c)
    assert [tuple(x) for x in c.execute("SELECT id, yukleme_tipi, extra FROM order_items ORDER BY id")] == durum
    c.close()


def test_goc_siparis_yukleme_bos_veritabaninda_sutun_var_sayim_yok(db_path):
    from app import database
    database.init_db()
    c = sqlite3.connect(db_path)
    try:
        assert "yukleme_tipi" in {r[1] for r in c.execute("PRAGMA table_info(order_items)")}
        assert c.execute("SELECT 1 FROM settings WHERE key='goc_siparis_yukleme'").fetchone() is None
    finally:
        c.close()


# ─── Sipariş düzeyi değer (tek yardımcı) + kime ait sözlüğü ──────────────────────────────────────────────────────

def test_siparis_duzeyi_tek_karisik_bilinmiyor():
    from app.services.analytics import nakliye as N
    assert N.siparis_yukleme_degeri(["nakliye_haric", "nakliye_haric"])["yukleme_tipi"] == "nakliye_haric"
    k = N.siparis_yukleme_degeri(["nakliye_haric", "kargo", "nakliye_haric"])
    assert k["yukleme_tipi"] == "karisik" and k["karisik"] is True
    assert {d["yukleme_tipi"]: d["kalem"] for d in k["dagilim"]} == {"nakliye_haric": 2, "kargo": 1}
    # kısmen boş = karışık (teklif B2 kuralıyla aynı): bilinmeyen kalem dağılımda ayrı
    kb = N.siparis_yukleme_degeri(["nakliye_dahil", None])
    assert kb["yukleme_tipi"] == "karisik" and {d["yukleme_tipi"]: d["kalem"] for d in kb["dagilim"]} == {
        "nakliye_dahil": 1, "bilinmiyor": 1}
    assert N.siparis_yukleme_degeri([None, None]) is None and N.siparis_yukleme_degeri([]) is None
    assert N.siparis_yukleme_degeri(["kargo"])["kime_ait"] == "Kargo"


def test_kime_ait_tek_sozluk_sunucu_ve_ekran_ayni():
    from app.services.analytics import nakliye as N
    assert N.KIME_AIT == KIME_AIT and set(N.KIME_AIT) == set(IM.YUKLEME_TIPLERI)
    ts = (Path(__file__).resolve().parents[1] / "web/src/drawer/teklifKarsilastirmaVeri.ts").read_text(encoding="utf-8")
    blok = re.search(r"export const YUKLEME_TIPI_ADI[^{]*\{(.*?)\n\}", ts, re.S).group(1)
    assert dict(re.findall(r"(\w+): '([^']*)'", blok)) == KIME_AIT


# ─── Sipariş çekmecesi › Nakliye ─────────────────────────────────────────────────────────────────────────────────

def test_cekmece_sutun_yokken_eski_davranis(nakliyeli):
    _kural(nakliyeli)
    d = nakliyeli.get("/api/orders/4").json()["nakliye"]
    assert d["siparis"] is None and d["ayri_nakliye"] == {"yok": "dahil olabilir, bilinmiyor"}
    assert d["haric_kalemsiz"] is False and d["teklif_farki"] is None
    # bağlı teklif etiketi kime-ait sözlüğünden
    d1 = nakliyeli.get("/api/orders/1").json()["nakliye"]
    assert d1["teklif"]["etiket"] == KIME_AIT["nakliye_haric"]


def test_cekmece_siparis_haric_kalemsiz_kesin_bilgi(nakliyeli, db_path):
    _kural(nakliyeli)
    _kalem_tipi(db_path, 4, "nakliye_haric")
    r = nakliyeli.get("/api/orders/4")
    d = r.json()["nakliye"]
    assert d["siparis"]["yukleme_tipi"] == "nakliye_haric" and d["siparis"]["kime_ait"] == KIME_AIT["nakliye_haric"]
    assert d["haric_kalemsiz"] is True and "kalemi bulunamadı" in d["haric_kalemsiz_notu"]
    assert "dahil olabilir" not in json.dumps(d["ayri_nakliye"], ensure_ascii=False)   # bilinen bilgi "bilinmiyor" denmez
    assert d["ayri_nakliye"]["yok"].startswith("Siparişte: Nakliye hariç")


def test_cekmece_siparis_dahil_ayri_nakliye_celiski_kaynak_siparis(nakliyeli, db_path):
    _kural(nakliyeli)
    _kalem_tipi(db_path, 1, "nakliye_dahil")                                    # UP-1: kesin ayrı nakliye 50 var
    d = nakliyeli.get("/api/orders/1").json()["nakliye"]
    assert d["celiski"] is True and d["celiski_kaynagi"] == "siparis"
    assert d["haric_kalemsiz"] is False
    # bağlı teklif "hariç" ↔ sipariş "dahil" → teklifte X, siparişte Y
    assert d["teklif_farki"] == {"teklif": "nakliye_haric", "siparis": "nakliye_dahil",
                                 "not": f"teklifte {KIME_AIT['nakliye_haric']}, siparişte {KIME_AIT['nakliye_dahil']}"}


def test_cekmece_siparis_kesin_teklif_dahil_celiski_sayilmaz(nakliyeli, db_path):
    _kural(nakliyeli)
    _quote_tipi(db_path, 1, "nakliye_dahil")
    d = nakliyeli.get("/api/orders/1").json()["nakliye"]
    assert d["celiski"] is True and d["celiski_kaynagi"] == "teklif"             # sütun yok → teklif kaynağı
    _kalem_tipi(db_path, 1, "nakliye_haric")
    d = nakliyeli.get("/api/orders/1").json()["nakliye"]
    assert d["celiski"] is False and d["celiski_kaynagi"] is None                # sipariş kesin bilgi kazanır
    assert d["teklif_farki"]["teklif"] == "nakliye_dahil" and d["teklif_farki"]["siparis"] == "nakliye_haric"


def test_cekmece_karisik_siparis_kesin_degil(nakliyeli, db_path):
    _kural(nakliyeli)
    _kalem_tipi(db_path, 4, "nakliye_haric")
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax, yukleme_tipi) "
              "VALUES (4, 1, 1, 10.0, 10.0, 'kargo')")
    c.commit()
    c.close()
    d = nakliyeli.get("/api/orders/4").json()["nakliye"]
    assert d["siparis"]["yukleme_tipi"] == "karisik" and d["siparis"]["kime_ait"] is None
    assert d["haric_kalemsiz"] is False and d["teklif_farki"] is None


def test_cekmece_kural_yokken_siparis_bilgisi_doner(nakliyeli, db_path):
    _kalem_tipi(db_path, 4, "nakliye_haric")
    d = nakliyeli.get("/api/orders/4").json()["nakliye"]
    assert d["kural_tanimli"] is False and d["siparis"]["yukleme_tipi"] == "nakliye_haric"
    assert d["ayri_nakliye"] == {"yok": "Siparişte: Nakliye hariç"}
    # kural yokken hiçbir kalem nakliye sayılmaz → UP-1'in nakliye satırı (boş) da kalemdir: kısmen boş = karışık
    _kalem_tipi(db_path, 1, "nakliye_haric")
    assert nakliyeli.get("/api/orders/1").json()["nakliye"]["siparis"]["yukleme_tipi"] == "karisik"
    assert d["haric_kalemsiz"] is False                                         # kural yok: kalem aranamaz, iddia yok


# ─── Analizler › Nakliye: siparişlerde yükleme tipi ──────────────────────────────────────────────────────────────

def test_analiz_siparis_yukleme_veri_yokken_acilir_mesaji(nakliyeli):
    _kural(nakliyeli)
    s = nakliyeli.get("/api/analytics/nakliye").json()["siparis_yukleme"]
    assert s["veri_yok"] is True and s["bilinen"] == 0 and s["dagilim"] == []
    assert "Sipariş dökümüne Yükleme Tipi sütunu eklenince açılır" in s["neden"]


def test_analiz_siparis_yukleme_dagilimi_ve_firma_kapsami(nakliyeli, db_path):
    from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil
    _kural(nakliyeli)
    _kalem_tipi(db_path, 1, "nakliye_haric")
    _kalem_tipi(db_path, 4, "nakliye_dahil")
    _kalem_tipi(db_path, 5, "kargo")                                            # firma B (SIZINTI tutarı)
    s = nakliyeli.get("/api/analytics/nakliye").json()["siparis_yukleme"]
    assert s["veri_yok"] is False and s["bilinen"] == 3 and s["siparis"] == 3   # yalnız-nakliye siparişleri sayılmaz
    d = {x["yukleme_tipi"]: x for x in s["dagilim"]}
    assert (d["nakliye_haric"]["siparis"], d["nakliye_haric"]["tutar_try"]) == (1, 1000.0)
    assert (d["nakliye_dahil"]["siparis"], d["nakliye_dahil"]["tutar_try"]) == (1, 500.0)
    assert d["nakliye_dahil"]["kime_ait"] == KIME_AIT["nakliye_dahil"] and d["kargo"]["pay_pct"] == pytest.approx(33.33)
    pid = _profil(nakliyeli, "P Sip Yukleme", [1])
    _kullanici(nakliyeli, "uyd_sip_yukleme", pid)
    r = _istemci("uyd_sip_yukleme").get("/api/analytics/nakliye")
    assert r.status_code == 200 and SIZINTI not in r.text
    s2 = r.json()["siparis_yukleme"]
    assert s2["siparis"] == 2 and "kargo" not in {x["yukleme_tipi"] for x in s2["dagilim"]}
    # firma süzgeci de uygulanır
    s3 = nakliyeli.get("/api/analytics/nakliye", params={"company_id": 2}).json()["siparis_yukleme"]
    assert [x["yukleme_tipi"] for x in s3["dagilim"]] == ["kargo"]


# ─── Bulgular: çelişki sipariş kaynağıyla ────────────────────────────────────────────────────────────────────────

def _bulgu(c):
    j = c.get("/api/bulgular/").json()
    items = j["items"] if isinstance(j, dict) else j
    return next(b for b in items if b["kural"] == "nakliye-celiski")


def test_bulgu_celiski_siparis_kaynagi(nakliyeli, db_path):
    _quote_tipi(db_path, 1, None)
    _quote_tipi(db_path, 2, None)
    _kural(nakliyeli)
    assert _bulgu(nakliyeli)["hesap"] == "veri_yok"                              # ne teklifte ne siparişte veri
    _kalem_tipi(db_path, 1, "nakliye_dahil")
    b = _bulgu(nakliyeli)
    assert b["hesap"] == "bulgu" and b["sayi"] == 1
    assert b["kanit"]["satirlar"][0]["ad"] == "UP-1" and "sipariş" in json.dumps(b["kanit"], ensure_ascii=False)
    assert nakliyeli.get("/api/orders/1").json()["nakliye"]["celiski"] is True   # çekmeceyle aynı tanım


# ─── Ayarlar › BT sütun listesi: Sipariş Yükleme Tipi veriden ────────────────────────────────────────────────────

def _bt(c):
    s = c.get("/api/settings/nakliye/oneri").json()["bt"]["sutunlar"]
    return next(x for x in s if x["dokum"] == "Sipariş" and x["sutun"] == "Yükleme Tipi")


def test_bt_siparis_yukleme_tipi_yok_kismi_var(nakliyeli, db_path):
    assert _bt(nakliyeli)["bugun"] == "yok"
    _kalem_tipi(db_path, 1, "nakliye_haric")
    x = _bt(nakliyeli)
    assert (x["bugun"], x["dolu"], x["toplam"]) == ("kismi", 1, 7)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET yukleme_tipi = 'kargo'")
    c.commit()
    c.close()
    x = _bt(nakliyeli)
    assert (x["bugun"], x["dolu"], x["toplam"]) == ("var", 7, 7)


# ─── Sipariş Excel şablonu ───────────────────────────────────────────────────────────────────────────────────────

def test_siparis_sablonunda_yukleme_tipi_sutunu():
    import openpyxl
    p = Path(__file__).resolve().parents[1] / "sablon_orders_sa.xlsx"
    ws = openpyxl.load_workbook(p, read_only=True).active
    baslik = [c for c in next(ws.iter_rows(min_row=1, max_row=1, values_only=True)) if c]
    assert "Yükleme Tipi" in baslik
    assert _oneri(baslik, "orders")["Yükleme Tipi"] == "yukleme_tipi"


# ─── Göç öncesi yedekten geri dönüş (B6 emsali): sipariş Yükleme Tipi de AYNI işlemde extra'dan geri kazanılır ────

def test_goc_oncesi_yedekten_geri_donuste_siparis_yukleme_geri_kazanilir(admin_client, db_path):
    from app.services import backup as B
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'Z01', 'Uyd Firma');
        INSERT INTO suppliers(id, name) VALUES (1, 'Uyd Ted A');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id) VALUES (1, 'UP-1', 1, 1);
        INSERT INTO field_registry(key, label, entity, source) VALUES
            ('yuk_tipi', 'Yükleme Tipi', 'order_items', 'serbest'),
            ('fatura_br_fiyat', 'Fatura Br.Fiyat', 'order_items', 'serbest');
    """)
    ex = [{"yuk_tipi": "Nakliye Dahil", "fatura_br_fiyat": 10.4}, {"yuk_tipi": "Uydurma Şart"}]
    for i, e in enumerate(ex, 1):
        c.execute("INSERT INTO order_items(id, order_id, unit_price, quantity, extra) VALUES (?, 1, 10.0, 1, ?)",
                  (i, json.dumps(e, ensure_ascii=False)))
    c.commit()
    c.close()
    admin_client.post("/api/settings/backups")
    name = B.list_backups()[0]["name"]
    y = sqlite3.connect(B.resolve_backup(name))       # yedeği iki göçün de ÖNCESİNE indir (yeni sütunlar yok)
    y.execute("ALTER TABLE order_items DROP COLUMN yukleme_tipi")
    y.execute("ALTER TABLE order_items DROP COLUMN invoice_unit_price")
    y.commit()
    y.close()
    r = admin_client.post(f"/api/settings/backups/{name}/restore")
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db_path)
    try:
        r = c.execute("SELECT yukleme_tipi, invoice_unit_price, extra FROM order_items ORDER BY id").fetchall()
        assert r[0] == ("nakliye_dahil", 10.4, None)
        assert r[1][:2] == (None, None) and json.loads(r[1][2]) == {"yuk_tipi": "Uydurma Şart"}   # tanınmayan kalır
        ayar = dict(c.execute("SELECT key, value FROM settings WHERE key LIKE 'goc_%'").fetchall())
        assert json.loads(ayar["goc_siparis_yukleme"]) == {
            "order_items": {"yukleme_tipi": {"tasinan": 1, "bilinmiyor": 0, "ayristirilamadi": 1}}}
        assert json.loads(ayar["goc_veri_girisi"]) == {
            "order_items": {"invoice_unit_price": {"tasinan": 1, "bilinmiyor": 0, "ayristirilamadi": 0}}}
    finally:
        c.close()
