"""Tur 15H düzeltmeleri (DENETIM-15H): saklı numara anahtarı bütünlüğü (bayat anahtar), yazma yollarının kancasız
ölçümü, eski yedeğe dönüşte yedekte olmayan tablo, iptal+kursuz kalem sayaçları, basis tabanı, başlık satırı sınırı,
işlem anahtarına göre ilerleme. Veri tamamen uydurma."""
import io
import sqlite3
import threading

import openpyxl
import pytest

from app import database
from app.services import backup as B
from app.services import veri_yonetimi as vy
from app.services.kimlik import numara_anahtari as NA
from tests.test_t14f_veri_yonetimi import _q, _uygula
from tests.test_t14f_veri_yonetimi import _yukle as _yukle_tip

SH = ["Sipariş No", "Firma Kodu", "Firma Adı", "Tedarikçi Adı", "Malzeme Adı", "Tutar", "Onay Tarihi",
      "Dahili Sipariş No"]
SM = {"order_no": 0, "company_code": 1, "company_name": 2, "supplier_name": 3, "product_name": 4,
      "amount_excl_tax": 5, "approval_date": 6, "internal_req_no": 7}
QH = ["Dahili Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Fiyat", "Teklif Tarihi"]
QM = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "price": 4, "quote_date": 5}
RH = ["Talep No", "Firma Kodu", "Malzeme Adı"]
RM = {"req_no": 0, "company_code": 1, "product_name": 2}
LH = ["Firma Kodu", "Cari Kod", "Cari Adı"]
LM = {"company_code": 0, "cari_code": 1, "supplier_name": 2}


def _siparis(no, dahili, ted="Uyd Ted"):
    return [no, "A1", "Uyd Firma A", ted, "Uyd Vida", 100, "10.03.2024", dahili]


def _uyumsuz(db_path) -> int:
    c = sqlite3.connect(db_path)
    try:
        return database.anahtar_uyumsuz_say(c)
    finally:
        c.close()


def _eski_yedek(yol):
    """Yedeği T13K öncesi sürümün yedeği gibi yap: anahtar sütunları yok."""
    c = sqlite3.connect(yol)
    for (ad,) in c.execute("SELECT name FROM sqlite_master WHERE type='index' AND sql LIKE '%_key%'").fetchall():
        c.execute(f'DROP INDEX "{ad}"')
    for t, col in (("purchase_orders", "order_key"), ("purchase_orders", "rfq_key"),
                   ("purchase_orders", "internal_req_key"), ("order_items", "req_key"),
                   ("order_items", "invoice_key"), ("quotes", "rfq_key"), ("quotes", "internal_req_key")):
        c.execute(f"ALTER TABLE {t} DROP COLUMN {col}")
    c.commit()
    c.close()


# ── 1 KRİTİK: bayat anahtar (geri al / yeniden açılış / yedeğe dönüş) ─────────────────────────────────────────────

@pytest.mark.anahtarsiz
@pytest.mark.parametrize("eski", [False, True])
def test_geri_al_sonrasi_anahtar_ham_numarayla_uyumlu(admin_client, db_path, eski):
    c = admin_client
    _yukle_tip(c, QH, [["D-1", "A1", "Uyd Ted", "Uyd Vida", 9.5, "01.03.2024"]], QM, "quotes")
    _yukle_tip(c, SH, [_siparis("S-1", "D-1")], SM, "orders")
    j2 = _yukle_tip(c, SH, [_siparis("S-1", "D-2")], SM, "orders")
    ad = _q(db_path, "SELECT yedek_ad FROM import_runs WHERE id=?", (j2["import_run_id"],))[0][0]
    if eski:
        _eski_yedek(vy._yedek_yolu(ad))
    _, r = _uygula(c, {"islem": "geri_al", "run_id": j2["import_run_id"]})
    assert r.status_code == 200, r.text
    po = _q(db_path, "SELECT internal_req_no, internal_req_key FROM purchase_orders WHERE order_no='S-1'")[0]
    assert po == ("D-1", NA("D-1")), f"BAYAT ANAHTAR: {po}"
    assert _uyumsuz(db_path) == 0


