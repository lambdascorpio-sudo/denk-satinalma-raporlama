"""Zenginleştirme yapıştırması (POST /api/import/enrich/*) — anahtar + bilgi sütunu. Tüm veriler UYDURMA."""
import io
import json
import sqlite3

import openpyxl
import pytest

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
H = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "VKN", "Tedarikçi Kodu", "Malzeme Adı", "Malzeme Kodu",
     "Onay Tarihi", "Tutar", "Malzeme Grubu", "Alt Grup"]
M = {"order_no": 0, "company_code": 1, "supplier_name": 2, "supplier_vkn": 3, "supplier_code": 4,
     "product_name": 5, "product_code": 6, "approval_date": 7, "amount_excl_tax": 8, "malzeme_grubu": 9,
     "alt_grup": 10}
ROWS = [
    ["S1", "01", "Uydurma Ted A", "1111111106", None, "Uydurma Vida", "ZQ.A.1.001", "05.01.2026", 100, None, None],
    ["S1", "01", "Uydurma Ted A", "1111111106", None, "Uydurma Somun", "ZQ.A.1.002", "05.01.2026", 50, None, None],
    ["S2", "01", "Uydurma Ted B", "2222222208", "T-UYD-2", "Uydurma Kalem", "UYD1003", "06.01.2026", 30,
     "Kirtasiye Uyd", "Kalem Alt Uyd"],
    ["S2", "01", "Uydurma Ted B", "2222222208", "T-UYD-2", "Uydurma Defter", "UYD1004", "06.01.2026", 20, None, None],
    ["S3", "02", "Uydurma Ted B", "2222222208", "T-UYD-2", "Uydurma Silgi", "UYD1005", "07.01.2026", 10, None, None],
    ["S3", "02", "Uydurma Ted B", "2222222208", "T-UYD-2", "Uydurma Cetvel", "UYD1006", "07.01.2026", 5, None, None],
]
PANO = ("Malzeme Kodu\tMalzeme Grubu\tMarka\r\n"
        "ZQ.A.1.001\tSarf Uyd\tMarka Uyd\r\n"      # satır 2: kod kaynaklı kategoriyle çakışma → yeni
        "UYD1003\tkirtasiye uyd\t\r\n"             # satır 3: aynı (büyük/küçük harf farkı)
        "UYD1004\tSarf Uyd\t\r\n"                  # satır 4: boş → doldurulur
        "UYD1005\tSarf Uyd\t\r\n"                  # satır 5: elle kategori → korunur
        "uyd 1006\tSarf Uyd\t\r\n"                 # satır 6: eşleşmeyen, yazım farkı önerisi UYD1006
        "YOK-UYD-9\tSarf Uyd\t\r\n"                # satır 7: eşleşmeyen, öneri yok
        "\tSarf Uyd\t\r\n")                        # satır 8: anahtarsız


def _xlsx(headers, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _q(db, sql, *a):
    c = sqlite3.connect(db)
    try:
        return c.execute(sql, a).fetchall()
    finally:
        c.close()


def _pid(db, code):
    return _q(db, "SELECT id FROM products WHERE code=?", code)[0][0]


@pytest.fixture
def veri(admin_client, db_path):
    r = admin_client.post("/api/import/apply", files={"file": ("uyd.xlsx", _xlsx(H, ROWS), XLSX)},
                          data={"data_type": "orders", "mapping_json": json.dumps(M), "mode": "merge"})
    assert r.status_code == 200, r.text
    cid = _q(db_path, "SELECT id FROM product_categories WHERE name='Kirtasiye Uyd'")[0][0]
    r = admin_client.put(f"/api/categories/products/{_pid(db_path, 'UYD1005')}", json={"category_id": cid})
    assert r.status_code == 200
    return admin_client


def _siparis_dokumu(db):
    return (_q(db, "SELECT * FROM purchase_orders ORDER BY id"), _q(db, "SELECT * FROM order_items ORDER BY id"))


def _tum(db):
    c = sqlite3.connect(db)
    try:
        ts = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE "
                                      "'sqlite%' AND name NOT IN ('sessions','import_runs') ORDER BY name")]
        return {t: c.execute(f'SELECT * FROM "{t}" ORDER BY rowid').fetchall() for t in ts}
    finally:
        c.close()


def _extra(db, code):
    return json.loads(_q(db, "SELECT extra FROM products WHERE code=?", code)[0][0] or "{}")


