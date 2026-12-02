"""Tur 11 T11D — kaynak dosya saklama, yeniden eşleme ucu, satır kaynağı (import_run_id), talep/cari serbest alanı.
Tüm veri UYDURMADIR."""
import io
import json
import os
import sqlite3

import openpyxl
import pytest

from app import database
from app.services import yeniden_esleme as ye

H = ["Sipariş No", "Firma Kodu", "Tedarikçi", "Malzeme", "Miktar", "Tutar", "Proje", "Depo Yeri"]
SATIRLAR = [
    ["QS-1", "Z01", "Uydurma Tedarik A", "Uydurma Vida", 2, 100.0, "PRJ-ALFA", "RAF-1"],
    ["QS-1", "Z01", "Uydurma Tedarik A", "Uydurma Somun", 3, 50.0, "PRJ-ALFA", "RAF-2"],
    ["QS-2", "Z01", "Uydurma Tedarik B", "Uydurma Pul", 1, 10.0, "PRJ-BETA", "RAF-3"],
    ["QS-3", "Z01", "Uydurma Tedarik B", "Uydurma Pul", 4, 40.0, "PRJ-GAMA", "RAF-4"],
]
TEMEL = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "quantity": 4,
         "amount_excl_tax": 5}
# Yanlış eşleme: "Depo Yeri" sütunu (7) proje + departman + marka + ödeme koşuluna gitti; "Proje" (6) serbest kaldı
YANLIS = {**TEMEL, "proje": 7, "departman": 7, "marka": 7, "payment_terms": 7}
DOGRU = {**TEMEL, "proje": 6}


