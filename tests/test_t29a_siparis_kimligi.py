"""Tur 29-A — sipariş kimliği = (firma, sipariş tipi, sipariş no) (DENETIM-27 K1/K2). Tüm veri UYDURMA.

Kimlik     sipariş tipi EŞLENMİŞ ve DOLU ise kimliğe girer (order_key = "<no anahtarı> <tip anahtarı>"; numara
           anahtarında boşluk olamaz → biçim çakışmasız); tip eşlenmemiş/boşsa eski davranış (firma, no).
Eski veri  tipsiz biçimle kayıtlı sipariş, aynı numaranın tipli satırıyla (ya da tersi) karşılaşırsa yükleme
           ÖNİZLEMEDE ve UYGULAMADA reddedilir, hiçbir şey yazılmaz (çift sayım yok).
Göç        eski şemadaki UNIQUE(order_no, company_id, source) kalkar (tablo yeniden kurulur, önce yedek); satır/kalem
           birebir, kalem CASCADE ile silinmez, idempotent.
K2         başlık alanında çelişen dolu değerler: en sık değer, eşitlikte sözlük sırası — satır sırasından bağımsız.
"""
import itertools
import sqlite3

import pytest

BASLIK = ["Sipariş No", "Firma Kodu", "Sipariş Tipi", "Tedarikçi Adı", "Malzeme Adı", "Sipariş Tarihi",
          "Ödeme Koşulu", "Miktar", "Birim Fiyat", "Tutar"]
TIPLI = {"order_no": 0, "company_code": 1, "order_type": 2, "supplier_name": 3, "product_name": 4, "order_date": 5,
         "payment_terms": 6, "quantity": 7, "unit_price": 8, "amount_excl_tax": 9}
TIPSIZ = {k: v for k, v in TIPLI.items() if k != "order_type"}

# 01 / 000000000120: üç ayrı Canias belgesi (tip farklı) — eski program tek siparişe katlıyordu
SATIRLAR = [
    ["000000000120", "01", "PO001", "Uyd Vatan", "Uyd Urun 1", "05.01.2026", "30 gün", "1", "100", "100"],
    ["000000000120", "01", "PO001", "Uyd Vatan", "Uyd Urun 2", "05.01.2026", "30 gün", "2", "50", "100"],
    ["000000000120", "01", "PO006", "Uyd Cem", "Uyd Urun 3", "10.03.2026", "60 gün", "1", "300", "300"],
    ["000000000120", "01", "PO008", "Uyd Afyon", "Uyd Urun 4", "20.08.2026", "Peşin", "1", "700", "700"],
    ["000000000121", "01", "PO001", "Uyd Vatan", "Uyd Urun 1", "06.01.2026", "30 gün", "1", "10", "10"],
]


def _metin(satirlar, baslik=BASLIK):
    return "".join("\t".join(r) + "\r\n" for r in [baslik] + satirlar)


def _yapistir(c, satirlar, esleme, dry_run=False, beklenen=200, data_type="orders", baslik=BASLIK, mode="merge"):
    r = c.post("/api/import/paste/apply", json={
        "metin": _metin(satirlar, baslik), "ilk_satir_baslik": True, "data_type": data_type, "mapping": esleme,
        "mode": mode, "match_key": "order_no", "dry_run": dry_run, "binlik_nokta": False, "gerekce": "",
        "replace_onay": mode == "replace"})
    assert r.status_code == beklenen, r.text[:800]
    return r.json()


def _sorgu(db_path, sql, prm=()):
    c = sqlite3.connect(db_path)
    try:
        return c.execute(sql, prm).fetchall()
    finally:
        c.close()


def _siparisler(db_path):
    return _sorgu(db_path, "SELECT po.order_no, po.order_type, s.name, po.order_date, po.order_key, "
                           "(SELECT COUNT(*) FROM order_items oi WHERE oi.order_id = po.id), "
                           "(SELECT SUM(amount_excl_tax) FROM order_items oi WHERE oi.order_id = po.id) "
                           "FROM purchase_orders po LEFT JOIN suppliers s ON s.id = po.supplier_id "
                           "ORDER BY po.order_no, po.order_type")