def _kat(db, code):
    return _q(db, "SELECT pc.name FROM products p LEFT JOIN product_categories pc ON pc.id=p.category_id "
                  "WHERE p.code=?", code)[0][0]


# ── Önizleme ────────────────────────────────────────────────────────────────

def test_onizleme_sayilar_ve_hicbir_sey_yazmaz(veri, db_path):
    once = _tum(db_path)
    r = veri.post("/api/import/enrich/preview", json={"metin": PANO})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["anahtar"]["tur"] == "urun_kodu" and j["anahtar"]["hedef"] == "products"
    assert [(d["alan"], d["tur"]) for d in j["alanlar"]] == [("malzeme_grubu", "taninan"), ("marka", "taninan")]
    assert (j["satir"], j["farkli_anahtar"], j["eslesen"], j["eslesmeyen"]["sayi"], j["anahtarsiz"]["sayi"]) == \
        (7, 6, 4, 2, 1)
    assert j["eslesme_orani_pct"] == round(4 * 100 / 6, 2)
    assert (j["catisma"]["sayi"], j["catisma"]["yeniyi_alan"], j["catisma"]["eskiyi_koruyan"]) == (2, 1, 1)
    assert (j["doldurulan_alan"], j["ayni_deger"]) == (2, 1)       # marka(001) + grup(1004); 1003 aynı
    assert _tum(db_path) == once                                    # veri ve kategori İZİ YOK
    assert _q(db_path, "SELECT COUNT(*) FROM import_runs")[0][0] == 1   # yalnız kurulumdaki dosya yüklemesi


def test_catisma_kaynaklari_ve_varsayilan_kural(veri):
    j = veri.post("/api/import/enrich/preview", json={"metin": PANO}).json()
    c = {x["anahtar"]: x for x in j["catisma"]["liste"]}
    assert (c["ZQ.A.1.001"]["eski"], c["ZQ.A.1.001"]["yeni"], c["ZQ.A.1.001"]["kaynak"],
            c["ZQ.A.1.001"]["karar"], c["ZQ.A.1.001"]["satir"]) == ("ZQ.A", "Sarf Uyd", "kod", "yeniyi_al", 2)
    assert (c["UYD1005"]["eski"], c["UYD1005"]["kaynak"], c["UYD1005"]["varsayilan"], c["UYD1005"]["karar"]) == \
        ("Kirtasiye Uyd", "elle", "eskiyi_koru", "eskiyi_koru")


def test_yazim_farki_onerisi(veri, db_path):
    j = veri.post("/api/import/enrich/preview", json={"metin": PANO}).json()
    e = {x["anahtar"]: x for x in j["eslesmeyen"]["liste"]}
    assert e["uyd 1006"]["oneri"] == {"deger": "UYD1006", "kayit_id": _pid(db_path, "UYD1006")}
    assert e["YOK-UYD-9"]["oneri"] is None and j["eslesmeyen"]["oneri_olan"] == 1
    j = veri.post("/api/import/enrich/preview", json={"metin": PANO, "oneri_kabul": [6]}).json()
    assert (j["eslesen"], j["eslesen_oneriyle"], j["eslesmeyen"]["sayi"]) == (5, 1, 1)