def _xlsx(headers, rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def _yukle(c, data, mapping, data_type="orders", dry_run=False, ad="siparis.xlsx", mode="merge"):
    r = c.post("/api/import/apply", files={"file": (ad, data, "application/octet-stream")},
               data={"mapping_json": json.dumps(mapping), "data_type": data_type, "dry_run": str(dry_run).lower(),
                     "mode": mode, "replace_onay": str(mode == "replace").lower()})
    assert r.status_code == 200, r.text
    return r.json()


def _esle(c, run_id, mapping, dry_run=True, **kw):
    return c.post(f"/api/import/runs/{run_id}/yeniden-esle", json={"mapping": mapping, "dry_run": dry_run, **kw})


def _db(db_path):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    return c


def _dokum(db_path):
    c = _db(db_path)
    try:
        return {t: [tuple(r) for r in c.execute(f"SELECT * FROM {t} ORDER BY id")]
                for t in ("purchase_orders", "order_items", "products", "suppliers", "requisitions", "quotes",
                          "ledger_balances", "companies")} | {
            "field_registry": [tuple(r) for r in c.execute("SELECT key, entity, source FROM field_registry ORDER BY key")]}
    finally:
        c.close()


def _po(db_path, no):
    c = _db(db_path)
    try:
        r = c.execute("SELECT * FROM purchase_orders WHERE order_no=?", (no,)).fetchone()
        return dict(r) | {"extra": json.loads(r["extra"]) if r["extra"] else {}}
    finally:
        c.close()


def _kalemler(db_path, no):
    c = _db(db_path)
    try:
        return [json.loads(r[0]) if r[0] else {} for r in c.execute(
            "SELECT oi.extra FROM order_items oi JOIN purchase_orders po ON po.id=oi.order_id WHERE po.order_no=? "
            "ORDER BY oi.id", (no,))]
    finally:
        c.close()


def _fark(ye_sonuc):
    return {(f["tablo"], f["alan"]): (f["degisecek"], f["bosalacak"], f["dolacak"]) for f in ye_sonuc["fark"]}


def _temizlenmedi(ye_sonuc):
    assert all(t["not"].startswith("temizlenmedi") for t in ye_sonuc["temizlenmedi"])
    return {(t["tablo"], t["alan"]): t["kayit"] for t in ye_sonuc["temizlenmedi"]}


# ─── Saklama ─────────────────────────────────────────────────────────────────

def test_gercek_yukleme_dosyayi_saklar_kuru_saklamaz(admin_client, db_path):
    veri = _xlsx(H, SATIRLAR)
    kuru = _yukle(admin_client, veri, YANLIS, dry_run=True)
    gercek = _yukle(admin_client, veri, YANLIS)
    c = _db(db_path)
    k = {r["id"]: dict(r) for r in c.execute("SELECT * FROM import_runs")}
    c.close()
    assert k[kuru["import_run_id"]]["kaynak_dosya"] is None
    rid = gercek["import_run_id"]
    assert gercek["kaynak_dosya"] == k[rid]["kaynak_dosya"] == f"{rid}-siparis.xlsx"
    yol = os.path.join(os.path.dirname(db_path), "yuklemeler", k[rid]["kaynak_dosya"])
    with open(yol, "rb") as f:
        assert f.read() == veri
    es = json.loads(k[rid]["esleme"])
    assert es["mapping"] == YANLIS and es["veri_turu"] == "orders" and es["mod"] == "merge"
    assert es["baslik_satiri"] == 0 and es["atla"] == 0 and es["match_key"] == "order_no"
    # satır kaynağı: yazılan siparişler bu yüklemenin damgasını taşır
    assert {_po(db_path, n)["import_run_id"] for n in ("QS-1", "QS-2", "QS-3")} == {rid}
    d = admin_client.get(f"/api/import/runs/{rid}").json()
    assert d["dosya_var"] and d["yeniden_eslenebilir"] and d["engel"] is None and d["basliklar"] == H
    assert d["esleme"]["mapping"] == YANLIS
    liste = admin_client.get("/api/import/runs").json()["kayitlar"]
    assert next(x for x in liste if x["id"] == rid)["esleme"]["mapping"] == YANLIS


def test_saklama_son_20_yukleme_kaydi_kalir(admin_client, db_path):
    klasor = os.path.join(os.path.dirname(db_path), "yuklemeler")
    ids = []
    for i in range(22):
        ids.append(_yukle(admin_client, _xlsx(H, [[f"QN-{i}", "Z01", "Uydurma T", "Uydurma U", 1, 1.0, "", ""]]),
                          TEMEL, ad=f"yukleme {i}.xlsx")["import_run_id"])
    os.makedirs(klasor, exist_ok=True)
    with open(os.path.join(klasor, "not-benim.md"), "w") as f:   # biçim dışı dosyaya budama dokunmaz
        f.write("uydurma")
    ye.budama()
    dosyalar = sorted(os.listdir(klasor))
    assert len([d for d in dosyalar if d.endswith(".xlsx")]) == 20 and "not-benim.md" in dosyalar
    c = _db(db_path)
    kd = {r["id"]: r["kaynak_dosya"] for r in c.execute("SELECT id, kaynak_dosya FROM import_runs")}
    c.close()
    assert len(kd) == 22                                         # kayıtlar SİLİNMEZ
    assert kd[ids[0]] is None and kd[ids[1]] is None and all(kd[i] for i in ids[2:])
    assert kd[ids[5]] == f"{ids[5]}-yukleme_5.xlsx"
    r = _esle(admin_client, ids[0], TEMEL)
    assert r.status_code == 409 and "saklanmamış" in r.json()["detail"]


def test_yol_guvenligi(admin_client, db_path):
    assert ye.guvenli_kok("../../etc/passwd.xlsx") == "passwd"
    assert ye.guvenli_kok("..\\..\\Windows\\sistem.xlsx") == "sistem"
    assert ye.guvenli_kok("C:\\veri\\ç ö ş.xlsx") == "dosya"        # ASCII dışı → varsayılan gövde
    assert ye.guvenli_kok("..") == "dosya"
    for kotu in ("../procurement.db", "1-../../x.xlsx", "..\\1-a.xlsx", "/etc/1-a.xlsx", "C:\\1-a.xlsx",
                 "1-a.xlsx/../../b.xlsx", "1-a.exe", "0-a.xlsx", "1-.xlsx"):
        assert ye.dosya_yolu(kotu) is None
    rid = _yukle(admin_client, _xlsx(H, SATIRLAR[:1]), TEMEL, ad="../../kotu ad.xlsx")["import_run_id"]
    c = _db(db_path)
    ad = c.execute("SELECT kaynak_dosya FROM import_runs WHERE id=?", (rid,)).fetchone()[0]
    assert ad == f"{rid}-kotu_ad.xlsx"
    assert os.path.isfile(os.path.join(os.path.dirname(db_path), "yuklemeler", ad))
    # kayıt kurcalanıp klasör dışını gösterse de okunmaz
    c.execute("UPDATE import_runs SET kaynak_dosya='../test.db' WHERE id=?", (rid,))
    c.commit()
    c.close()
    d = admin_client.get(f"/api/import/runs/{rid}").json()
    assert d["dosya_var"] is False and d["yeniden_eslenebilir"] is False
    assert _esle(admin_client, rid, TEMEL).status_code == 409


def test_yedek_klasoru_etkilenmez(admin_client, db_path):
    rid = _yukle(admin_client, _xlsx(H, SATIRLAR), TEMEL)["import_run_id"]
    klasor = os.path.join(os.path.dirname(db_path), "yuklemeler")
    once = sorted(os.listdir(klasor))
    ad = admin_client.post("/api/settings/backups").json()["name"]
    yedekler = os.listdir(os.path.join(os.path.dirname(db_path), "yedekler"))
    assert all(not y.startswith(f"{rid}-") for y in yedekler)
    assert admin_client.post(f"/api/settings/backups/{ad}/restore").status_code == 200
    assert sorted(os.listdir(klasor)) == once
    assert admin_client.get(f"/api/import/runs/{rid}").json()["dosya_var"]


# ─── Yeniden eşleme ──────────────────────────────────────────────────────────

def test_kuru_yeniden_esleme_fark_verir_veri_yazmaz(admin_client, db_path):
    rid = _yukle(admin_client, _xlsx(H, SATIRLAR), YANLIS)["import_run_id"]
    once = _dokum(db_path)
    r = _esle(admin_client, rid, DOGRU)
    assert r.status_code == 200, r.text
    s = r.json()
    assert s["dry_run"] is True and _dokum(db_path) == once          # veri tabloları aynı
    y = s["yeniden_esleme"]
    assert y["kaynak_run_id"] == rid and y["dokunulmayan_satir"] == 0 and y["bulunamayan_satir"] == 0
    f = _fark(y)
    # sipariş başlığı: tanınan sütun (ödeme koşulu) bu yüklemenin satırında yeniden yazılır → boşalır (3 sipariş)
    assert f[("purchase_orders", "payment_terms")] == (0, 3, 0)
    # başlık serbest alanı (departman) ve ürün alanı (marka) TEMİZLENMEZ (T11E şüphede silme) — söylenir
    assert ("purchase_orders", "alan:departman") not in f and ("products", "alan:marka") not in f
    assert _temizlenmedi(y) == {("purchase_orders", "alan:departman"): 3, ("products", "alan:marka"): 3}
    # kalem: proje değeri değişir (Depo Yeri → Proje), Proje'nin serbest kopyası boşalır, Depo Yeri serbest dolar
    assert f[("order_items", "alan:proje")] == (4, 0, 0)
    assert f[("order_items", "alan:proje_2")] == (0, 4, 0)
    assert f[("order_items", "alan:depo_yeri")] == (0, 0, 4)
    assert y["kalem_sayisi"] == {"once": 4, "sonra": 4}
    # kuru çalıştırma da kayda düşer; onceki_run_id bağlı, dosya yok
    c = _db(db_path)
    k = dict(c.execute("SELECT * FROM import_runs WHERE id=?", (s["import_run_id"],)).fetchone())
    c.close()
    assert k["dry_run"] == 1 and k["onceki_run_id"] == rid and k["kaynak_tur"] == "yeniden_esleme"
    assert k["kaynak_dosya"] is None
    assert admin_client.get(f"/api/import/runs/{rid}").json()["yeniden_eslenebilir"]   # kuru olan engel değil


def test_gercek_yeniden_esleme_yanlis_alani_temizler(admin_client, db_path):
    rid = _yukle(admin_client, _xlsx(H, SATIRLAR), YANLIS)["import_run_id"]
    assert _po(db_path, "QS-1")["extra"]["departman"] == "RAF-2"          # iki kalemli siparişte son satır
    r = _esle(admin_client, rid, DOGRU, dry_run=False)
    assert r.status_code == 200, r.text
    s = r.json()
    yeni = s["import_run_id"]
    assert s["backup"] and yeni != rid
    po = _po(db_path, "QS-1")
    assert po["payment_terms"] is None and po["import_run_id"] == yeni
    assert po["extra"]["departman"] == "RAF-2"            # başlık serbest alanı temizlenmez (T11E), yanıtta söylenir
    assert _temizlenmedi(s["yeniden_esleme"])[("purchase_orders", "alan:departman")] == 3
    assert _kalemler(db_path, "QS-1") == [{"proje": "PRJ-ALFA", "depo_yeri": "RAF-1"},
                                          {"proje": "PRJ-ALFA", "depo_yeri": "RAF-2"}]
    c = _db(db_path)
    markalar = [r[0] for r in c.execute("SELECT json_extract(extra, '$.marka') FROM products")]
    k = dict(c.execute("SELECT * FROM import_runs WHERE id=?", (yeni,)).fetchone())
    anahtarlar = {r[0] for r in c.execute("SELECT key FROM field_registry")}
    denetim = [dict(r) for r in c.execute("SELECT * FROM audit_log WHERE action='yeniden_esle'")]
    c.close()
    assert markalar and all(m is not None for m in markalar)          # ürün alanı temizlenmez (T11E)
    assert "proje_2" not in anahtarlar and "depo_yeri" in anahtarlar
    assert k["kaynak_tur"] == "yeniden_esleme" and k["onceki_run_id"] == rid and k["dry_run"] == 0
    assert k["kaynak_dosya"] == f"{rid}-siparis.xlsx" and json.loads(k["esleme"])["mapping"] == DOGRU
    assert len(denetim) == 1 and json.loads(denetim[0]["detail"])["onceki_run_id"] == rid
    # aynı yükleme ikinci kez yeniden eşlenemez; en son kayıt (yeni) eşlenebilir
    r2 = _esle(admin_client, rid, DOGRU)
    assert r2.status_code == 409 and f"#{yeni}" in r2.json()["detail"]
    r3 = _esle(admin_client, yeni, YANLIS)
    assert r3.status_code == 200 and r3.json()["yeniden_esleme"]["dokunulmayan_satir"] == 0
    assert _fark(r3.json()["yeniden_esleme"])[("purchase_orders", "payment_terms")] == (0, 0, 3)


def test_sonraki_yuklemenin_satirina_dokunulmaz(admin_client, db_path):
    rid = _yukle(admin_client, _xlsx(H, SATIRLAR), YANLIS)["import_run_id"]
    # sonraki yükleme QS-2'yi değiştirir (başka dosya, kendi eşlemesi)
    sonraki = _yukle(admin_client, _xlsx(H, [["QS-2", "Z01", "Uydurma Tedarik B", "Uydurma Pul", 9, 99.0,
                                              "PRJ-SON", "RAF-SON"]]), YANLIS, ad="duzeltme.xlsx")
    qs2_once, kalem_once = _po(db_path, "QS-2"), _kalemler(db_path, "QS-2")
    assert qs2_once["import_run_id"] == sonraki["import_run_id"]
    s = _esle(admin_client, rid, DOGRU).json()["yeniden_esleme"]
    assert s["dokunulmayan_satir"] == 1 and s["dokunulmayan_kayit"] == 1
    f = _fark(s)
    assert f[("purchase_orders", "payment_terms")] == (0, 2, 0)        # QS-1 + QS-3; QS-2 sayılmaz
    r = _esle(admin_client, rid, DOGRU, dry_run=False)
    assert r.status_code == 200
    assert _po(db_path, "QS-2") == qs2_once and _kalemler(db_path, "QS-2") == kalem_once
    assert _po(db_path, "QS-3")["payment_terms"] is None


def test_silinen_satir_yeniden_eklenmez(admin_client, db_path):
    rid = _yukle(admin_client, _xlsx(H, SATIRLAR), YANLIS)["import_run_id"]
    c = _db(db_path)
    c.execute("DELETE FROM order_items WHERE order_id=(SELECT id FROM purchase_orders WHERE order_no='QS-3')")
    c.execute("DELETE FROM purchase_orders WHERE order_no='QS-3'")
    c.commit()
    c.close()
    s = _esle(admin_client, rid, DOGRU, dry_run=False).json()
    assert s["yeniden_esleme"]["bulunamayan_satir"] == 1 and s["inserted"] == 0
    c = _db(db_path)
    assert c.execute("SELECT COUNT(*) FROM purchase_orders WHERE order_no='QS-3'").fetchone()[0] == 0
    c.close()


def test_dosyasiz_ve_gecersiz_kayitlar(admin_client, db_path):
    from app.services.importer import yukleme_kaydi_yaz
    eski = yukleme_kaydi_yaz(kaynak_tur="excel", kaynak_ad="eski.xlsx", data_type="orders", mode="merge",
                             dry_run=False, satir=1)                  # özellikten önceki yükleme gibi
    r = _esle(admin_client, eski, TEMEL)
    assert r.status_code == 409
    assert r.json()["detail"] == "Kaynak dosya saklanmamış — dosyayı yeniden yükleyin"
    d = admin_client.get(f"/api/import/runs/{eski}").json()
    assert d["dosya_var"] is False and d["yeniden_eslenebilir"] is False and d["basliklar"] is None
    assert admin_client.get("/api/import/runs/999999").status_code == 404
    assert _esle(admin_client, 999999, TEMEL).status_code == 404
    kuru = _yukle(admin_client, _xlsx(H, SATIRLAR), TEMEL, dry_run=True)["import_run_id"]
    assert _esle(admin_client, kuru, TEMEL).status_code == 409
    rid = _yukle(admin_client, _xlsx(H, SATIRLAR), TEMEL)["import_run_id"]
    r = _esle(admin_client, rid, {**TEMEL, "order_no": 3})             # anahtar sütunu değişemez
    assert r.status_code == 422 and r.json()["detail"]["alanlar"] == ["order_no"]
    # match_key=order_no iken talep no kimlik değildir: değişebilir
    assert _esle(admin_client, rid, {**TEMEL, "internal_req_no": 6}).status_code == 200
    assert _esle(admin_client, rid, {**TEMEL, "yok_alan": 1}).status_code == 422
    assert _esle(admin_client, rid, {**TEMEL, "quantity": -1}).status_code == 422
    os.remove(os.path.join(os.path.dirname(db_path), "yuklemeler", f"{rid}-siparis.xlsx"))
    assert _esle(admin_client, rid, TEMEL).status_code == 409


def test_yeniden_esleme_yalniz_yonetici(admin_client, db_path):
    rid = _yukle(admin_client, _xlsx(H, SATIRLAR), TEMEL)["import_run_id"]
    admin_client.post("/api/auth/users", json={"username": "izle_t11d", "password": "Gecici-1234",
                                               "role": "viewer"})
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as v:
        v.post("/api/auth/login", json={"username": "izle_t11d", "password": "Gecici-1234"})
        v.post("/api/auth/change-password", json={"old_password": "Gecici-1234", "new_password": "Izle-Sifre-2026"})
        assert v.get(f"/api/import/runs/{rid}").status_code == 403
        assert _esle(v, rid, TEMEL).status_code == 403
        assert _esle(v, rid, TEMEL, dry_run=False).status_code == 403


def test_pano_yuklemesi_metin_olarak_saklanir_ve_yeniden_eslenir(admin_client, db_path):
    metin = "Talep No\tFirma Kodu\tMalzeme\tMiktar\tBütçe Kodu\tNot\r\nQT-1\tZ01\tUydurma Kalem\t1.500\tBK-9\tacil\r\n"
    r = admin_client.post("/api/import/paste/apply", json={
        "metin": metin, "data_type": "requisitions", "ilk_satir_baslik": True, "binlik_nokta": True,
        "mapping": {"req_no": 0, "company_code": 1, "product_name": 2, "quantity": 3, "notes": 4}})
    assert r.status_code == 200, r.text
    rid = r.json()["import_run_id"]
    yol = os.path.join(os.path.dirname(db_path), "yuklemeler", f"{rid}-pano.txt")
    with open(yol, encoding="utf-8", newline="") as f:
        assert f.read() == metin
    c = _db(db_path)
    req = dict(c.execute("SELECT * FROM requisitions").fetchone())
    c.close()
    assert req["quantity"] == 1500 and req["notes"] == "BK-9" and json.loads(req["extra"]) == {"not": "acil"}
    s = _esle(admin_client, rid, {"req_no": 0, "company_code": 1, "product_name": 2, "quantity": 3, "notes": 5},
              dry_run=False)
    assert s.status_code == 200, s.text
    c = _db(db_path)
    req = dict(c.execute("SELECT * FROM requisitions").fetchone())
    c.close()
    assert req["quantity"] == 1500                                  # saklanan binlik kararı yeniden kullanılır
    # talep serbest alanı temizlenmez (T11E şüphede silme): "not" kalır, yanıtta söylenir
    assert req["notes"] == "acil" and json.loads(req["extra"]) == {"butce_kodu": "BK-9", "not": "acil"}
    assert _temizlenmedi(s.json()["yeniden_esleme"]) == {("requisitions", "alan:not"): 1}


# ─── Talep / Borç-Alacak serbest alanı ──────────────────────────────────────

def test_talep_ve_cari_serbest_alani_saklanir(admin_client, db_path):
    th = ["Talep No", "Firma Kodu", "Malzeme", "Miktar", "Masraf Yeri"]
    s = _yukle(admin_client, _xlsx(th, [["QT-7", "Z01", "Uydurma Kalem", 2, "MY-1"]]),
               {"req_no": 0, "company_code": 1, "product_name": 2, "quantity": 3}, data_type="requisitions",
               ad="talep.xlsx")
    assert s["free_fields_dropped"] == [] and {f["key"] for f in s["free_fields"]} == {"masraf_yeri"}
    ch = ["Cari Kod", "Firma Kodu", "Tedarikçi", "Bakiye", "Temsilci"]
    s2 = _yukle(admin_client, _xlsx(ch, [["C-1", "Z01", "Uydurma Tedarik C", 12.5, "Uydurma Kişi"]]),
                {"cari_code": 0, "company_code": 1, "supplier_name": 2, "balance": 3}, data_type="ledger",
                ad="cari.xlsx")
    assert s2["free_fields_dropped"] == [] and {f["key"] for f in s2["free_fields"]} == {"temsilci"}
    c = _db(db_path)
    assert json.loads(c.execute("SELECT extra FROM requisitions").fetchone()[0]) == {"masraf_yeri": "MY-1"}
    assert json.loads(c.execute("SELECT extra FROM ledger_balances").fetchone()[0]) == {"temsilci": "Uydurma Kişi"}
    reg = {r[0]: r[1] for r in c.execute("SELECT key, entity FROM field_registry")}
    c.close()
    assert reg == {"masraf_yeri": "requisitions", "temsilci": "ledger_balances"}
    # birleştirme: sütunu taşımayan sonraki yükleme mevcut serbest alanı SİLMEZ
    _yukle(admin_client, _xlsx(ch[:4], [["C-1", "Z01", "Uydurma Tedarik C", 13.0]]),
           {"cari_code": 0, "company_code": 1, "supplier_name": 2, "balance": 3}, data_type="ledger")
    c = _db(db_path)
    row = c.execute("SELECT balance, extra FROM ledger_balances").fetchone()
    c.close()
    assert row[0] == 13.0 and json.loads(row[1]) == {"temsilci": "Uydurma Kişi"}


# ─── Migration ───────────────────────────────────────────────────────────────

def test_migration_eski_semaya_sutun_ekler_veri_ayni_ikinci_acilis_noop(db_path):
    c = sqlite3.connect(db_path)
    c.executescript(database.SCHEMA)
    c.execute(database.IMPORT_RUNS_SQL)                              # T11D öncesi import_runs
    c.execute("INSERT INTO companies(id, code, name) VALUES(1, 'Z01', 'Uydurma Firma')")
    c.execute("INSERT INTO requisitions(req_no, company_id, quantity) VALUES('QT-1', 1, 2)")
    c.execute("INSERT INTO ledger_balances(cari_code, company_id, balance) VALUES('C-1', 1, 5)")
    c.execute("INSERT INTO purchase_orders(order_no, company_id) VALUES('QS-1', 1)")
    c.execute("INSERT INTO quotes(internal_req_no, company_id, price) VALUES('QT-1', 1, 3)")
    c.execute("INSERT INTO import_runs(kaynak_tur, data_type, satir) VALUES('excel', 'orders', 1)")
    c.commit()
    tablolar = ("import_runs", "requisitions", "ledger_balances", "purchase_orders", "quotes")
    eski_sutun = {t: [r[1] for r in c.execute(f"PRAGMA table_info({t})")] for t in tablolar}
    eski = {t: c.execute(f"SELECT * FROM {t}").fetchall() for t in tablolar}
    c.close()

    database.init_db()
    c = sqlite3.connect(db_path)
    beklenen = {"import_runs": ["esleme", "kaynak_dosya", "onceki_run_id"], "requisitions": ["extra", "import_run_id"],
                "ledger_balances": ["extra", "import_run_id"], "purchase_orders": ["extra", "import_run_id"],
                "quotes": ["extra", "import_run_id", "product_code", "supplier_vkn"]}   # Tur 13 §2
    # T13K (§6): kalıcı numara anahtarları göçte DOLDURULUR (anahtar_tamamla) — boş kalma beklentisi yalnız öncekilerde
    t13k = {"requisitions": ["req_key", "anahtar_cakisma"], "ledger_balances": ["cari_key", "anahtar_cakisma"],
            "purchase_orders": ["order_key", "anahtar_cakisma", "rfq_key", "internal_req_key"],
            "quotes": ["rfq_key", "internal_req_key"], "import_runs": []}
    for t in tablolar:
        cols = [r[1] for r in c.execute(f"PRAGMA table_info({t})")]
        t24a = ["order_date", "buyer"] if t == "purchase_orders" else []  # T24A Sipariş Tarihi + T31A Satınalmacı (boş, sona)
        t30a = ["exchange_rate"] if t == "quotes" else []                # T30A: teklif kuru (boş, sona)
        # veri girişi (2026-10-04): teklif ticari şartları (boş, EN SONA — _migrate'in son göçü)
        vg = ["yukleme_tipi", "odeme_kosulu", "teslim_gunu", "gecerlilik_tarihi"] if t == "quotes" else []
        # Tur 77 (goc_tesis): tesis sütunları boş eklenir, doldurma yok; sıra: T30A'dan sonra, veri girişi göçünden önce
        t77 = {"requisitions": ["tesis_id", "tesis_durumu", "tesis_kaynak"], "purchase_orders": ["tesis_id", "tesis_durumu"],
               "quotes": ["tesis_id", "tesis_kaynak"]}.get(t, [])
        # Tur 80-A (goc_t80a): yalnız import_runs, boş eklenir, doldurma yok; goc_tesis ile aynı anda, T11D sütunlarından sonra
        t80a = ["dokum_araliklari"] if t == "import_runs" else []
        assert cols == eski_sutun[t] + beklenen[t] + t13k[t] + t24a + t30a + t77 + t80a + vg
        for y in t77 + t80a + vg:
            assert c.execute(f"SELECT COUNT(*) FROM {t} WHERE {y} IS NOT NULL").fetchone()[0] == 0
        assert c.execute(f"SELECT {', '.join(eski_sutun[t])} FROM {t}").fetchall() == eski[t]
        for y in beklenen[t]:
            assert c.execute(f"SELECT COUNT(*) FROM {t} WHERE {y} IS NOT NULL").fetchone()[0] == 0
    assert c.execute("SELECT req_key, anahtar_cakisma FROM requisitions").fetchall() == [("QT-1", 0)]
    assert c.execute("SELECT cari_key FROM ledger_balances").fetchall() == [("C-1",)]
    assert c.execute("SELECT order_key, rfq_key, internal_req_key FROM purchase_orders").fetchall() == [("QS-1", None, None)]
    assert c.execute("SELECT rfq_key, internal_req_key FROM quotes").fetchall() == [(None, "QT-1")]
    ilk = sorted(r[0] or "" for r in c.execute("SELECT sql FROM sqlite_master"))
    veri = {t: c.execute(f"SELECT * FROM {t}").fetchall() for t in tablolar}
    c.close()
    database.init_db()
    c = sqlite3.connect(db_path)
    assert sorted(r[0] or "" for r in c.execute("SELECT sql FROM sqlite_master")) == ilk
    assert {t: c.execute(f"SELECT * FROM {t}").fetchall() for t in tablolar} == veri
    c.close()


# ─── T11E: yeniden eşlemede sessiz veri kaybı (denetim DENETIM-T11D B1–B5, Ş1, Ş3) ───────────────────────────

def _q(db_path, sql, *a):
    c = _db(db_path)
    try:
        return [dict(r) for r in c.execute(sql, a)]
    finally:
        c.close()


def _ex(s):
    return json.loads(s) if s else {}


TH = ["Talep No", "Firma", "Tedarikci", "Malzeme", "Fiyat", "Para", "Not", "Ek"]
TM = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "price": 4, "currency": 5,
      "notes": 6}