@pytest.mark.anahtarsiz
def test_yeniden_acilis_bayat_anahtari_duzeltir(admin_client, db_path):
    _yukle_tip(admin_client, SH, [_siparis("S-1", "D-1")], SM, "orders")
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET internal_req_no='D-9'")     # ham SQL: anahtar bayat kalır
    c.commit()
    c.close()
    assert _uyumsuz(db_path) == 1                                       # detektör görür
    database.init_db()
    assert _q(db_path, "SELECT internal_req_key FROM purchase_orders")[0][0] == "D-9"
    assert _uyumsuz(db_path) == 0


@pytest.mark.anahtarsiz
def test_kimlik_bayat_anahtar_cakisma_kurali_aynen(admin_client, db_path):
    _yukle_tip(admin_client, SH, [_siparis("S-1", None), _siparis("S-2", None)], SM, "orders")
    (i1, i2) = [r[0] for r in _q(db_path, "SELECT id FROM purchase_orders ORDER BY id")]
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET order_no='s-2' WHERE id=?", (i1,))   # S-2'nin anahtarına düşer
    c.commit()
    assert database.anahtar_uyumsuz_say(c) == 1
    database.anahtar_tamamla(c)
    c.commit()
    rows = c.execute("SELECT id, order_key, anahtar_cakisma FROM purchase_orders ORDER BY id").fetchall()
    assert rows == [(i1, None, 1), (i2, "S-2", 0)]                    # anahtarı doğru tutan korur; diğeri işaretli
    c.execute("UPDATE purchase_orders SET order_no='S-3' WHERE id=?", (i2,))
    c.commit()
    assert database.anahtar_uyumsuz_say(c) == 2                        # i2 bayat + i1 artık sahipsiz
    database.anahtar_tamamla(c)
    c.commit()
    rows = c.execute("SELECT id, order_key, anahtar_cakisma FROM purchase_orders ORDER BY id").fetchall()
    assert rows == [(i1, "S-2", 0), (i2, "S-3", 0)]
    assert database.anahtar_uyumsuz_say(c) == 0
    assert database.anahtar_tamamla(c) == 0                             # idempotent
    c.close()


@pytest.mark.anahtarsiz
def test_eski_yedege_donus_anahtar_uyumlu(admin_client, db_path):
    _yukle_tip(admin_client, SH, [_siparis("S-1", "D-1")], SM, "orders")
    y = B.create_backup("elle")
    _eski_yedek(B.resolve_backup(y["name"]))
    _yukle_tip(admin_client, SH, [_siparis("S-1", "D-2")], SM, "orders")
    B.restore_backup(y["name"])
    assert _q(db_path, "SELECT internal_req_no, internal_req_key FROM purchase_orders")[0] == ("D-1", "D-1")
    assert _uyumsuz(db_path) == 0


# ── 2: yazma yolları kancasız — her yazıcı sonrası uyumsuz anahtar 0 ─────────────────────────────────────────────

