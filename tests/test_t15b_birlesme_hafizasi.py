"""Tur 15B — birleşme hafızası (takma ad tablosu + içe aktarma), "aynı ad, farklı kod" küme türü, iptal kalem sayaçları.
Tüm veri UYDURMADIR."""
import io
import json
import sqlite3

import openpyxl

from app.services import veri_duzeltme as V
from app.services import veri_yonetimi as VY
from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M


def _x(db_path, sql):
    c = sqlite3.connect(db_path)
    c.execute("PRAGMA foreign_keys=ON")
    c.executescript(sql)
    c.commit()
    c.close()


def _q(db_path, sql, prm=()):
    c = sqlite3.connect(db_path)
    try:
        return c.execute(sql, prm).fetchall()
    finally:
        c.close()


def _xlsx(headers, rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


SH = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "VKN", "Malzeme Kodu", "Malzeme Adı", "Onay Tarihi", "Tutar",
      "Miktar"]
SM = {"order_no": 0, "company_code": 1, "supplier_name": 2, "supplier_vkn": 3, "product_code": 4, "product_name": 5,
      "approval_date": 6, "amount_excl_tax": 7, "quantity": 8}


def _yukle(c, rows):
    r = c.post("/api/import/apply", files={"file": ("uyd.xlsx", _xlsx(SH, rows), "application/octet-stream")},
               data={"mapping_json": json.dumps(SM), "data_type": "orders", "mode": "merge", "dry_run": "false"})
    assert r.status_code == 200, r.text[:500]
    j = r.json()
    assert j["errors"] == [], j["errors"]
    return j


def _ted(db_path):
    return {ad: i for i, ad in _q(db_path, "SELECT id, name FROM suppliers")}


def _urun(db_path):
    return {kod or ad: i for i, ad, kod in _q(db_path, "SELECT id, name, code FROM products")}


def _birlestir(c, varlik, kalan, ids):
    r = c.post("/api/veri-duzeltme/benzer/birlestir", json={"varlik": varlik, "kalan_id": kalan, "ids": ids})
    assert r.status_code == 200, r.text
    return r.json()


def _geri_al(c, kid):
    r = c.post("/api/veri-duzeltme/geri-al", json={"degisiklik_id": kid})
    assert r.status_code == 200, r.text
    return r.json()


ILK = [["UO-1", "Z01", "Uyd Tedarik Kalan Ltd", "1111111106", "UK-1", "Uyd Vida Kalan", "05.01.2026", 100, 1],
       ["UO-2", "Z01", "Uyd Tedarik Kalann Ltd", None, "UK-2", "Uyd Vida Kalann", "06.01.2026", 50, 1],
       ["UO-3", "Z01", "Uyd Baska Tedarik", "2222222208", None, "Uyd Pul Kodsuz", "07.01.2026", 20, 1]]


# ─── 1. Birleşme hafızası ────────────────────────────────────────────────────────────────────────────────────


def test_takma_ad_ikinci_yuklemede_yeni_kayit_acmaz_geri_alininca_acar(admin_client, db_path):
    _yukle(admin_client, ILK)
    t, u = _ted(db_path), _urun(db_path)
    kalan, birlesen = t["Uyd Tedarik Kalan Ltd"], t["Uyd Tedarik Kalann Ltd"]
    on = admin_client.post("/api/veri-duzeltme/benzer/onizleme",
                           json={"varlik": "tedarikci", "kalan_id": kalan, "ids": [birlesen]}).json()
    assert "Uyd Tedarik Kalann Ltd yazımı bir sonraki yüklemede de bu tedarikçiye bağlanır" in on["sonraki_yukleme"]
    assert "VKN önce gelir" in on["sonraki_yukleme"]                  # kalan VKN'li: VKN önceliği açıkça yazılır
    s = _birlestir(admin_client, "tedarikci", kalan, [birlesen])
    assert s["takma_ad"] == 1
    assert _q(db_path, "SELECT varlik, kod_anahtari, kalan_id, birlestirme_id, kullanici FROM birlesme_takma_adlari") \
        == [("tedarikci", None, kalan, s["degisiklik_id"], "admin")]
    # ürün: kodlu birleşen → kod anahtarı saklanır
    su = _birlestir(admin_client, "urun", u["UK-1"], [u["UK-2"]])
    assert su["takma_ad"] == 1
    # ikinci yükleme: birleşen yazım + birleşen kod → YENİ KAYIT AÇILMAZ, kalana bağlanır, sayılır
    j = _yukle(admin_client, [["UO-4", "Z01", "uyd tedarik KALANN ltd.", None, "uk-2", "Uyd Vida Kalann",
                               "08.01.2026", 70, 1]])
    assert j["takma_adla_eslesen"] == {"tedarikci": 1, "urun": 1}
    assert len(_ted(db_path)) == 2 and len(_urun(db_path)) == 2
    assert _q(db_path, "SELECT po.supplier_id, oi.product_id FROM purchase_orders po JOIN order_items oi "
                       "ON oi.order_id = po.id WHERE po.order_no='UO-4'") == [(kalan, u["UK-1"])]
    # UO-4 siparişi yeni birleşmeden sonra geldi → birleştirme geri alınınca taşınmaz (kalanda kalır); takma ad silinir
    g = _geri_al(admin_client, s["degisiklik_id"])
    assert g["takma_ad_silinen"] == 1
    assert _q(db_path, "SELECT COUNT(*) FROM birlesme_takma_adlari WHERE varlik='tedarikci'") == [(0,)]
    j = _yukle(admin_client, [["UO-5", "Z01", "Uyd Tedarik Kalann Ltd", None, "UK-9", "Uyd Yeni", "09.01.2026", 1, 1]])
    assert j["takma_adla_eslesen"]["tedarikci"] == 0
    # geri alınınca birleşen kayıt aynı kimlikle döndü → yeni yükleme ona bağlanır (anahtar), yeni takma ad yok
    assert _q(db_path, "SELECT supplier_id FROM purchase_orders WHERE order_no='UO-5'") == [(birlesen,)]