# aynı talep/firma/tedarikçi/ürün için iki teklif (ERP dökümlerinde aynı anahtarlı grup sık görülür)
TR = [["QT-1", "Z01", "Uydurma Ted A", "Uydurma Vida", 10.0, "TRY", "n1", "e1"],
      ["QT-1", "Z01", "Uydurma Ted A", "Uydurma Vida", 12.0, "TRY", "n2", "e2"]]


def _teklifler(db_path):
    return [(r["price"], r["notes"], _ex(r["extra"])) for r in _q(db_path, "SELECT * FROM quotes ORDER BY price, id")]


def test_p1_teklif_ayni_anahtarli_iki_satir_korunur(admin_client, db_path):
    """B1: fiyatsız anahtarla fetchone() iki dosya satırını da ilk DB satırına yazıyordu → [12; 12]."""
    rid = _yukle(admin_client, _xlsx(TH, TR), TM, data_type="quotes", mode="replace")["import_run_id"]
    assert _teklifler(db_path) == [(10.0, "n1", {"ek": "e1"}), (12.0, "n2", {"ek": "e2"})]
    once = _dokum(db_path)
    kuru = _esle(admin_client, rid, dict(TM, notes=7))
    assert kuru.status_code == 200, kuru.text
    assert _dokum(db_path) == once                                     # kuru: hiçbir şey yazılmaz
    y = kuru.json()["yeniden_esleme"]
    assert _fark(y)[("quotes", "notes")] == (2, 0, 0) and y["teklif_sayisi"] == {"once": 2, "sonra": 2}
    assert _fark(y)[("quotes", "alan:ek")] == (0, 2, 0) and _fark(y)[("quotes", "alan:not")] == (0, 0, 2)
    r = _esle(admin_client, rid, dict(TM, notes=7), dry_run=False)
    assert r.status_code == 200, r.text
    y = r.json()["yeniden_esleme"]
    assert _teklifler(db_path) == [(10.0, "e1", {"not": "n1"}), (12.0, "e2", {"not": "n2"})]
    assert {q["import_run_id"] for q in _q(db_path, "SELECT import_run_id FROM quotes")} == {r.json()["import_run_id"]}
    assert y["temizlenen"] == {"quotes": {"ek": 2}} and y["dokunulmayan_grup"] == 0 and y["uyusmayan_grup"] == 0
    # zincir: yeniden eşlemenin yeniden eşlemesi de iki satırı korur
    r2 = _esle(admin_client, r.json()["import_run_id"], TM, dry_run=False)
    assert r2.status_code == 200, r2.text
    assert _teklifler(db_path) == [(10.0, "n1", {"ek": "e1"}), (12.0, "n2", {"ek": "e2"})]