def test_belirsiz_ve_ic_celiski(veri, db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO products(code, name) VALUES('UYD1004', 'Uydurma Defter İkiz')")
    c.commit()
    c.close()
    metin = "Malzeme Kodu\tMarka\r\nUYD1004\tA\r\nZQ.A.1.002\tB\r\nZQ.A.1.002\tC\r\nUYD1006\tD\r\nUYD1006\tD\r\n"
    j = veri.post("/api/import/enrich/preview", json={"metin": metin}).json()
    assert j["belirsiz"]["liste"] == [{"satir": 2, "anahtar": "UYD1004", "kayit_sayisi": 2}]
    assert j["ic_celiski"]["liste"] == [{"anahtar": "ZQ.A.1.002", "satirlar": [3, 4]}]
    assert j["eslesen"] == 1 and j["tekrar_eden_ayni_satir"] == 1      # aynı değerli tekrar tek sayılır


# ── Uygulama ────────────────────────────────────────────────────────────────

def test_uygula_elle_korunur_siparisler_degismez_kapsam_acilir(veri, db_path):
    siparis_once = _siparis_dokumu(db_path)
    r = veri.post("/api/import/enrich/apply", json={"ilk_satir_baslik": True, "metin": PANO, "oneri_kabul": True})
    assert r.status_code == 200, r.text
    j = r.json()
    # elle kaynaklı: değer yazılmadı, kategori kilidi aynı
    assert "malzeme_grubu" not in _extra(db_path, "UYD1005") and _kat(db_path, "UYD1005") == "Kirtasiye Uyd"
    # kod kaynaklı: yeni değer alındı, kategori veriden yeniden hesaplandı
    assert _extra(db_path, "ZQ.A.1.001") == {"malzeme_grubu": "Sarf Uyd", "marka": "Marka Uyd"}
    assert _kat(db_path, "ZQ.A.1.001") == "Sarf Uyd" and _kat(db_path, "UYD1006") == "Sarf Uyd"
    assert _extra(db_path, "UYD1003") == {"malzeme_grubu": "Kirtasiye Uyd", "alt_grup": "Kalem Alt Uyd"}  # aynı → dokunulmadı
    # siparişler ve kalemler BİREBİR aynı (tutarlar dahil)
    assert _siparis_dokumu(db_path) == siparis_once
    # kapsam: akış haritası kısmi → açık (kalem.kategori 4/6 → 6/6)
    k = j["kapsam"]
    akis = {a["key"]: a for a in k["degisen_analizler"]}["akis_haritasi"]
    assert (akis["once"], akis["sonra"]) == ("kismi", "acik")
    kat = {f["field"]: f for f in k["degisen_alanlar"]}["kalem.kategori"]
    assert (kat["once_filled"], kat["sonra_filled"]) == (4, 6)
    # yükleme kaydı + yedek
    run = _q(db_path, "SELECT kaynak_tur, data_type, mode, dry_run, guncellenen, atlanan, yedek_ad, kullanici "
                      "FROM import_runs ORDER BY id DESC LIMIT 1")[0]
    assert run == ("pano", "zenginlestirme:products", "varsayilan", 0, j["degisen_kayit"], 2,
                   j["backup"]["name"], "admin")
    assert j["degisen_kayit"] == 3                                   # 001, 1004, 1006
    reg = dict((r[0], (r[1], r[2])) for r in _q(db_path, "SELECT key, entity, source FROM field_registry"))
    assert reg["marka"] == ("products", "taninan")


def test_catismada_yeniyi_al_ve_satir_bazli(veri, db_path):
    r = veri.post("/api/import/enrich/apply", json={"ilk_satir_baslik": True, "metin": PANO, "catismada": [
        {"satir": 2, "alan": "malzeme_grubu", "karar": "eskiyi_koru"},
        {"satir": 5, "karar": "yeniyi_al"}]})
    assert r.status_code == 200, r.text
    assert _extra(db_path, "ZQ.A.1.001") == {"marka": "Marka Uyd"}             # satır 2: eski korundu
    assert _extra(db_path, "UYD1005")["malzeme_grubu"] == "Sarf Uyd"          # satır 5: elle olsa da yeni
    assert _kat(db_path, "UYD1005") == "Kirtasiye Uyd"                         # elle kilit kategoriyi tutar
    assert _q(db_path, "SELECT mode FROM import_runs ORDER BY id DESC LIMIT 1")[0][0] == "satir_bazli"
    assert veri.post("/api/import/enrich/apply", json={"ilk_satir_baslik": True, "metin": PANO, "catismada": "hepsi"}).status_code == 400


def test_dry_run_veri_yazmaz_kayit_yazar(veri, db_path):
    once = _tum(db_path)
    r = veri.post("/api/import/enrich/apply", json={"ilk_satir_baslik": True, "metin": PANO, "dry_run": True})
    assert r.status_code == 200 and r.json()["dry_run"] is True and r.json()["backup"] is None
    assert _tum(db_path) == once
    assert _q(db_path, "SELECT dry_run, yedek_ad, guncellenen FROM import_runs ORDER BY id DESC LIMIT 1")[0] == \
        (1, None, 0)


def test_ikinci_uygulama_degisiklik_yapmaz_ve_alt_grup_kurali(veri, db_path):
    veri.post("/api/import/enrich/apply", json={"ilk_satir_baslik": True, "metin": PANO})
    j = veri.post("/api/import/enrich/apply", json={"ilk_satir_baslik": True, "metin": PANO}).json()
    assert j["degisen_kayit"] == 0 and j["catisma"]["yeniyi_alan"] == 0
    # üst grup değişirse (alt grup yapıştırmada yok) eski alt grup silinir — B1 hiyerarşi kuralı
    j = veri.post("/api/import/enrich/preview", json={"metin": "Malzeme Kodu\tMalzeme Grubu\r\nUYD1003\tYeni Uyd\r\n"}).json()
    assert j["alt_grup_silinecek"] == 1 and j["catisma"]["liste"][0]["kaynak"] == "veri"
    veri.post("/api/import/enrich/apply", json={"ilk_satir_baslik": True, "metin": "Malzeme Kodu\tMalzeme Grubu\r\nUYD1003\tYeni Uyd\r\n"})
    assert _extra(db_path, "UYD1003") == {"malzeme_grubu": "Yeni Uyd"}


def test_tedarikci_vkn_ve_serbest_alan_yazilamaz(veri, db_path):
    metin = "VKN\tÜlke\tNot Uyd\tTedarikçi Adı\r\n2222222208\tDE\tx\tBaşka Ad\r\n"
    j = veri.post("/api/import/enrich/apply", json={"ilk_satir_baslik": True, "metin": metin}).json()
    alan = {d["baslik"]: d for d in j["alanlar"]}
    assert alan["Ülke"]["alan"] == "country" and alan["Ülke"]["yazilabilir"]
    assert not alan["Not Uyd"]["yazilabilir"] and "şema kararı" in alan["Not Uyd"]["neden"]
    assert not alan["Tedarikçi Adı"]["yazilabilir"]
    assert _q(db_path, "SELECT name, country FROM suppliers WHERE vkn='2222222208'")[0] == ("Uydurma Ted B", "DE")
    # başka tedarikçinin VKN'si verilemez (UNIQUE) — satır hatası, sessiz değil
    j = veri.post("/api/import/enrich/apply",
                  json={"ilk_satir_baslik": True, "metin": "Tedarikçi Kodu\tVKN\r\nT-UYD-2\t1111111106\r\n"}).json()
    assert j["hatalar"] and j["hatalar"][0]["satir"] == 2 and j["degisen_kayit"] == 0


def test_siparis_no_yalniz_extra(veri, db_path):
    kalem_once = _q(db_path, "SELECT * FROM order_items ORDER BY id")
    po_once = _q(db_path, "SELECT id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate "
                          "FROM purchase_orders ORDER BY id")
    metin = "Sipariş No\tDepartman\tSerbest Not Uyd\tProje\r\nS1\tUydurma Bölüm\tnot-1\tPRJ-UYD\r\n"
    j = veri.post("/api/import/enrich/apply", json={"ilk_satir_baslik": True, "metin": metin}).json()
    alan = {d["baslik"]: d for d in j["alanlar"]}
    assert alan["Departman"]["tur"] == "taninan" and alan["Serbest Not Uyd"]["tur"] == "serbest"
    assert not alan["Proje"]["yazilabilir"] and "kalemi" in alan["Proje"]["neden"]
    ex = json.loads(_q(db_path, "SELECT extra FROM purchase_orders WHERE order_no='S1'")[0][0])
    assert ex == {"departman": "Uydurma Bölüm", "serbest_not_uyd": "not-1"}
    assert _q(db_path, "SELECT * FROM order_items ORDER BY id") == kalem_once
    assert _q(db_path, "SELECT id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate "
                       "FROM purchase_orders ORDER BY id") == po_once
    reg = dict((r[0], (r[1], r[2])) for r in _q(db_path, "SELECT key, entity, source FROM field_registry"))
    assert reg["serbest_not_uyd"] == ("purchase_orders", "serbest") and reg["departman"][0] == "purchase_orders"


def test_anahtar_yoksa_400_ve_elle_anahtar(veri, db_path):
    r = veri.post("/api/import/enrich/preview", json={"metin": "Renk Uyd\tMarka\r\nmavi\tX\r\n"})
    assert r.status_code == 400
    # başlıksız yapıştırma: anahtar ve alan elle seçilir
    r = veri.post("/api/import/enrich/preview", json={
        "metin": "UYD1004\tMarka Uyd\r\n", "ilk_satir_baslik": False, "anahtar_tur": "urun_kodu",
        "anahtar_sutun": 0, "alanlar": {"1": "marka"}})
    assert r.status_code == 200, r.text
    assert r.json()["eslesen"] == 1 and r.json()["doldurulan_alan"] == 1


def test_yazim_farki_normalizasyonu_turkce_i_ve_ayrac():
    from app.services.zenginlestirme import _norm_anahtar
    assert _norm_anahtar("ABI-12.3") == _norm_anahtar("abi 12 3") == _norm_anahtar("Abİ_12/3")
    assert _norm_anahtar("UYD.A.1") != _norm_anahtar("UYD.A.2")


def _audit(db_path, action):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in c.execute("SELECT * FROM audit_log WHERE action=? ORDER BY id", (action,))]
    finally:
        c.close()