@pytest.mark.anahtarsiz
def test_importer_yazicilari_anahtar_yazar(admin_client, db_path):
    c = admin_client
    _yukle_tip(c, QH, [["D-1", "A1", "Uyd Ted", "Uyd Vida", 9.5, "01.03.2024"]], QM, "quotes")
    assert _uyumsuz(db_path) == 0
    _yukle_tip(c, QH, [["D-1", "A1", "Uyd Ted", "Uyd Vida", 8.5, "01.03.2024"]], QM, "quotes")
    assert _uyumsuz(db_path) == 0
    _yukle_tip(c, SH, [_siparis("S-1", "D-1")], SM, "orders")                    # ekleme
    assert _uyumsuz(db_path) == 0
    _yukle_tip(c, SH, [_siparis("S-1", "D-2")], SM, "orders")                    # güncelleme
    assert _uyumsuz(db_path) == 0
    _yukle_tip(c, SH, [_siparis("S-5", "d 7")], SM, "orders", mode="replace")    # değiştir
    assert _uyumsuz(db_path) == 0
    _yukle_tip(c, RH, [["T-01", "A1", "Uyd Vida"]], RM, "requisitions")
    _yukle_tip(c, RH, [["T-01", "A1", "Uyd Civata"]], RM, "requisitions")
    assert _uyumsuz(db_path) == 0
    _yukle_tip(c, LH, [["A1", "C-1", "Uyd Ted"]], LM, "ledger")
    assert _uyumsuz(db_path) == 0
    n = _q(db_path, "SELECT (SELECT COUNT(*) FROM purchase_orders WHERE internal_req_key IS NOT NULL) + "
                    "(SELECT COUNT(*) FROM quotes WHERE internal_req_key IS NOT NULL) + "
                    "(SELECT COUNT(*) FROM requisitions WHERE req_key IS NOT NULL) + "
                    "(SELECT COUNT(*) FROM ledger_balances WHERE cari_key IS NOT NULL)")[0][0]
    assert n >= 4                                                                    # sınama boş değil


@pytest.mark.anahtarsiz
def test_yeniden_esleme_yapistirma_birlestir_elle_zengin_anahtar_bozmaz(admin_client, db_path):
    c = admin_client
    j = _yukle_tip(c, SH, [_siparis("S-1", "D-1", "Uyd Tedarik Kalan Ltd"),
                           _siparis("S-2", "D-2", "Uyd Tedarik Kalann Ltd")], SM, "orders")
    r = c.post(f"/api/import/runs/{j['import_run_id']}/yeniden-esle",
               json={"mapping": {**SM, "internal_req_no": 0}, "dry_run": False})
    assert r.status_code < 500, r.text
    assert _uyumsuz(db_path) == 0
    metin = "\t".join(SH) + "\r\n" + "\t".join(str(v) for v in _siparis("S-3", "D-3")) + "\r\n"
    r = c.post("/api/import/paste/apply", json={"metin": metin, "data_type": "orders", "mapping": SM,
                                                 "mode": "merge", "ilk_satir_baslik": True})
    assert r.status_code == 200, r.text
    assert _uyumsuz(db_path) == 0
    ted = dict(_q(db_path, "SELECT name, id FROM suppliers"))
    r = c.post("/api/veri-duzeltme/benzer/birlestir",
               json={"varlik": "tedarikci", "kalan_id": ted["Uyd Tedarik Kalan Ltd"],
                     "ids": [ted["Uyd Tedarik Kalann Ltd"]]})
    assert r.status_code < 500, r.text
    assert _uyumsuz(db_path) == 0
    r = c.post("/api/veri-duzeltme/elle/karar", json={"tablo": "suppliers", "alan": "vkn", "karar": "elle",
                                                      "deger": "2222222222",
                                                      "kayit_ids": [ted["Uyd Tedarik Kalan Ltd"]]})
    assert r.status_code < 500, r.text
    assert _uyumsuz(db_path) == 0
    r = c.post("/api/import/enrich/apply", json={"ilk_satir_baslik": True, "oneri_kabul": True,
                                                  "metin": "Tedarikçi Adı\tMarka\r\nUyd Tedarik Kalan Ltd\tUydM\r\n"})
    assert r.status_code < 500, r.text
    assert _uyumsuz(db_path) == 0


# ── 3: eski yedeğe dönüş — yedekte olmayan tablo boşaltılır ─────────────────────────────────────────────────────