def _eski_program_yukle(c, satirlar=None, esleme=None):
    """Eski program durumu: B6 (tipsiz çelişkili numara reddi, denetim siparis-kimlik 2026-10-04) öncesi yüklenmiş
    katlanmış veri. Bugün bu yükleme reddedilir; eski veriyi kurmak için kontrol yalnız bu kurulumda devre dışı."""
    from unittest import mock
    import app.services.importer as I
    with mock.patch.object(I, "tipsiz_siparis_cakisma_kontrol", lambda *a, **k: None):
        return _yapistir(c, SATIRLAR if satirlar is None else satirlar, TIPSIZ if esleme is None else esleme)


def _uyumsuz(db_path):
    import app.database as D
    c = sqlite3.connect(db_path)
    try:
        return D.anahtar_uyumsuz_say(c)
    finally:
        c.close()


# ─── Kimlik anahtarı (tek kaynak) ──────────────────────────────────────────────────────────────────────────────────

def test_siparis_anahtari_tipli_tipsiz():
    from app.services.kimlik import numara_anahtari, siparis_anahtari, tipli_anahtar_mi
    assert siparis_anahtari("000000000120", "po001") == "120 PO001"
    assert siparis_anahtari("000000000120", " PO 001 ") == "120 PO001"
    assert siparis_anahtari("000000000120", None) == numara_anahtari("000000000120") == "120"
    assert siparis_anahtari("000000000120", "  ") == "120"
    assert siparis_anahtari(None, "PO001") is None and siparis_anahtari("", "PO001") is None
    # numara anahtarı boşluk taşıyamaz → tipli biçim hiçbir tipsiz anahtarla çakışamaz
    assert numara_anahtari("120 PO001") == "120PO001"
    assert tipli_anahtar_mi("120 PO001") and not tipli_anahtar_mi("120") and not tipli_anahtar_mi(None)


# ─── İçe aktarma ───────────────────────────────────────────────────────────────────────────────────────────────────

def test_ayni_no_farkli_tip_ayri_siparis_tek_tedarikci(admin_client, db_path):
    r = _yapistir(admin_client, SATIRLAR, TIPLI)
    assert r["inserted"] == 4 and r.get("items_inserted") == 5
    s = _siparisler(db_path)
    assert [(x[0], x[1], x[2], x[3], x[5], x[6]) for x in s] == [
        ("000000000120", "PO001", "Uyd Vatan", "2026-01-05", 2, 200.0),
        ("000000000120", "PO006", "Uyd Cem", "2026-03-10", 1, 300.0),
        ("000000000120", "PO008", "Uyd Afyon", "2026-08-20", 1, 700.0),
        ("000000000121", "PO001", "Uyd Vatan", "2026-01-06", 1, 10.0),
    ]
    assert [x[4] for x in s] == ["120 PO001", "120 PO006", "120 PO008", "121 PO001"]
    assert _uyumsuz(db_path) == 0


def test_tip_eslenmemis_eski_davranis_firma_no(admin_client, db_path):
    """Tip eşlenmemiş: kimlik (firma, no). Aynı no farklı tedarikçi/tarih taşıyorsa (B6) yükleme reddedilir — sessiz
    katlama yok; eski program (kontrol öncesi) dört satırı tek siparişe katlıyordu."""
    r = _yapistir(admin_client, SATIRLAR, TIPSIZ, beklenen=400)
    assert "Sipariş Tipi sütununu eşleyin" in str(r)
    assert _siparisler(db_path) == []
    _eski_program_yukle(admin_client)
    s = _siparisler(db_path)
    assert [(x[0], x[4], x[5], x[6]) for x in s] == [("000000000120", "120", 4, 1200.0),
                                                     ("000000000121", "121", 1, 10.0)]
    assert _uyumsuz(db_path) == 0


def test_tip_bos_satir_tipsiz_kimlik_ayri_siparis(admin_client, db_path):
    satir = SATIRLAR[:2] + [["000000000120", "01", "", "Uyd Bos", "Uyd Urun 9", "07.01.2026", "", "1", "5", "5"]]
    _yapistir(admin_client, satir, TIPLI)
    _yapistir(admin_client, satir, TIPLI)          # ikinci yükleme: ret yok (dosyada iki biçim de var), çift yok
    s = _siparisler(db_path)
    assert [(x[1], x[4], x[5]) for x in s] == [(None, "120", 1), ("PO001", "120 PO001", 2)]
    assert _uyumsuz(db_path) == 0