def test_teklif_sonraki_yuklemenin_tam_kopyasi_grubu_korur(admin_client, db_path):
    """M7: sonraki yükleme aynı teklifi tam kopya gönderince satırı sahiplenir → eski yüklemenin yeniden eşlemesi
    o GRUBA (aynı anahtarlı diğer satır dahil) dokunmaz ve sayar.
    T12A: birleştirme artık dosyadaki GRUBU DB'deki grubun yerine koyar — sonraki yüklemede grubun yalnız 12,0 satırı
    var → grup [12,0] olur ve bütünüyle sonraki yüklemenin (önce: 10,0 rid'de kalıyordu, grup karışık sahipliydi)."""
    rid = _yukle(admin_client, _xlsx(TH, TR), TM, data_type="quotes", mode="replace")["import_run_id"]
    sonraki = _yukle(admin_client, _xlsx(TH, TR[1:]), TM, data_type="quotes", ad="sonraki.xlsx")["import_run_id"]
    damga = {q["price"]: q["import_run_id"] for q in _q(db_path, "SELECT price, import_run_id FROM quotes")}
    assert damga == {12.0: sonraki}
    once = _teklifler(db_path)
    y = _esle(admin_client, rid, dict(TM, notes=7)).json()["yeniden_esleme"]
    assert y["dokunulmayan_grup"] == 1 and y["dokunulmayan_satir"] == 2 and y["dokunulmayan_kayit"] == 1
    # T11G Y2: eşleme değişti, veri değişmiyor → "değişiklik yok" DEĞİL; gerçek uygulama eşlemeyi geçmişe yazar
    assert y["dokunulmayan_yuklemeler"] == [sonraki] and y["degisiklik_yok"] is False
    assert y["yalniz_esleme_duzeltildi"] is True
    r = _esle(admin_client, rid, dict(TM, notes=7), dry_run=False)
    assert r.status_code == 200 and r.json()["yeniden_esleme"]["dokunulmayan_grup"] == 1, r.text
    assert _teklifler(db_path) == once