def test_eski_yedege_donus_takma_ad_bosalir_yanlis_kayda_baglamaz(admin_client, db_path):
    from tests.test_t15b_birlesme_hafizasi import ILK, _birlestir, _ted
    from tests.test_t15b_birlesme_hafizasi import _yukle as _yukle_b
    c = admin_client
    _yukle_b(c, ILK)
    t = _ted(db_path)
    kalan, birlesen = t["Uyd Tedarik Kalan Ltd"], t["Uyd Tedarik Kalann Ltd"]
    _birlestir(c, "tedarikci", kalan, [birlesen])
    y = B.create_backup("elle")
    k = sqlite3.connect(B.resolve_backup(y["name"]))
    k.execute("DROP TABLE birlesme_takma_adlari")      # T15B öncesi sürümün yedeği; o kimlik başka firma
    k.execute("UPDATE suppliers SET name='Uyd Tamamen Farkli AS', vkn='9999999999' WHERE id=?", (kalan,))
    k.commit()
    k.close()
    s = B.restore_backup(y["name"])
    assert "birlesme_takma_adlari" in s["tables"]["_bosaltildi"]
    assert _q(db_path, "SELECT COUNT(*) FROM birlesme_takma_adlari")[0][0] == 0
    j = _yukle_b(c, [["UO-9", "Z01", "Uyd Tedarik Kalann Ltd", None, "UK-9", "Uyd Vida Yeni", "09.01.2026", 10, 1]])
    bag = _q(db_path, "SELECT s.name FROM purchase_orders po JOIN suppliers s ON s.id=po.supplier_id "
                      "WHERE po.order_no='UO-9'")
    assert bag[0][0] != "Uyd Tamamen Farkli AS" and j["takma_adla_eslesen"]["tedarikci"] == 0


# ── 4: iptal + kursuz kalem her alt sayaca girer ────────────────────────────────────────────────────────────────

def test_onceki_alim_iptal_kursuz_toplam_tutar():
    from app.services.analytics import icgoru as I
    kalemler = [{"id": 1, "kur": None, "line_status": "iptal"}, {"id": 2, "kur": None, "line_status": None},
                {"id": 3, "kur": 1.0, "line_status": None}, {"id": 4, "kur": 1.0, "line_status": None}]
    harita = {1: {"durum": "hesaplandi", "ton": "kotu", "etki": None},
              2: {"durum": "hesaplandi", "ton": "kotu", "etki": None},
              3: {"durum": "hesaplandi", "ton": "kotu", "etki": None},
              4: {"durum": "hesaplandi", "ton": "kotu", "etki": 5.0}}
    t = I.onceki_alim_pahali_toplami(harita, kalemler)
    assert (t["kalem"], t["kur_yok"], t["miktar_yok"], t["iptal"]) == (4, 1, 1, 1)
    assert t["kalem"] == 1 + t["kur_yok"] + t["miktar_yok"] + t["iptal"]          # 1 = hesaplanan


def _x(i, sup, firma, fiyat, kur, iptal=False):
    return {"id": i, "supplier_id": sup, "company_id": firma, "unit_price": fiyat, "quantity": 1.0, "kur": kur,
            "line_status": "iptal" if iptal else None, "product_id": 1}


def test_konsolidasyon_kardes_iptal_kursuz_sayilir():
    from app.routers import analiz_ekranlari as A
    temiz = {(1, "TRY", "AD"): [_x(1, 1, 1, 10.0, 1.0), _x(2, 2, 2, 12.0, None, iptal=True),
                                _x(3, 2, 2, 12.0, None), _x(4, 2, 2, 12.0, 1.0)]}
    k = A._konsolidasyon(temiz, {1: "Uyd Urun"})
    assert (k["kalem"], k["kur_yok"], k["miktar_yok"], k["iptal"]) == (1, 1, 0, 1)
    assert k["kalem"] + k["kur_yok"] + k["miktar_yok"] + k["iptal"] == 3              # en ucuz dışı 3 kalem
    d = A._kardes(temiz, {1: "Uyd Urun"}, {1: "Uyd F1", 2: "Uyd F2"})
    assert (d["kur_yok"], d["iptal"]) == (1, 1)


# ── 5: basis tek taban (iptal dışı) ─────────────────────────────────────────────────────────────────────────────