def test_yeniden_yukleme_ters_sira_cift_sayim_yok(admin_client, db_path):
    _yapistir(admin_client, SATIRLAR, TIPLI)
    once = _siparisler(db_path)
    r = _yapistir(admin_client, list(reversed(SATIRLAR)), TIPLI)
    assert r["inserted"] == 0 and r["updated"] == 4
    assert _siparisler(db_path) == once
    assert _sorgu(db_path, "SELECT COUNT(*), SUM(amount_excl_tax) FROM order_items")[0] == (5, 1210.0)


def test_yazim_farkli_numara_ve_tip_ayni_siparise_baglanir(admin_client, db_path):
    _yapistir(admin_client, SATIRLAR, TIPLI)
    farkli = [["120", "01", "po006", "Uyd Cem", "Uyd Urun 3", "10.03.2026", "60 gün", "3", "100", "300"]]
    _yapistir(admin_client, farkli, TIPLI)
    s = _siparisler(db_path)
    assert len(s) == 4
    po006 = [x for x in s if x[4] == "120 PO006"]
    assert len(po006) == 1 and po006[0][0] == "000000000120" and po006[0][5] == 1


# ─── Eski veri güvenliği (kural b: ön-kontrol reddi) ───────────────────────────────────────────────────────────────

def _eski_bicim_db(admin_client, db_path):
    """Eski program: tip eşlenmiş ama kimlik (firma, no) — üç belge tek siparişe katlanmış, tip ilk satırınki."""
    _eski_program_yukle(admin_client)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET order_type='PO001'")
    c.commit()
    c.close()


@pytest.mark.parametrize("dry_run", [True, False])
def test_eski_bicimli_db_tipli_yukleme_reddedilir_hicbir_sey_yazilmaz(admin_client, db_path, dry_run):
    _eski_bicim_db(admin_client, db_path)
    once = (_siparisler(db_path), _sorgu(db_path, "SELECT COUNT(*) FROM import_runs"))
    r = admin_client.post("/api/import/paste/apply", json={
        "metin": _metin(SATIRLAR), "ilk_satir_baslik": True, "data_type": "orders", "mapping": TIPLI,
        "mode": "merge", "match_key": "order_no", "dry_run": dry_run, "binlik_nokta": False, "gerekce": "",
        "replace_onay": False})
    assert r.status_code == 400, r.text[:500]
    metin = r.text
    assert "eski kimlik biçimiyle" in metin and "Veriyi komple sil" in metin
    assert _siparisler(db_path) == once[0]


def test_eski_bicimli_db_kismi_dosya_da_reddedilir(admin_client, db_path):
    """Yalnız Mart belgesi (PO006) gelse: eski katlanmış sipariş PO006 kalemini de taşıyor → çift sayım olurdu."""
    _eski_bicim_db(admin_client, db_path)
    _yapistir(admin_client, [SATIRLAR[2]], TIPLI, beklenen=400)
    assert _sorgu(db_path, "SELECT COUNT(*), SUM(amount_excl_tax) FROM order_items")[0] == (5, 1210.0)


def test_eski_bicimli_db_tipsiz_yukleme_eski_davranis(admin_client, db_path):
    _eski_bicim_db(admin_client, db_path)
    _yapistir(admin_client, SATIRLAR, TIPSIZ, beklenen=400)        # B6: çelişkili tipsiz numara artık katlanmaz
    assert _sorgu(db_path, "SELECT COUNT(*) FROM purchase_orders")[0][0] == 2
    _yapistir(admin_client, [SATIRLAR[0], SATIRLAR[1], SATIRLAR[4]], TIPSIZ)    # çelişkisiz tipsiz: eski davranış
    assert _sorgu(db_path, "SELECT COUNT(*) FROM purchase_orders")[0][0] == 2


def test_tipli_db_tipsiz_yukleme_reddedilir(admin_client, db_path):
    _yapistir(admin_client, SATIRLAR, TIPLI)
    r = _yapistir(admin_client, SATIRLAR, TIPSIZ, beklenen=400)
    assert "Sipariş Tipi" in str(r)
    assert _sorgu(db_path, "SELECT COUNT(*) FROM purchase_orders")[0][0] == 4


def test_tumunu_yaz_eski_bicimi_temizler_ret_yok(admin_client, db_path):
    _eski_bicim_db(admin_client, db_path)
    _yapistir(admin_client, SATIRLAR, TIPLI, mode="replace")
    assert len(_siparisler(db_path)) == 4
    assert _sorgu(db_path, "SELECT COUNT(*), SUM(amount_excl_tax) FROM order_items")[0] == (5, 1210.0)