def test_teklif_birlestirmede_tek_satira_inen_grup_dokunulmaz(admin_client, db_path):
    """T12A öncesi birleştirmede aynı anahtarlı iki dosya satırı tek DB satırına iniyordu (eski DB'de bu tür kayıt
    kalmış olabilir): hangi satır hangisi kesin değil → grup yeniden yazılmaz (satır sayısı sessizce değişmez), sayılır.
    T12A birleştirmesi iki satırı da yazar; eski kodun bıraktığı tek satır burada 10,0 satırı silinerek taklit edilir."""
    rid = _yukle(admin_client, _xlsx(TH, TR), TM, data_type="quotes")["import_run_id"]
    assert [p for p, _n, _e in _teklifler(db_path)] == [10.0, 12.0]
    c = _db(db_path)
    c.execute("DELETE FROM quotes WHERE price=10.0")
    c.commit()
    c.close()
    once = _teklifler(db_path)
    assert [p for p, _n, _e in once] == [12.0]
    y = _esle(admin_client, rid, dict(TM, notes=7)).json()["yeniden_esleme"]
    assert y["uyusmayan_grup"] == 1 and y["uyusmayan_satir"] == 2 and y["degisiklik_yok"] is False
    assert y["yalniz_esleme_duzeltildi"] is True                     # T11G Y2
    r = _esle(admin_client, rid, dict(TM, notes=7), dry_run=False)
    assert r.status_code == 200 and r.json()["yeniden_esleme"]["uyusmayan_grup"] == 1, r.text
    assert _teklifler(db_path) == once