def test_geri_alinca_yazim_yeniden_ayri_kayit_acar(admin_client, db_path):
    """Birleşen kayıt geri gelmeden (kimlik silinmiş gibi) yazım yeniden gelirse içe aktarma ayrı kayıt açar: takma ad
    yoksa hafıza yok."""
    _yukle(admin_client, ILK)
    t = _ted(db_path)
    s = _birlestir(admin_client, "tedarikci", t["Uyd Tedarik Kalan Ltd"], [t["Uyd Tedarik Kalann Ltd"]])
    _x(db_path, f"DELETE FROM birlesme_takma_adlari WHERE birlestirme_id={s['degisiklik_id']}")
    j = _yukle(admin_client, [["UO-6", "Z01", "Uyd Tedarik Kalann Ltd", None, "UK-1", "Uyd Vida Kalan",
                               "08.01.2026", 1, 1]])
    assert j["takma_adla_eslesen"]["tedarikci"] == 0
    assert "Uyd Tedarik Kalann Ltd" in _ted(db_path)                   # yeniden ayrı tedarikçi


def test_vkn_onceligi_takma_ad_vkn_yi_ezmez(admin_client, db_path):
    _yukle(admin_client, ILK)
    t = _ted(db_path)
    kalan = t["Uyd Tedarik Kalan Ltd"]                                  # VKN 1111111111
    _birlestir(admin_client, "tedarikci", kalan, [t["Uyd Tedarik Kalann Ltd"]])
    # takma ad yazımı + başka (kayıtlı) VKN → VKN'nin tedarikçisi
    j = _yukle(admin_client, [["UO-7", "Z01", "Uyd Tedarik Kalann Ltd", "2222222208", "UK-1", "Uyd Vida Kalan",
                               "08.01.2026", 1, 1]])
    assert _q(db_path, "SELECT supplier_id FROM purchase_orders WHERE order_no='UO-7'") == [(t["Uyd Baska Tedarik"],)]
    assert j["takma_adla_eslesen"]["tedarikci"] == 0
    # takma ad yazımı + kayıtsız FARKLI VKN → kalanın dolu VKN'si farklı: takma ad kullanılmaz, yeni tedarikçi açılır
    j = _yukle(admin_client, [["UO-8", "Z01", "Uyd Tedarik Kalann Ltd", "3333333305", "UK-1", "Uyd Vida Kalan",
                               "08.01.2026", 1, 1]])
    assert j["takma_adla_eslesen"]["tedarikci"] == 0
    yeni = _q(db_path, "SELECT s.id, s.vkn FROM purchase_orders po JOIN suppliers s ON s.id = po.supplier_id "
                       "WHERE po.order_no='UO-8'")
    assert yeni[0][0] not in t.values() and yeni[0][1] == "3333333305"
    # takma ad yazımı + kalanın KENDİ VKN'si → VKN eşleşmesi (takma ad sayılmaz)
    _yukle(admin_client, [["UO-9", "Z01", "Uyd Tedarik Kalann Ltd", "1111111106", "UK-1", "Uyd Vida Kalan",
                           "08.01.2026", 1, 1]])
    assert _q(db_path, "SELECT supplier_id FROM purchase_orders WHERE order_no='UO-9'") == [(kalan,)]