def test_veriyi_sil_sonra_tipli_yukleme_kabul(admin_client, db_path):
    _eski_bicim_db(admin_client, db_path)
    c = sqlite3.connect(db_path)
    c.execute("DELETE FROM order_items")
    c.execute("DELETE FROM purchase_orders")
    c.commit()
    c.close()
    _yapistir(admin_client, SATIRLAR, TIPLI)
    assert len(_siparisler(db_path)) == 4


# ─── Göç: ham numara tekilliği kalkar ──────────────────────────────────────────────────────────────────────────────

def _eski_semaya_cevir(db_path):
    """Yeni şemayı eski hâline (UNIQUE(order_no, company_id, source)) çevirir — 29-A öncesi veritabanı benzetimi."""
    c = sqlite3.connect(db_path)
    c.execute("PRAGMA foreign_keys=OFF")
    tanim = c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='purchase_orders'").fetchone()[0]
    assert "UNIQUE(order_no, company_id, source)" not in tanim
    dizinler = [r[0] for r in c.execute("SELECT sql FROM sqlite_master WHERE type='index' AND "
                                        "tbl_name='purchase_orders' AND sql IS NOT NULL")]
    cols = [r[1] for r in c.execute("PRAGMA table_info(purchase_orders)")]
    eski = tanim.replace("CREATE TABLE purchase_orders", "CREATE TABLE po_eski", 1).rstrip()
    assert eski.endswith(")")
    eski = eski[:-1] + ", UNIQUE(order_no, company_id, source))"
    c.execute(eski)
    c.execute(f"INSERT INTO po_eski({', '.join(cols)}) SELECT {', '.join(cols)} FROM purchase_orders")
    c.execute("DROP TABLE purchase_orders")
    c.execute("PRAGMA legacy_alter_table=ON")
    c.execute("ALTER TABLE po_eski RENAME TO purchase_orders")
    for d in dizinler:
        c.execute(d)
    c.commit()
    c.close()


def test_goc_ham_unique_kalkar_veri_birebir_kalem_silinmez_idempotent(admin_client, db_path):
    import app.database as D
    _eski_program_yukle(admin_client)
    _eski_semaya_cevir(db_path)
    assert _sorgu(db_path, "SELECT COUNT(*) FROM sqlite_master WHERE name LIKE 'sqlite_autoindex_purchase_orders%'"
                  )[0][0] == 1
    once_po = _sorgu(db_path, "SELECT * FROM purchase_orders ORDER BY id")
    once_oi = _sorgu(db_path, "SELECT * FROM order_items ORDER BY id")
    dizin_once = sorted(r[0] for r in _sorgu(db_path, "SELECT name FROM sqlite_master WHERE type='index' AND "
                                                      "tbl_name='purchase_orders' AND sql IS NOT NULL"))
    D.init_db()
    assert _sorgu(db_path, "SELECT COUNT(*) FROM sqlite_master WHERE name LIKE 'sqlite_autoindex_purchase_orders%'"
                  )[0][0] == 0
    assert _sorgu(db_path, "SELECT * FROM purchase_orders ORDER BY id") == once_po
    assert _sorgu(db_path, "SELECT * FROM order_items ORDER BY id") == once_oi
    assert sorted(r[0] for r in _sorgu(db_path, "SELECT name FROM sqlite_master WHERE type='index' AND "
                                                "tbl_name='purchase_orders' AND sql IS NOT NULL")) == dizin_once
    assert _sorgu(db_path, "PRAGMA foreign_key_check") == []
    assert any("goc-t29a" in n for n in __import__("os").listdir(
        __import__("app.services.backup", fromlist=["x"]).backup_dir()))
    tanim = _sorgu(db_path, "SELECT sql FROM sqlite_master WHERE name='purchase_orders'")[0][0]
    D.init_db()                                                   # idempotent: ikinci koşu tabloya dokunmaz
    assert _sorgu(db_path, "SELECT sql FROM sqlite_master WHERE name='purchase_orders'")[0][0] == tanim
    # göç sonrası CASCADE hâlâ çalışır ve tipli yükleme (kural b) eski biçimi görür
    c = sqlite3.connect(db_path)
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("DELETE FROM purchase_orders WHERE order_no='000000000121'")
    c.commit()
    c.close()
    assert _sorgu(db_path, "SELECT COUNT(*) FROM order_items")[0][0] == 4