def test_teklif_baska_yuklemenin_serbest_alani_tasinir(admin_client, db_path):
    """M3 karşılığı (değer yalnız bu yüklemenin yazdığı kesinse temizlenir): X yüklemesinin teklife yazdığı serbest
    alanı, satırı sonradan güncelleyen A'nın yeniden eşlemesinde silinmez."""
    xh = ["Talep No", "Firma", "Tedarikci", "Malzeme", "Fiyat", "Para", "Kampanya"]
    _yukle(admin_client, _xlsx(xh, [["QT-1", "Z01", "Uydurma Ted A", "Uydurma Vida", 10.0, "TRY", "KMP-X"]]),
           {k: TM[k] for k in ("internal_req_no", "company_code", "supplier_name", "product_name", "price",
                               "currency")}, data_type="quotes", ad="x.xlsx")
    a = _yukle(admin_client, _xlsx(TH, [TR[1]]), TM, data_type="quotes", ad="a.xlsx")["import_run_id"]
    assert _teklifler(db_path) == [(12.0, "n2", {"ek": "e2", "kampanya": "KMP-X"})]
    r = _esle(admin_client, a, dict(TM, notes=7), dry_run=False)
    assert r.status_code == 200, r.text
    assert _teklifler(db_path) == [(12.0, "e2", {"not": "n2", "kampanya": "KMP-X"})]


def test_p2_baslik_serbest_alani_baska_yuklemenin_degeri_korunur(admin_client, db_path):
    """B2: eski değer kümesi dosya genelindeydi; N'in hiç yazmadığı (M'in) departmanı siliniyordu."""
    h = ["Siparis No", "Firma Kodu", "Tedarikci", "Malzeme", "Miktar", "Tutar", "Departman"]
    m = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "quantity": 4,
         "amount_excl_tax": 5, "departman": 6}
    _yukle(admin_client, _xlsx(h, [["P-1", "Z01", "A", "Vida", 1, 10.0, "Bakim"]]), m, ad="m.xlsx")
    n = _yukle(admin_client, _xlsx(h, [["P-1", "Z01", "A", "Vida", 1, 10.0, None],
                                       ["P-2", "Z01", "A", "Pul", 1, 5.0, "Bakim"]]), m, ad="n.xlsx")
    m2 = {k: v for k, v in m.items() if k != "departman"}
    kuru = _esle(admin_client, n["import_run_id"], m2).json()["yeniden_esleme"]
    assert ("purchase_orders", "alan:departman") not in _fark(kuru)
    assert _temizlenmedi(kuru) == {("purchase_orders", "alan:departman"): 2}
    r = _esle(admin_client, n["import_run_id"], m2, dry_run=False)
    assert r.status_code == 200, r.text
    assert _po(db_path, "P-1")["extra"].get("departman") == "Bakim"
    assert _po(db_path, "P-2")["extra"].get("departman") == "Bakim"     # temizlenmedi — elle düzeltilir


def test_p3_urun_alani_sonraki_yuklemenin_degeri_korunur(admin_client, db_path):
    """B3: A ve sonraki B aynı ürüne marka=ACME yazar; A marka'sız yeniden eşlenince ürünün markası siliniyordu."""
    h = ["Siparis No", "Firma Kodu", "Tedarikci", "Malzeme", "Miktar", "Tutar", "Marka"]
    m = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "quantity": 4,
         "amount_excl_tax": 5, "marka": 6}
    a = _yukle(admin_client, _xlsx(h, [["P-1", "Z01", "A", "Vida", 1, 10.0, "ACME"]]), m, ad="a.xlsx")
    _yukle(admin_client, _xlsx(h, [["P-9", "Z01", "A", "Vida", 1, 10.0, "ACME"]]), m, ad="b.xlsx")
    r = _esle(admin_client, a["import_run_id"], {k: v for k, v in m.items() if k != "marka"}, dry_run=False)
    assert r.status_code == 200, r.text
    assert _ex(_q(db_path, "SELECT extra FROM products WHERE name='Vida'")[0]["extra"]).get("marka") == "ACME"
    assert _temizlenmedi(r.json()["yeniden_esleme"]) == {("products", "alan:marka"): 1}


