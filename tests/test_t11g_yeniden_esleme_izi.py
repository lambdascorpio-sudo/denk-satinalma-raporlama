"""Tur 11 T11G — yeniden eşlemede "temizlenmedi" izi kalıcı (Y1) · yalnız eşleme düzeltmesi uygulanır (Y2).
Senaryolar DENETIM-T11E test_r2/test_r3'ten. Tüm veri UYDURMADIR."""
import io
import json
import sqlite3

import openpyxl

H = ["Siparis", "Firma", "Ted", "Urun", "Miktar", "Tutar", "Dept", "Proje"]
DOGRU = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "quantity": 4,
         "amount_excl_tax": 5}
YANLIS = dict(DOGRU, departman=7)          # departman yanlışlıkla "Proje" sütununa
SATIRLAR = [["S-1", "Z01", "Uydurma A", "Uydurma Vida", 1, 10.0, "Bakim", "PRJ-1"],
            ["S-2", "Z01", "Uydurma A", "Uydurma Pul", 1, 5.0, "Uretim", "PRJ-2"],
            ["S-3", "Z01", "Uydurma A", "Uydurma Somun", 1, 5.0, "Uretim", "PRJ-3"]]


def _xlsx(rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(H)
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _yukle(c, rows, mapping, store_unmapped=True):
    r = c.post("/api/import/apply", files={"file": ("d.xlsx", _xlsx(rows), "application/octet-stream")},
               data={"mapping_json": json.dumps(mapping), "data_type": "orders", "dry_run": "false",
                     "mode": "merge", "store_unmapped": "true" if store_unmapped else "false"})
    assert r.status_code == 200, r.text
    return r.json()["import_run_id"]


def _esle(c, rid, mapping, dry=True):
    return c.post(f"/api/import/runs/{rid}/yeniden-esle", json={"mapping": mapping, "dry_run": dry})


def _q(p, sql, *a):
    k = sqlite3.connect(p)
    k.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in k.execute(sql, a)]
    finally:
        k.close()


def _dept(p, no):
    return json.loads(_q(p, "SELECT extra FROM purchase_orders WHERE order_no=?", no)[0]["extra"] or "{}").get(
        "departman")


def _yedek_sayaci(monkeypatch):
    from app.services import backup as backup_svc
    gercek = backup_svc.create_backup
    sayac = {"n": 0}

    def yedek(*a, **k):
        sayac["n"] += 1
        return gercek(*a, **k)
    monkeypatch.setattr(backup_svc, "create_backup", yedek)
    return sayac


def _departman(liste):
    return [t for t in liste if t["alan"] == "alan:departman" and t["tablo"] == "purchase_orders"]


def test_y2_yalniz_yanlis_alani_kaldirmak_uygulanir_esleme_gecmise_yazilir(admin_client, db_path, monkeypatch):
    """r3: store_unmapped=false, departman→Proje yanlış; departmansız eşleme veri değiştirmez ama eşlemeyi düzeltir."""
    rid = _yukle(admin_client, SATIRLAR[:1], YANLIS, store_unmapped=False)
    kuru = _esle(admin_client, rid, DOGRU).json()["yeniden_esleme"]
    assert kuru["toplam"] == {"degisecek": 0, "bosalacak": 0, "dolacak": 0}
    assert kuru["degisiklik_yok"] is False and kuru["yalniz_esleme_duzeltildi"] is True
    assert _departman(kuru["temizlenmedi"])[0]["kayit"] == 1
    sayac = _yedek_sayaci(monkeypatch)
    g = _esle(admin_client, rid, DOGRU, dry=False)
    assert g.status_code == 200, g.text
    y = g.json()
    assert y["yeniden_esleme"]["yalniz_esleme_duzeltildi"] is True and sayac["n"] == 1 and y["backup"]
    halef = y["import_run_id"]
    kayit = _q(db_path, "SELECT esleme, onceki_run_id FROM import_runs WHERE id=?", halef)[0]
    assert kayit["onceki_run_id"] == rid and json.loads(kayit["esleme"])["mapping"] == DOGRU
    assert _dept(db_path, "S-1") == "PRJ-1"                       # temizlenmez — izi kalıcı
    det = admin_client.get(f"/api/import/runs/{halef}").json()
    assert det["elle_duzeltilecek"] == 1 and _departman(det["temizlenmedi"])[0]["kaynak_sutun"] == "Proje"