# ─── K2: başlık birleştirme satır sırasından bağımsız ─────────────────────────────────────────────────────────────

K2 = [  # B6 (2026-10-04): tipsiz çelişki artık ret → K2 kuralı aynı tipli belge içinde sınanır · 01/S9 tek sipariş, tedarikçi ve ödeme koşulu çelişiyor (Zeta 2, Alfa 1) · 01/S8 eşitlik (Zeta 1, Alfa 1)
    ["S9", "01", "PO001", "Uyd Zeta", "Uyd Urun 1", "05.01.2026", "60 gün", "1", "1", "1"],
    ["S9", "01", "PO001", "Uyd Alfa", "Uyd Urun 2", "03.01.2026", "30 gün", "1", "2", "2"],
    ["S9", "01", "PO001", "Uyd Zeta", "Uyd Urun 3", "", "60 gün", "1", "3", "3"],
    ["S8", "01", "PO001", "Uyd Zeta", "Uyd Urun 4", "09.01.2026", "60 gün", "1", "4", "4"],
    ["S8", "01", "PO001", "Uyd Alfa", "Uyd Urun 5", "08.01.2026", "30 gün", "1", "5", "5"],
]


def test_k2_baslik_en_sik_esitlikte_sozluk_sirasi_sira_bagimsiz(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import app.database as D
    from app.main import app
    sonuclar = set()
    sirala = list(itertools.permutations(range(5)))[::7] + [tuple(reversed(range(5)))]
    for n, p in enumerate(sirala):
        yol = str(tmp_path / f"k2_{n}.db")
        monkeypatch.setattr(D, "DB_PATH", yol)
        with TestClient(app) as c:
            c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
            c.post("/api/auth/change-password", json={"old_password": "admin123", "new_password": "Test-Sifre-2026"})
            _yapistir(c, [K2[i] for i in p], TIPLI)
        sonuclar.add(tuple(_sorgu(yol, "SELECT po.order_no, s.name, po.payment_terms, po.order_date FROM "
                                       "purchase_orders po JOIN suppliers s ON s.id = po.supplier_id ORDER BY 1")))
    assert sonuclar == {(("S8", "Uyd Alfa", "30 gün", "2026-01-08"), ("S9", "Uyd Zeta", "60 gün", "2026-01-03"))}


def test_k2_talep_basligi_en_sik_sira_bagimsiz(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    import app.database as D
    from app.main import app
    bas = ["Talep No", "Firma Kodu", "Talep Eden", "Malzeme Adı", "Miktar"]
    es = {"req_no": 0, "company_code": 1, "requestor": 2, "product_name": 3, "quantity": 4}
    t = [["T1", "01", "Zeynep", "Uyd U1", "1"], ["T1", "01", "Ahmet", "Uyd U2", "1"], ["T1", "01", "Zeynep", "Uyd U3", "1"]]
    sonuclar = set()
    for n, p in enumerate(itertools.permutations(range(3))):
        yol = str(tmp_path / f"t_{n}.db")
        monkeypatch.setattr(D, "DB_PATH", yol)
        with TestClient(app) as c:
            c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
            c.post("/api/auth/change-password", json={"old_password": "admin123", "new_password": "Test-Sifre-2026"})
            _yapistir(c, [t[i] for i in p], es, data_type="requisitions", baslik=bas)
        sonuclar.add(tuple(_sorgu(yol, "SELECT req_no, requestor FROM requisitions")))
    assert sonuclar == {(("T1", "Zeynep"),)}


# ─── Paket mükerrer kimliği ────────────────────────────────────────────────────────────────────────────────────────

def test_paket_mukerrer_tip_kimlige_girer(admin_client, db_path):
    from app.routers import import_paket as P
    es = {"company_code": 0, "order_no": 1, "order_type": 2}
    p1 = (None, [["01", "120", "PO001"]], 0, "atla", "merge", es, "order_no")
    p2 = (None, [["01", "000120", "PO006"], ["01", "120", "po001"]], 0, "atla", "merge", es, "order_no")
    oz, _ = P._mukerrer_tara("orders", [p1, p2], es, set())
    assert oz["dosyalar_arasi"] == 1 and "order_type" in oz["kimlik_alanlari"]
    _yapistir(admin_client, SATIRLAR, TIPLI)
    db = P._db_kimlikleri("orders", "order_no", None, ("order_type",))
    oz, _ = P._mukerrer_tara("orders", [(None, [["01", "120", "PO006"], ["01", "120", "PO003"]], 0, "atla",
                                         "merge", es, "order_no")], es, db)
    assert oz["veritabaninda"] == 1
    # tip eşlenmemiş: eski kimlik (firma, no) — tipli DB anahtarıyla eşleşmez, sayım "olası" değil 0
    es2 = {"company_code": 0, "order_no": 1}
    db2 = P._db_kimlikleri("orders", "order_no", None, ())
    oz, _ = P._mukerrer_tara("orders", [(None, [["01", "120"]], 0, "atla", "merge", es2, "order_no")], es2, db2)
    assert oz["veritabaninda"] == 0


# ─── Yeniden eşleme: sipariş tipi artık kimlik alanı ───────────────────────────────────────────────────────────────

def test_yeniden_esleme_sip_tipi_sutunu_degisemez(admin_client, db_path):
    import io
    import json
    import openpyxl
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in [BASLIK] + SATIRLAR:
        ws.append(r)
    bio = io.BytesIO()
    wb.save(bio)
    r = admin_client.post("/api/import/apply", files={"file": ("s.xlsx", bio.getvalue(), "application/octet-stream")},
                          data={"mapping_json": json.dumps(TIPLI), "data_type": "orders", "dry_run": "false",
                                "mode": "merge", "replace_onay": "false"})
    assert r.status_code == 200, r.text[:400]
    rid = r.json()["import_run_id"]
    y = admin_client.post(f"/api/import/runs/{rid}/yeniden-esle", json={"mapping": {**TIPLI, "order_type": 6},
                                                                         "dry_run": True})
    assert y.status_code == 422 and y.json()["detail"]["alanlar"] == ["order_type"]


# ─── Denetim 30 (O1/O2) ────────────────────────────────────────────────────────────────────────────────────────────

def test_db_de_iki_bicim_varsa_kismi_tipli_yukleme_reddedilmez(admin_client, db_path):
    """O1: DB'de aynı numaranın hem tipsiz hem tipli kaydı yeni kodla açıldıysa, yalnız tipli satır içeren kısmi dosya
    ret DEĞİL — tipli kayıt yenilenir, çift sayım yok."""
    satir = SATIRLAR[:2] + [["000000000120", "01", "", "Uyd Bos", "Uyd Urun 9", "07.01.2026", "", "1", "5", "5"]]
    _yapistir(admin_client, satir, TIPLI)
    once = _siparisler(db_path)
    _yapistir(admin_client, SATIRLAR[:2], TIPLI)
    assert _siparisler(db_path) == once
    _yapistir(admin_client, [satir[2]], TIPLI)                   # ters yön: yalnız tipsiz satır
    assert _siparisler(db_path) == once


def test_goc_yari_kalirsa_geri_alinir_tablo_ve_kalem_ayni(admin_client, db_path):
    """O2: göç yarıda hata verirse (ara tablo adı dolu) purchase_orders ve kalemler olduğu gibi kalır, ham UNIQUE
    yerinde durur; sonraki temiz açılış göçü tamamlar."""
    import app.database as D
    _eski_program_yukle(admin_client)
    _eski_semaya_cevir(db_path)
    c = sqlite3.connect(db_path)
    c.execute("CREATE TABLE _goc_t29a_po(x)")
    c.commit()
    c.close()
    once_po = _sorgu(db_path, "SELECT * FROM purchase_orders ORDER BY id")
    once_oi = _sorgu(db_path, "SELECT * FROM order_items ORDER BY id")
    with pytest.raises(Exception):
        D.init_db()
    assert _sorgu(db_path, "SELECT * FROM purchase_orders ORDER BY id") == once_po
    assert _sorgu(db_path, "SELECT * FROM order_items ORDER BY id") == once_oi
    assert _sorgu(db_path, "SELECT COUNT(*) FROM sqlite_master WHERE name LIKE 'sqlite_autoindex_purchase_orders%'"
                  )[0][0] == 1
    c = sqlite3.connect(db_path)
    c.execute("DROP TABLE _goc_t29a_po")
    c.commit()
    c.close()
    D.init_db()
    assert _sorgu(db_path, "SELECT * FROM purchase_orders ORDER BY id") == once_po
    assert _sorgu(db_path, "SELECT COUNT(*) FROM sqlite_master WHERE name LIKE 'sqlite_autoindex_purchase_orders%'"
                  )[0][0] == 0