def test_zincir_birlesme_takma_adi_tasir_ve_geri_alir(admin_client, db_path):
    _x(db_path, """
INSERT INTO suppliers(id, name) VALUES(1, 'Uyd Zincir Alfa'), (2, 'Uyd Zincir Alfaa'), (3, 'Uyd Zincir Beta');
""")
    s1 = _birlestir(admin_client, "tedarikci", 1, [2])
    s2 = _birlestir(admin_client, "tedarikci", 3, [1])                  # A←B, sonra C←A
    assert sorted(_q(db_path, "SELECT ad_anahtari, kalan_id, birlestirme_id FROM birlesme_takma_adlari")) == \
        sorted([("UYD ZİNCİR ALFAA", 3, s1["degisiklik_id"]), ("UYD ZİNCİR ALFA", 3, s2["degisiklik_id"])])
    j = _yukle(admin_client, [["UO-1", "Z01", "Uyd Zincir Alfaa", None, None, "Uyd Urun", "08.01.2026", 1, 1]])
    assert j["takma_adla_eslesen"]["tedarikci"] == 1
    assert _q(db_path, "SELECT supplier_id FROM purchase_orders WHERE order_no='UO-1'") == [(3,)]
    _geri_al(admin_client, s2["degisiklik_id"])                          # C←A geri: B'nin takma adı A'ya döner
    assert _q(db_path, "SELECT ad_anahtari, kalan_id FROM birlesme_takma_adlari") == [("UYD ZİNCİR ALFAA", 1)]


def test_belirsiz_takma_ad_kullanilmaz_ve_onizleme_yalan_soylemez(admin_client, db_path):
    from app.services.kimlik import ad_anahtari
    _x(db_path, """
INSERT INTO suppliers(id, name) VALUES(1, 'Uyd Ikiz Kalan'), (2, 'Uyd Ikiz Yazim'), (3, 'Uyd Ote Kalan'),
  (4, 'Uyd Ote Yazim');
""")
    _birlestir(admin_client, "tedarikci", 1, [2])
    # aynı yazım başka bir kayda da takma ad → BELİRSİZ: önizleme "bağlanır" demez, içe aktarma bağlamaz (yeni kayıt)
    _x(db_path, f"INSERT INTO birlesme_takma_adlari(varlik, ad_anahtari, kalan_id) "
                f"VALUES('tedarikci', '{ad_anahtari('Uyd Ote Yazim')}', 1)")
    on = admin_client.post("/api/veri-duzeltme/benzer/onizleme",
                           json={"varlik": "tedarikci", "kalan_id": 3, "ids": [4]}).json()
    assert "bu tedarikçiye bağlanır" not in on["sonraki_yukleme"] and "belirsiz" in on["sonraki_yukleme"]
    _x(db_path, f"INSERT INTO birlesme_takma_adlari(varlik, ad_anahtari, kalan_id) "
                f"VALUES('tedarikci', '{ad_anahtari('Uyd Ikiz Yazim')}', 3)")
    j = _yukle(admin_client, [["UO-1", "Z01", "Uyd Ikiz Yazim", None, None, "Uyd Urun", "08.01.2026", 1, 1]])
    assert j["takma_adla_eslesen"]["tedarikci"] == 0
    yeni = _q(db_path, "SELECT supplier_id FROM purchase_orders WHERE order_no='UO-1'")[0][0]
    assert yeni not in (1, 3)                                            # sessiz seçim yok: ayrı kayıt açıldı
    # canlı kayıt aynı yazımı taşıyorsa önizleme "başka kayda bağlanır" der
    _x(db_path, "UPDATE suppliers SET name='Uyd Ikiz Yazim.' WHERE id=4")
    on = admin_client.post("/api/veri-duzeltme/benzer/onizleme",
                           json={"varlik": "tedarikci", "kalan_id": 3, "ids": [4]}).json()
    assert f"kayıtlı başka bir tedarikçi kaydına (#{yeni})" in on["sonraki_yukleme"]


def test_urun_kodsuz_takma_ad_kodlu_satira_dusmez(admin_client, db_path):
    _x(db_path, "INSERT INTO products(id, code, name) VALUES(1, 'UK-7', 'Uyd Somun M6'), (2, NULL, 'Uyd Somun M 6');")
    on = admin_client.post("/api/veri-duzeltme/benzer/onizleme",
                           json={"varlik": "urun", "kalan_id": 1, "ids": [2]}).json()
    assert "kodsuz geldiğinde bir sonraki yüklemede de bu ürüne bağlanır" in on["sonraki_yukleme"]
    _birlestir(admin_client, "urun", 1, [2])
    j = _yukle(admin_client, [["UO-1", "Z01", "Uyd T", None, None, "Uyd Somun M 6", "08.01.2026", 1, 1],
                              ["UO-2", "Z01", "Uyd T", None, "UK-8", "Uyd Somun M 6", "08.01.2026", 1, 1]])
    assert j["takma_adla_eslesen"]["urun"] == 1
    assert _q(db_path, "SELECT po.order_no, oi.product_id = 1 FROM order_items oi JOIN purchase_orders po "
                       "ON po.id = oi.order_id ORDER BY po.order_no") == [("UO-1", 1), ("UO-2", 0)]