def test_y2_esleme_ayni_fark_yok_409_ve_yedek_alinmaz(admin_client, db_path, monkeypatch):
    rid = _yukle(admin_client, SATIRLAR, DOGRU)
    n0 = _q(db_path, "SELECT COUNT(*) n FROM import_runs")[0]["n"]
    sayac = _yedek_sayaci(monkeypatch)
    r = _esle(admin_client, rid, DOGRU, dry=False)
    assert r.status_code == 409 and r.json()["detail"]["degisiklik_yok"] is True, r.text
    assert sayac["n"] == 0                                           # önce kontrol, sonra yedek
    assert _q(db_path, "SELECT COUNT(*) n FROM import_runs")[0]["n"] == n0
    kuru = _esle(admin_client, rid, DOGRU).json()["yeniden_esleme"]
    assert kuru["degisiklik_yok"] is True and kuru["yalniz_esleme_duzeltildi"] is False


def test_y1_temizlenmedi_kalici_liste_ucunda_ve_halefte(admin_client, db_path):
    """r2: yanlış departman (PRJ-x) doğru eşlemeyle kalır → halef kaydında, liste ucunda ve halefin kuru yeniden
    eşlemesinde hâlâ görünür; elle düzeltilen kayıt listeden düşer."""
    rid = _yukle(admin_client, SATIRLAR, YANLIS)
    g = _esle(admin_client, rid, DOGRU, dry=False)
    assert g.status_code == 200, g.text
    halef = g.json()["import_run_id"]
    assert [_dept(db_path, n) for n in ("S-1", "S-2", "S-3")] == ["PRJ-1", "PRJ-2", "PRJ-3"]
    det = admin_client.get(f"/api/import/runs/{halef}").json()
    assert det["elle_duzeltilecek"] == 3 and _departman(det["temizlenmedi"])[0]["kayit"] == 3
    assert "degerler" not in json.dumps(det["temizlenmedi"])
    liste = admin_client.get("/api/import/runs").json()["kayitlar"]
    assert next(k for k in liste if k["id"] == halef)["elle_duzeltilecek"] == 3
    assert next(k for k in liste if k["id"] == rid)["elle_duzeltilecek"] == 0
    # halefin kuru yeniden eşlemesi (aynı eşleme): zincirdeki kalan değerler yeniden listelenir
    k2 = _esle(admin_client, halef, DOGRU).json()["yeniden_esleme"]
    assert _departman(k2["temizlenmedi"])[0]["kayit"] == 3
    # biri elle düzeltildi → düşer (değer artık o yüklemenin yazdığı değer değil)
    k = sqlite3.connect(db_path)
    try:
        k.execute("UPDATE purchase_orders SET extra=json_set(extra, '$.departman', 'Bakim') WHERE order_no='S-1'")
        k.commit()
    finally:
        k.close()
    assert admin_client.get(f"/api/import/runs/{halef}").json()["elle_duzeltilecek"] == 2
    assert _departman(_esle(admin_client, halef, DOGRU).json()["yeniden_esleme"]["temizlenmedi"])[0]["kayit"] == 2
    # halef departmanı doğru sütundan doldurursa zincir izi kapanır (değerler değişti)
    k3 = _esle(admin_client, halef, dict(DOGRU, departman=6)).json()["yeniden_esleme"]
    assert _departman(k3["temizlenmedi"]) == []
    assert next(f for f in k3["fark"] if f["alan"] == "alan:departman")["degisecek"] == 2


def test_y1_halefin_halefi_izi_tasir(admin_client, db_path):
    """Zincir: halefin gerçek yeniden eşlemesi de önceki kaydın kalan değerlerini kendi kaydına yazar."""
    rid = _yukle(admin_client, SATIRLAR, YANLIS)
    h1 = _esle(admin_client, rid, DOGRU, dry=False).json()["import_run_id"]
    g = _esle(admin_client, h1, dict(DOGRU, proje=6), dry=False)
    assert g.status_code == 200, g.text
    h2 = g.json()["import_run_id"]
    assert _departman(g.json()["yeniden_esleme"]["temizlenmedi"])[0]["kayit"] == 3
    assert admin_client.get(f"/api/import/runs/{h2}").json()["elle_duzeltilecek"] == 3


# ─── KAPI eki: tedarikçi düzeyi alanlar farkta / temizlenmedi'de ─────────────
H_T = H + ["VKN", "Kod1", "Kod2"]
SATIRLAR_T = [r + ["9876543209", "K1", "K2"] for r in SATIRLAR]


def _yukle_t(c, mapping):
    r = c.post("/api/import/apply", files={"file": ("t.xlsx", _xlsx_h(H_T, SATIRLAR_T), "application/octet-stream")},
               data={"mapping_json": json.dumps(mapping), "data_type": "orders", "dry_run": "false",
                     "mode": "merge"})
    assert r.status_code == 200, r.text
    return r.json()["import_run_id"]