def test_soy_zinciri_onceki_yeniden_eslemenin_damgali_satiri_yazilir(admin_client, db_path):
    """M8: A → A' yeniden eşlemesinde yazılamamış (A damgası kalmış) satır, A' yeniden eşlenince zincirin
    parçasıdır: yazılır, 'dokunulmayan' sayılmaz."""
    h = H + ["Odeme"]
    satirlar = [r + ["30 gun"] for r in SATIRLAR]
    rid = _yukle(admin_client, _xlsx(h, satirlar), TEMEL)["import_run_id"]
    a2 = _esle(admin_client, rid, {**TEMEL, "proje": 6}, dry_run=False).json()["import_run_id"]
    c = _db(db_path)
    c.execute("UPDATE purchase_orders SET import_run_id=? WHERE order_no='QS-3'", (rid,))   # A' bu satırı yazamamış
    c.commit()
    c.close()
    r = _esle(admin_client, a2, {**TEMEL, "proje": 6, "payment_terms": 8}, dry_run=False)
    assert r.status_code == 200, r.text
    y = r.json()["yeniden_esleme"]
    assert y["dokunulmayan_satir"] == 0 and y["sahip_zincir"] == sorted([rid, a2])
    assert _po(db_path, "QS-3")["payment_terms"] == "30 gun"
    assert _po(db_path, "QS-3")["import_run_id"] == r.json()["import_run_id"]


CH = ["Cari", "Firma", "Tedarikci", "Bakiye", "Borc"]
CM = {"cari_code": 0, "company_code": 1, "supplier_name": 2, "balance_tl": 3, "debt_tl": 4}


def _cari_bakiye(c, sid):
    j = c.get(f"/api/icgoru/tedarikci/{sid}")
    assert j.status_code == 200, j.text
    return next(i for i in j.json()["items"] if i["key"] == "cari_bakiye")


def test_p5_kaldirilan_borc_null_olur_ekran_0_demez(admin_client, db_path):
    """B4: kaldırılan borç sütunu 0 yazılıyordu (ekranda '0 TL'); artık NULL = veri yok, kuru fark 'boşalacak'."""
    a = _yukle(admin_client, _xlsx(CH, [["C-1", "Z01", "Uydurma Ted A", 500.0, 1234.0]]), CM, data_type="ledger")
    m2 = {k: v for k, v in CM.items() if k != "debt_tl"}
    kuru = _esle(admin_client, a["import_run_id"], m2).json()["yeniden_esleme"]
    assert _fark(kuru)[("ledger_balances", "debt_tl")] == (0, 1, 0)
    assert _esle(admin_client, a["import_run_id"], m2, dry_run=False).status_code == 200
    row = _q(db_path, "SELECT debt_tl, credit_tl, balance_tl, supplier_id FROM ledger_balances")[0]
    assert row["debt_tl"] is None and row["credit_tl"] is None and row["balance_tl"] == 500.0
    bal = admin_client.get(f"/api/suppliers/{row['supplier_id']}").json()["balance"]
    assert bal["debt_tl"] is None and bal["credit_tl"] is None and bal["balance_tl"] == 500.0
    assert _cari_bakiye(admin_client, row["supplier_id"])["value"] == 500.0


def test_eslenmemis_cari_bakiyesi_null_ekranlar_veri_yok_der(admin_client, db_path):
    """Normal içe aktarmada da eşlenmemiş sayısal cari alanı NULL; tedarikçi ekranı ve içgörü '0 TL' yazmaz."""
    _yukle(admin_client, _xlsx(CH, [["C-1", "Z01", "Uydurma Ted A", None, 1234.0]]),
           {k: v for k, v in CM.items() if k != "balance_tl"}, data_type="ledger")
    row = _q(db_path, "SELECT * FROM ledger_balances")[0]
    assert row["balance_tl"] is None and row["balance"] is None and row["debt"] is None and row["debt_tl"] == 1234.0
    bal = admin_client.get(f"/api/suppliers/{row['supplier_id']}").json()["balance"]
    assert bal["balance_tl"] is None and bal["debt_tl"] == 1234.0
    liste = admin_client.get("/api/suppliers/?page=1&page_size=50").json()["data"]
    assert next(s for s in liste if s["id"] == row["supplier_id"])["current_balance_tl"] is None
    kb = _cari_bakiye(admin_client, row["supplier_id"])
    assert kb["status"] == "hesaplanamaz" and kb["value"] is None and "0 TL" not in json.dumps(kb, ensure_ascii=False)


def test_eszamanli_iki_yeniden_esleme_ikincisi_409(admin_client, db_path, monkeypatch):
    """Ş1: hazırlık kilidin dışındaydı — iki eşzamanlı yeniden eşlemenin ikisi de kontrolden geçip aynı kayda iki
    halef bağlıyordu. Şimdi ikincisi sırasını bekler ve 409 alır."""
    import threading
    import time
    from app.services import backup as backup_svc
    rid = _yukle(admin_client, _xlsx(H, SATIRLAR), YANLIS)["import_run_id"]
    gercek_yedek, gercek_hazirla = backup_svc.create_backup, ye.hazirla
    ikinci_hazirladi = threading.Event()
    sayac = {"hazirla": 0, "yedek": 0}

    def hazirla(*a, **k):
        sayac["hazirla"] += 1
        if sayac["hazirla"] >= 2:
            ikinci_hazirladi.set()
        return gercek_hazirla(*a, **k)

    def yedek(*a, **k):
        sayac["yedek"] += 1
        if sayac["yedek"] == 1:
            ikinci_hazirladi.wait(2.0)      # ilk istek yazmadan önce bekler; düzeltmesiz ikincisi bu arada geçerdi
        return gercek_yedek(*a, **k)

    monkeypatch.setattr(ye, "hazirla", hazirla)
    monkeypatch.setattr(backup_svc, "create_backup", yedek)
    kodlar = []

    def calis():
        r = _esle(admin_client, rid, DOGRU, dry_run=False)
        kodlar.append((r.status_code, r.text))

    t1 = threading.Thread(target=calis)
    t1.start()
    bas = time.monotonic()
    while sayac["hazirla"] < 1 and time.monotonic() - bas < 5:
        time.sleep(0.01)
    t2 = threading.Thread(target=calis)
    t2.start()
    t1.join(20)
    t2.join(20)
    assert sorted(k for k, _t in kodlar) == [200, 409], kodlar
    # ikincisi HAZIRLIKTA reddedilir (kilit): "zaten yeniden eşlendi" — yazma aşamasına hiç girmez
    assert "zaten yeniden eşlendi" in next(t for k, t in kodlar if k == 409), kodlar
    assert _q(db_path, "SELECT COUNT(*) n FROM import_runs WHERE onceki_run_id=? AND dry_run=0", rid)[0]["n"] == 1


def test_budama_hatasi_yanit_db_ile_tutarli(admin_client, db_path, monkeypatch):
    """Ş3: budama düşünce DB'de kaynak_dosya dolu kalıyor ama yanıt None + hata diyordu."""
    def patla(*a, **k):
        raise OSError(13, "uydurma erişim hatası")
    monkeypatch.setattr(ye, "budama", patla)
    r = _yukle(admin_client, _xlsx(H, SATIRLAR), TEMEL)
    rid = r["import_run_id"]
    db = _q(db_path, "SELECT kaynak_dosya FROM import_runs WHERE id=?", rid)[0]["kaynak_dosya"]
    assert r["kaynak_dosya"] == db == f"{rid}-siparis.xlsx"
    assert "kaynak_dosya_hatasi" not in r and "budanamadı" in r["kaynak_dosya_budama_hatasi"]
    assert admin_client.get(f"/api/import/runs/{rid}").json()["yeniden_eslenebilir"]