def test_zenginlestir_denetim_sayilar_var_degerler_yok(veri, db_path):
    veri.post("/api/import/enrich/apply", json={"ilk_satir_baslik": True, "metin": PANO, "dry_run": True})
    assert _audit(db_path, "zenginlestir") == []               # kuru çalıştırma denetime girmez
    j = veri.post("/api/import/enrich/apply", json={"ilk_satir_baslik": True, "metin": PANO}).json()
    a = _audit(db_path, "zenginlestir")
    assert len(a) == 1 and a[0]["ok"] == 1 and a[0]["target"] == "products"
    d = json.loads(a[0]["detail"])
    assert (d["kaynak_tur"], d["anahtar_tur"], d["satir"], d["eslesen"], d["eslesmeyen"], d["catisma"],
            d["catisma_yeniyi_alan"], d["catisma_eskiyi_koruyan"]) == ("pano", "urun_kodu", 7, 4, 2, 2, 1, 1)
    assert d["yedek"] == j["backup"]["name"] and d["degisen_kayit"] == j["degisen_kayit"]
    for deger in ("ZQ.A", "UYD1005", "Sarf Uyd", "Marka Uyd", "Kirtasiye"):
        assert deger not in a[0]["detail"], deger                # anahtar/değer YAZILMAZ