def _xlsx_h(h, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(h)
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _ted(p):
    return _q(p, "SELECT vkn, supplier_code FROM suppliers WHERE name='Uydurma A'")[0]


def test_tedarikci_alani_doldurma_degistirme_farkta_kaldirma_temizlenmez(admin_client, db_path):
    rid = _yukle_t(admin_client, dict(DOGRU, supplier_code=9))
    assert _ted(db_path) == {"vkn": None, "supplier_code": "K1"}
    yeni = dict(DOGRU, supplier_code=10, supplier_vkn=8)
    kuru = _esle(admin_client, rid, yeni).json()["yeniden_esleme"]
    f = {x["alan"]: x for x in kuru["fark"] if x["tablo"] == "suppliers"}
    assert f["vkn"]["dolacak"] == 1 and f["vkn"]["duzey"] == "tedarikçi" and f["vkn"]["sonra_sutun"] == "VKN"
    assert f["supplier_code"]["degisecek"] == 1 and f["supplier_code"]["once_sutun"] == "Kod1"
    assert f["vkn"]["ornekler"][0] == {"anahtar": {"tedarikci": "Uydurma A"}, "once": None, "sonra": "9876543209"}
    assert kuru["toplam"]["dolacak"] >= 1 and kuru["degisiklik_yok"] is False
    assert _ted(db_path) == {"vkn": None, "supplier_code": "K1"}                  # kuru: yazılmadı
    g = _esle(admin_client, rid, yeni, dry=False)
    assert g.status_code == 200, g.text
    assert _ted(db_path) == {"vkn": "9876543209", "supplier_code": "K2"}
    halef = g.json()["import_run_id"]
    # VKN eşlemeden kaldırılır → temizlenmez, "tedarikçi" düzeyinde söylenir; halef kaydında kalıcı
    k2 = _esle(admin_client, halef, dict(DOGRU, supplier_code=10)).json()["yeniden_esleme"]
    t = [x for x in k2["temizlenmedi"] if x["tablo"] == "suppliers"]
    assert t == [{"tablo": "suppliers", "duzey": "tedarikçi", "alan": "vkn", "kaynak_sutun": "VKN", "kayit": 1,
                  "not": t[0]["not"]}]
    assert not [x for x in k2["fark"] if x["tablo"] == "suppliers"]
    g2 = _esle(admin_client, halef, dict(DOGRU, supplier_code=10), dry=False)
    assert g2.status_code == 200, g2.text          # VKN sütunu serbest alana (kalem) düşer — tedarikçi VKN'si kalır
    assert _ted(db_path)["vkn"] == "9876543209"
    assert admin_client.get(f"/api/import/runs/{g2.json()['import_run_id']}").json()["elle_duzeltilecek"] == 1


# ─── KAPI eki: GET /api/import/runs süzgeçleri ─────────────────────────────
def test_runs_suzgec_tur_kullanici_tarih(admin_client, db_path):
    _yukle(admin_client, SATIRLAR[:1], DOGRU)
    r = admin_client.post("/api/import/apply", files={"file": ("d.xlsx", _xlsx(SATIRLAR[1:2]),
                                                               "application/octet-stream")},
                          data={"mapping_json": json.dumps(DOGRU), "data_type": "orders_sd", "dry_run": "false",
                                "mode": "merge"})
    assert r.status_code == 200, r.text
    hepsi = admin_client.get("/api/import/runs").json()
    assert hepsi["toplam"] == 2
    # T16B: eski `orders_sd` istemcisinin yüklemesi de tek sipariş türüne (orders) kaydedilir
    sa = admin_client.get("/api/import/runs", params={"tur": "orders"}).json()
    assert sa["toplam"] == 2 and [k["data_type"] for k in sa["kayitlar"]] == ["orders", "orders"]
    assert sa["suzgec"]["tur"] == "orders"
    kul = hepsi["kayitlar"][0]["kullanici"]
    assert admin_client.get("/api/import/runs", params={"kullanici": kul}).json()["toplam"] == 2
    assert admin_client.get("/api/import/runs", params={"kullanici": "yok-boyle-biri"}).json()["toplam"] == 0
    gun = hepsi["kayitlar"][0]["ts"][:10]
    assert admin_client.get("/api/import/runs", params={"baslangic": gun, "bitis": gun}).json()["toplam"] == 2
    assert admin_client.get("/api/import/runs", params={"baslangic": "2000-01-01",
                                                          "bitis": "2000-01-02"}).json()["toplam"] == 0
    assert admin_client.get("/api/import/runs", params={"bitis": "2000-01-02"}).json()["toplam"] == 0
    s = admin_client.get("/api/import/runs", params={"tur": "orders_sd", "adet": 1, "sayfa": 1}).json()
    assert s["toplam"] == 2 and len(s["kayitlar"]) == 1            # eski ad güncel ada düşer
    assert admin_client.get("/api/import/runs", params={"baslangic": "01.01.2026"}).status_code == 422