def test_basis_eksik_tutar_ve_yabanci_para_iptal_disi(admin_client, db_path):
    from app.routers import analytics as AN
    _yukle_tip(admin_client, SH, [_siparis("S-1", None)], SM, "orders")
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET line_status='iptal', amount_excl_tax=NULL")
    c.execute("UPDATE purchase_orders SET currency='USD'")
    c.commit()
    r = c.execute(f"SELECT {AN._SPEND_BASIS_COLS} FROM purchase_orders po "
                  "LEFT JOIN order_items oi ON oi.order_id = po.id").fetchone()
    names = [d[0] for d in c.execute(f"SELECT {AN._SPEND_BASIS_COLS} FROM purchase_orders po "
                                     "LEFT JOIN order_items oi ON oi.order_id = po.id").description]
    c.close()
    b = dict(zip(names, r))
    assert (b["item_count"], b["missing_amount"], b["non_try_items"], b["iptal_items"]) == (0, 0, 0, 1)


# ── ş: başlık satırı sınırı · işlem anahtarına göre ilerleme ─────────────────────────────────────────────────────

def test_baslik_satiri_satir_sayisini_asarsa_400(admin_client):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Sipariş No", "Firma Kodu"])
    ws.append(["S-1", "A1"])
    buf = io.BytesIO()
    wb.save(buf)
    r = admin_client.post("/api/import/preview", data={"header_row": "9"},
                          files={"file": ("uyd.xlsx", buf.getvalue(), "application/octet-stream")})
    assert r.status_code == 400, r.text
    assert "başlık satırı" in r.json()["detail"].lower()


def test_ilerleme_islem_anahtarina_gore_ayri():
    vy.ilerleme_baslat("a-1", "sil")

    def ikinci():
        vy.ilerleme_baslat("b-2", "sifirla")
        vy.ilerleme_evre("yurutuluyor")

    t = threading.Thread(target=ikinci)
    t.start()
    t.join()
    vy.ilerleme_evre("yedek")
    a, b = vy.ilerleme_oku("a-1"), vy.ilerleme_oku("b-2")
    assert (a["islem"], a["durum"]) == ("sil", "yedek")
    assert (b["islem"], b["durum"]) == ("sifirla", "yurutuluyor")
    assert vy.ilerleme_oku("yok-3") == {"durum": "yok"}


def _iptal_kalem(i, firma, ted, fiyat, durum=None):
    return {"id": i, "product_id": 1, "cur": "TL", "ukey": "AD", "company_id": firma, "supplier_id": ted, "tesis_id": None,
            "unit_price": fiyat, "quantity": 1.0, "kur": 1.0, "line_status": durum}


def test_gercek_yol_konsolidasyon_iptal_sayaci_ve_denklem():
    """_supheli_ayir → _konsolidasyon: s1 100+100, s2 200, s2 iptal 300 (el yapımı temiz liste değil)."""
    from app.routers import analiz_ekranlari as AE
    ks = [_iptal_kalem(1, 1, 1, 100.0), _iptal_kalem(2, 1, 1, 100.0), _iptal_kalem(3, 1, 2, 200.0),
          _iptal_kalem(4, 1, 2, 300.0, "iptal")]
    temiz = AE._supheli_ayir({(1, "TL", "AD"): ks})[0]
    k = AE._konsolidasyon(temiz, {})
    assert (k["kalem"], k["kur_yok"], k["miktar_yok"], k["iptal"]) == (1, 0, 0, 1)
    assert k["toplam_try"] == 100.0


def test_gercek_yol_kardes_iptal_sayaci_ve_denklem():
    from app.routers import analiz_ekranlari as AE
    ks = [_iptal_kalem(1, 1, 1, 100.0), _iptal_kalem(2, 2, 1, 120.0), _iptal_kalem(3, 2, 1, 110.0, "iptal")]
    temiz = AE._supheli_ayir({(1, "TL", "AD"): ks})[0]
    assert AE._kardes(temiz, {}, {})["iptal"] == 1