def test_takma_ad_tablosu_siniflandi_ve_goc_idempotent(db_path):
    from app import database
    assert "birlesme_takma_adlari" in VY.SIFIRLAMADA_GIDER and "birlesme_takma_adlari" in VY.YUMUSAK_BAG
    c = sqlite3.connect(db_path)
    database.goc_t15b_takma_ad(c)
    database.goc_t15b_takma_ad(c)
    assert c.execute("SELECT COUNT(*) FROM sqlite_master WHERE name='birlesme_takma_adlari'").fetchone() == (1,)
    c.close()


# ─── 2. Aynı ad, farklı kod ──────────────────────────────────────────────────────────────────────────────────


def test_ayni_ad_farkli_kod_ayri_tur_varsayilan_gizli(db_path, admin_client):
    _x(db_path, """
INSERT INTO products(id, code, name) VALUES
  (1, 'UK-A1', 'Uyd Rulman 6204'), (2, 'UK-A2', 'uyd rulman 6204'),       -- aynı ad anahtarı, farklı dolu kod
  (3, 'UK-B1', 'Uyd Conta Siyah'), (4, NULL, 'Uyd Conta Siyahh');         -- gerçek yazım farkı
""")
    ks = {k["imza"]: k for k in admin_client.get("/api/veri-duzeltme/benzer", params={"varlik": "urun"}).json()["kumeler"]}
    a, b = ks["urun:1,2"], ks["urun:3,4"]
    assert (a["tur"], a["varsayilan_gizli"]) == ("ayni_ad_farkli_kod", True)
    assert a["etiket"] == "aynı ad, farklı kod — ERP bunları farklı ürün sayıyor"
    assert (b["tur"], b["varsayilan_gizli"], b["etiket"]) == ("yazim_farki", False, None)
    oz = admin_client.get("/api/veri-duzeltme/ozet").json()
    assert oz["benzer"]["urun"] == 1 and oz["benzer_gizli"]["urun"] == 1 and oz["benzer_kume"] == 1


# ─── 3. İptal kalem: kur sayacı tek tanım ────────────────────────────────────────────────────────────────────


def test_kur_yok_kalem_iptali_saymaz():
    assert M.kur_yok_kalem({"kur": None, "line_status": None})
    assert not M.kur_yok_kalem({"kur": None, "line_status": "iptal"})
    assert not M.kur_yok_kalem({"kur": 30.0, "line_status": None})
    h = {1: {"durum": "hesaplandi", "ton": "kotu", "etki": None}, 2: {"durum": "hesaplandi", "ton": "kotu", "etki": None}}
    t = I.onceki_alim_pahali_toplami(h, [{"id": 1, "kur": None, "line_status": "iptal"},
                                         {"id": 2, "kur": None, "line_status": None}])
    assert (t["kur_yok"], t["miktar_yok"], t["etki_try"]) == (1, 0, None)   # iptal "kur yok" değil; etki yine null


def test_sayim_ucu_iptal_ayri(db_path, admin_client):
    _x(db_path, """
INSERT INTO companies(id, code, name) VALUES(1, 'U01', 'Uyd Firma');
INSERT INTO suppliers(id, name) VALUES(1, 'Uyd Ted');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency) VALUES
  (1, 'P-1', 1, 1, '2026-01-01', 'TL'), (2, 'P-2', 1, 1, '2026-01-02', 'TL'), (3, 'P-3', 1, 1, '2026-01-03', 'TL');
INSERT INTO order_items(id, order_id, quantity, unit_price, amount_excl_tax, line_status) VALUES
  (1, 1, 1, 10, 10, NULL), (2, 1, 1, 10, 10, 'iptal'), (3, 2, 1, 10, 10, 'iptal');   -- P-2 yalnız iptal; P-3 kalemsiz
""")
    k = admin_client.get("/api/analytics/kpis").json()
    assert k["order_count"] == 2                                         # P-1 + kalemsiz P-3; P-2 iptal
    assert k["basis"]["item_count"] == 1
    assert (k["basis"]["iptal"]["siparis"], k["basis"]["iptal"]["kalem"]) == (1, 2)
    tr = admin_client.get("/api/analytics/monthly-trend").json()
    assert (sum(r["item_count"] for r in tr), sum(r["iptal_items"] for r in tr)) == (1, 2)