# ─── T11E ek madde (Mesaj 11b ekranı): fark ayrıntısı · temizlenmedi · dokunulmayan yükleme · 422 · sıfır fark ────

def _fark_satiri(y, tablo, alan):
    return next(f for f in y["fark"] if f["tablo"] == tablo and f["alan"] == alan)


def test_kuru_fark_ekran_ayrintisi_ornek_satirlar_ve_toplamlar(admin_client, db_path):
    rid = _yukle(admin_client, _xlsx(H, SATIRLAR), YANLIS)["import_run_id"]
    y = _esle(admin_client, rid, DOGRU).json()["yeniden_esleme"]
    # (a) alan başına eşleme önce → sonra (kaynak başlık adı) + en çok 3 örnek satır, doğru önce/sonra değerleri
    p = _fark_satiri(y, "order_items", "alan:proje")
    assert (p["once_sutun"], p["sonra_sutun"], p["degisecek"], p["duzey"], p["para"]) == \
        ("Depo Yeri", "Proje", 4, "sipariş kalemi", False)
    assert p["ornekler"] == [
        {"anahtar": {"siparis_no": "QS-1", "kalem_sira": 1}, "once": "RAF-1", "sonra": "PRJ-ALFA"},
        {"anahtar": {"siparis_no": "QS-1", "kalem_sira": 2}, "once": "RAF-2", "sonra": "PRJ-ALFA"},
        {"anahtar": {"siparis_no": "QS-2", "kalem_sira": 1}, "once": "RAF-3", "sonra": "PRJ-BETA"}]
    o = _fark_satiri(y, "purchase_orders", "payment_terms")
    assert (o["once_sutun"], o["sonra_sutun"], o["bosalacak"]) == ("Depo Yeri", None, 3)
    # T24A: çok kalemli siparişte başlık alanı İLK dolu kalemden (önce son kalem RAF-2 kalıyordu)
    assert o["ornekler"][0] == {"anahtar": {"siparis_no": "QS-1"}, "once": "RAF-1", "sonra": None}
    # (b) temizlenmedi: düzey + bu yüklemede yazıldığı kaynak sütun + kayıt sayısı; toplamlara GİRMEZ
    t = {(x["tablo"], x["alan"]): x for x in y["temizlenmedi"]}
    assert (t[("purchase_orders", "alan:departman")]["duzey"], t[("purchase_orders", "alan:departman")]["kaynak_sutun"],
            t[("purchase_orders", "alan:departman")]["kayit"]) == ("sipariş başlığı", "Depo Yeri", 3)
    assert (t[("products", "alan:marka")]["duzey"], t[("products", "alan:marka")]["kayit"]) == ("ürün", 3)
    assert {k: sum(f[k] for f in y["fark"]) for k in ("degisecek", "bosalacak", "dolacak")} == y["toplam"]
    assert not any(f["alan"] in ("alan:departman", "alan:marka") for f in y["fark"])
    assert y["toplam"] == {"degisecek": 4, "bosalacak": 3 + 4, "dolacak": 4}     # payment_terms + proje_2 / depo_yeri
    assert y["degisiklik_yok"] is False


def test_kuru_fark_para_alani_isaretli(admin_client, db_path):
    a = _yukle(admin_client, _xlsx(CH, [["C-1", "Z01", "Uydurma Ted A", 500.0, 1234.0]]), CM, data_type="ledger")
    y = _esle(admin_client, a["import_run_id"], {k: v for k, v in CM.items() if k != "debt_tl"}).json()["yeniden_esleme"]
    d = _fark_satiri(y, "ledger_balances", "debt_tl")
    assert (d["para"], d["once_sutun"], d["sonra_sutun"], d["duzey"]) == (True, "Borc", None, "cari")
    assert d["ornekler"] == [{"anahtar": {"cari_kodu": "C-1"}, "once": 1234.0, "sonra": None}]


def test_dokunulmayan_satiri_degistiren_yukleme_numarasi(admin_client, db_path):
    rid = _yukle(admin_client, _xlsx(H, SATIRLAR), YANLIS)["import_run_id"]
    sonraki = _yukle(admin_client, _xlsx(H, [["QS-2", "Z01", "Uydurma Tedarik B", "Uydurma Pul", 9, 99.0,
                                              "PRJ-SON", "RAF-SON"]]), YANLIS, ad="duzeltme.xlsx")["import_run_id"]
    y = _esle(admin_client, rid, DOGRU).json()["yeniden_esleme"]
    assert y["dokunulmayan_satir"] == 1 and y["dokunulmayan_yuklemeler"] == [sonraki]


def test_anahtar_degisikligi_422_hangi_alan_hangi_sutun(admin_client, db_path):
    from app.services.importer import DATA_TYPES
    rid = _yukle(admin_client, _xlsx(H, SATIRLAR), TEMEL)["import_run_id"]
    r = _esle(admin_client, rid, {**TEMEL, "order_no": 3})
    assert r.status_code == 422
    d = r.json()["detail"]
    etiket = DATA_TYPES["orders"]["fields"]["order_no"]["label"]
    assert d["alanlar"] == ["order_no"] and etiket in d["mesaj"]
    assert d["degisen"] == [{"alan": "order_no", "etiket": etiket, "once_sutun": "Sipariş No", "sonra_sutun": "Malzeme"}]


def test_sifir_fark_bayragi_ve_gercek_uygulama_reddi(admin_client, db_path):
    rid = _yukle(admin_client, _xlsx(H, SATIRLAR), DOGRU)["import_run_id"]
    kuru = _esle(admin_client, rid, DOGRU)
    assert kuru.status_code == 200
    y = kuru.json()["yeniden_esleme"]
    assert y["degisiklik_yok"] is True and y["fark"] == [] and y["toplam"] == {"degisecek": 0, "bosalacak": 0,
                                                                                  "dolacak": 0}
    once, n0 = _dokum(db_path), _q(db_path, "SELECT COUNT(*) n FROM import_runs")[0]["n"]
    r = _esle(admin_client, rid, DOGRU, dry_run=False)
    assert r.status_code == 409 and r.json()["detail"]["degisiklik_yok"] is True
    assert _dokum(db_path) == once
    assert _q(db_path, "SELECT COUNT(*) n FROM import_runs")[0]["n"] == n0          # geçmişe satır eklenmez
    assert admin_client.get(f"/api/import/runs/{rid}").json()["yeniden_eslenebilir"]