def test_zenginlestir_denetim_yazilamazsa_yapilmaz(veri, db_path):
    from app.services import backup as backup_svc
    yedek_once = len(backup_svc.list_backups())
    once = _extra(db_path, "ZQ.A.1.001")
    c = sqlite3.connect(db_path)
    c.execute("DROP TABLE audit_log")
    c.commit()
    c.close()
    assert veri.post("/api/import/enrich/apply", json={"ilk_satir_baslik": True, "metin": PANO}).status_code == 503
    assert _extra(db_path, "ZQ.A.1.001") == once and len(backup_svc.list_backups()) == yedek_once


# ── Taze-göz düzeltmeleri (KAPI 2026-09-25) ─────────────────────────────────

def test_yazim_onerisi_coklu_normalize_eslesmede_yapilmaz(veri, db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO products(code, name) VALUES('UYD-77', 'Uydurma Tire')")
    c.execute("INSERT INTO products(code, name) VALUES('UYD.77', 'Uydurma Nokta')")
    c.commit()
    c.close()
    j = veri.post("/api/import/enrich/preview", json={"metin": "Malzeme Kodu\tMarka\r\nuyd77\tX\r\n",
                                                       "oneri_kabul": True}).json()
    assert j["eslesen"] == 0 and j["eslesmeyen"]["sayi"] == 1
    assert j["eslesmeyen"]["liste"][0]["oneri"] is None and j["eslesmeyen"]["oneri_olan"] == 0


def test_elle_kilitli_urunde_alt_grup_da_korunur(veri, db_path):
    metin = "Malzeme Kodu\tAlt Grup\r\nUYD1005\tAlt Yeni Uyd\r\n"
    j = veri.post("/api/import/enrich/preview", json={"metin": metin}).json()
    assert j["catisma"]["liste"][0]["kaynak"] == "elle" and j["catisma"]["liste"][0]["karar"] == "eskiyi_koru"
    veri.post("/api/import/enrich/apply", json={"ilk_satir_baslik": True, "metin": metin})
    assert "alt_grup" not in _extra(db_path, "UYD1005")
    veri.post("/api/import/enrich/apply", json={"ilk_satir_baslik": True, "metin": metin, "catismada": "yeniyi_al"})
    assert _extra(db_path, "UYD1005")["alt_grup"] == "Alt Yeni Uyd"
