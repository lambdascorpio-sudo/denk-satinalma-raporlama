"""Tur 18C — toplu içe aktarma (yükleme paketi). Uydurma fixture; gerçek firma/ürün adı YOK.

Paket = N kaynak (dosya × sayfa). Canias düzeni: TEK dosyada üç sayfa (siparişler / teklifler / talepler) + boş özet
sayfası. Sözleşme: tür tanıma · sıra sipariş → talep → teklif → cari · belirsiz tür / eksik zorunlu alan onay bekler ·
her kaynak ayrı yükleme kaydı (tek tek geri alınır) · ara hata → sonrakiler durur, yanıt söyler · kaldırma belirteci
düşürür · yalnız yönetici, paket sahibine bağlı · tek dosya akışı değişmedi.
"""
import csv
import io
import json
import sqlite3

import openpyxl
import pytest

H_SIP = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Malzeme Kodu", "Onay Tarihi", "Miktar",
         "Birim Fiyat", "Tutar", "Para Birimi"]
H_TEK = ["Dahili Sipariş No", "RFQ / Teklif İsteği No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Fiyat",
         "Miktar", "Para Birimi", "Teklif Tarihi"]
H_TAL = ["Talep No", "Firma Kodu", "Malzeme Adı", "Malzeme Kodu", "Miktar", "Birim", "Tarih", "Oluşturan", "Departman"]
H_CARI = ["Firma Kodu", "Cari Kod", "Cari Adı", "Borç", "Alacak", "Bakiye", "Para Birimi"]

N_SIP = 12


def _sip(n=N_SIP, onek="UYD-S"):
    return [[f"{onek}-{i}", "01", f"Uyd Tedarik {i % 3} Ltd. Şti.", f"Uyd Parça {i}", f"UP-{i:03d}", "05.01.2026",
             i + 1, 10.0, 10.0 * (i + 1), "TRY"] for i in range(n)]


def _tek(n=9):
    return [[f"UYD-S-{i}", f"RFQ-{i // 3}", "01", f"Uyd Tedarik {i % 3} Ltd. Şti.", f"Uyd Parça {i}",
             round(9.5 + i % 3, 2), i + 1, "TRY", "03.01.2026"] for i in range(n)]


def _tal(n=8):
    return [[f"UYD-T-{i // 2}", "01", f"Uyd Parça {i}", f"UP-{i:03d}", i + 2, "Adet", "02.01.2026",
             f"uyd.kisi{i % 2}", "Uyd Bakım"] for i in range(n)]


def _cari(n=5):
    return [["01", f"C-{i:03d}", f"Uyd Tedarik {i} Ltd. Şti.", 100.0 * i, 40.0 * i, 60.0 * i, "TRY"] for i in range(n)]


def _kitap(sayfalar):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for ad, satirlar in sayfalar:
        ws = wb.create_sheet(ad)
        for r in satirlar:
            ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _canias():
    """Canias raporu düzeninde uydurma: tek dosya, 3 veri sayfası (sıra dosyada sipariş/teklif/talep) + boş özet."""
    return _kitap([("Siparişler", [H_SIP] + _sip()), ("Teklifler", [H_TEK] + _tek()),
                   ("Talepler", [H_TAL] + _tal()), ("Özet", [])])


def _csv(rows):
    s = io.StringIO()
    csv.writer(s).writerows(rows)
    return s.getvalue().encode("utf-8-sig")


XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _paket(c, *dosyalar):
    r = c.post("/api/import/paket", files=[("files", (ad, veri, XLSX if ad.endswith(".xlsx") else "text/csv"))
                                           for ad, veri in dosyalar])
    assert r.status_code == 200, r.text[:500]
    return r.json()


def _k(pj, dosya, sayfa=None):
    return next(k for k in pj["kaynaklar"] if k["dosya"] == dosya and k["sayfa"] == sayfa)


def _onayli(pj, *kaynaklar, **ek):
    """Kullanıcı önerilen türü + eşlemeyi onaylar (arayüzün göndereceği)."""
    out = []
    for kid in kaynaklar:
        k = next(x for x in pj["kaynaklar"] if x["kaynak"] == kid)
        out.append({"kaynak": kid, "veri_turu": k["esleme"]["veri_turu"], "mapping": k["esleme"]["mapping"],
                    "gerekce": "uydurma test", **ek})
    return out


def _uygula(c, pj, kaynaklar, dry_run=False, durum=200):
    r = c.post(f"/api/import/paket/{pj['paket']}/uygula", json={"kaynaklar": kaynaklar, "dry_run": dry_run})
    assert r.status_code == durum, r.text[:600]
    return r.json()


def _say(db_path, sql):
    c = sqlite3.connect(db_path)
    try:
        return c.execute(sql).fetchone()[0]
    finally:
        c.close()


def _runs(db_path):
    return _say(db_path, "SELECT count(*) FROM import_runs")


# ── Çok sayfalı tek dosya: her sayfa ayrı kaynak, tür doğru, boş sayfa atlanır, sıra doğru ────────────────────────

def test_cok_sayfali_tek_dosya_tur_sira_ve_bos_sayfa(admin_client):
    pj = _paket(admin_client, ("canias.xlsx", _canias()))
    assert [k["sayfa"] for k in pj["kaynaklar"]] == ["Siparişler", "Teklifler", "Talepler", "Özet"]
    tur = {k["sayfa"]: (k["tur"] or {}).get("veri_turu") for k in pj["kaynaklar"]}
    assert tur["Siparişler"] == "orders" and tur["Teklifler"] == "quotes" and tur["Talepler"] == "requisitions"
    ozet = _k(pj, "canias.xlsx", "Özet")
    assert ozet["durum"] == "atlandi" and "Boş sayfa" in ozet["nedenler"][0]
    for s in ("Siparişler", "Teklifler", "Talepler"):
        k = _k(pj, "canias.xlsx", s)
        assert k["durum"] == "hazir", (s, k["nedenler"])
        assert k["esleme"]["tam"] and not k["esleme"]["eksik_zorunlu"]
        assert k["tur"]["emin"] is True and k["tur"]["kanit"]
    sayfa = {k["kaynak"]: k["sayfa"] for k in pj["kaynaklar"]}
    assert [sayfa[x] for x in pj["sira"]] == ["Siparişler", "Talepler", "Teklifler"]       # dosya sırası DEĞİL
    assert pj["ozet"]["hazir"] == 3 and pj["ozet"]["atlandi"] == 1 and pj["ozet"]["tumu_hazir"] is True
    assert _k(pj, "canias.xlsx", "Siparişler")["satir"] == N_SIP


# ── Çok dosya: sıra dosyalar arası, cari en sonda; belirteç tek dosya önizlemesinde yeniden kullanılır ─────────────

def test_cok_dosya_sira_ve_belirtec_yeniden_kullanimi(admin_client):
    pj = _paket(admin_client, ("cari.csv", _csv([H_CARI] + _cari())),
                ("talepler.xlsx", _kitap([("Sayfa1", [H_TAL] + _tal())])),
                ("siparis.xlsx", _kitap([("Sayfa1", [H_SIP] + _sip())])))
    tur = {k["kaynak"]: k["tur"]["veri_turu"] for k in pj["kaynaklar"]}
    assert [tur[x] for x in pj["sira"]] == ["orders", "requisitions", "ledger"]
    cari = _k(pj, "cari.csv")
    assert cari["sayfa"] is None and cari["durum"] == "hazir", cari["nedenler"]
    # ayrıntılı eşleme ekranı: mevcut tek dosya önizlemesi, dosya yeniden gönderilmeden
    k = _k(pj, "siparis.xlsx", "Sayfa1")
    r = admin_client.post("/api/import/preview", data={"yukleme": k["yukleme_belirteci"], "sheet": "Sayfa1",
                                                       "otomatik_baslik": "true"})
    assert r.status_code == 200 and r.json()["total_rows"] == N_SIP


# ── Belirsiz tür / eksik zorunlu alan → onay bekler; paket yine önizlenir ──────────────────────────────────────────

def test_belirsiz_tur_ve_eksik_zorunlu_onay_bekler(admin_client):
    belirsiz = [["Firma Kodu", "Malzeme Adı", "Miktar"]] + [["01", f"Uyd Parça {i}", i + 1] for i in range(10)]
    eksik = [H_TEK[1:]] + [r[1:] for r in _tek()]                    # teklif, 'Dahili Sipariş No' yok
    pj = _paket(admin_client, ("siparis.xlsx", _kitap([("S", [H_SIP] + _sip())])),
                ("belirsiz.xlsx", _kitap([("B", belirsiz)])), ("eksik.xlsx", _kitap([("E", eksik)])))
    assert _k(pj, "siparis.xlsx", "S")["durum"] == "hazir"
    b = _k(pj, "belirsiz.xlsx", "B")
    assert b["durum"] == "onay_bekler", b
    assert b["tur"]["emin"] is False
    assert any("belirsiz" in n or "uymuyor" in n or "Zorunlu" in n for n in b["nedenler"]), b["nedenler"]
    e = _k(pj, "eksik.xlsx", "E")
    assert e["durum"] == "onay_bekler", e
    assert e["esleme"]["tam"] is False and e["esleme"]["eksik_zorunlu"], e["esleme"]
    assert pj["ozet"]["onay_bekler"] == 2 and pj["ozet"]["tumu_hazir"] is False


# ── Uygula: sıra sunucuda, her kaynak ayrı yükleme kaydı, tek paket kimliği ────────────────────────────────────────

def test_uygula_sira_ayri_kayit_ve_paket_kimligi(admin_client, db_path):
    pj = _paket(admin_client, ("canias.xlsx", _canias()), ("cari.csv", _csv([H_CARI] + _cari())))
    ids = {k["sayfa"] or "cari": k["kaynak"] for k in pj["kaynaklar"]}
    # istek sırası TERS: cari, teklif, talep, sipariş → uygulama yine sipariş → talep → teklif → cari
    j = _uygula(admin_client, pj, _onayli(pj, ids["cari"], ids["Teklifler"], ids["Talepler"], ids["Siparişler"]))
    assert j["ok"] is True and j["durum"] == "tamam", j
    assert [x["veri_turu"] for x in j["kaynaklar"]] == ["orders", "requisitions", "quotes", "ledger"]
    run_ids = [x["import_run_id"] for x in j["kaynaklar"]]
    assert len(set(run_ids)) == 4 and run_ids == sorted(run_ids)
    assert [g["import_run_id"] for g in j["geri_alinabilir"]] == run_ids
    kayit = admin_client.get(f"/api/import/paket-kayit/{j['paket_kimligi']}").json()["kayitlar"]
    assert [r["id"] for r in kayit] == run_ids and [r["sira"] for r in kayit] == [1, 2, 3, 4]
    assert all(r["yedek_ad"] for r in kayit)                         # her kaynağın kendi yükleme öncesi yedeği
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == N_SIP
    assert _say(db_path, "SELECT count(*) FROM requisitions") > 0
    assert _say(db_path, "SELECT count(*) FROM quotes") == 9
    assert _say(db_path, "SELECT count(*) FROM ledger_balances") == 5


# ── Ara hata: sonrakiler durur, yanıt hangi kaynakta kaldığını söyler, yapılan geri alınabilir ─────────────────────

def _geri_al(c, run_id):
    kapsam = {"islem": "geri_al", "run_id": run_id}
    s = c.post("/api/settings/veri/sayim", json=kapsam)
    assert s.status_code == 200, s.text
    sj = s.json()
    r = c.post("/api/settings/veri/uygula", json=dict(kapsam, onay=sj["onay_metni"], beklenen_toplam=sj["toplam"],
                                                        beklenen_geri_donen=sj["toplam_geri_donen"]))
    assert r.status_code == 200, r.text
    return r.json()


def test_ara_hata_sonrakiler_durur_ve_yanit_soyler(admin_client, db_path, monkeypatch):
    import app.routers.import_ as imp
    asil = imp.apply_mapping

    def bozuk(kaynak, data_type, *a, **k):
        if data_type == "requisitions":
            raise RuntimeError("uydurma disk hatası")
        return asil(kaynak, data_type, *a, **k)
    monkeypatch.setattr(imp, "apply_mapping", bozuk)
    pj = _paket(admin_client, ("canias.xlsx", _canias()))
    kids = [k["kaynak"] for k in pj["kaynaklar"] if k["durum"] == "hazir"]
    j = _uygula(admin_client, pj, _onayli(pj, *kids))
    assert j["ok"] is False and j["durum"] == "yarim", j
    durum = {x["veri_turu"]: x["durum"] for x in j["kaynaklar"]}
    assert durum == {"orders": "uygulandi", "requisitions": "hata", "quotes": "yapilmadi"}
    assert j["hata"]["http"] == 500 and "uydurma disk hatası" in j["hata"]["mesaj"]
    assert "YARIM" in j["metin"]
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == N_SIP
    assert _say(db_path, "SELECT count(*) FROM quotes") == 0                          # sonraki kaynak yapılmadı
    assert len(j["geri_alinabilir"]) == 1
    _geri_al(admin_client, j["geri_alinabilir"][0]["import_run_id"])
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == 0


def test_ilk_kaynak_hata_hicbiri(admin_client, db_path, monkeypatch):
    import app.routers.import_ as imp

    def bozuk(*a, **k):
        raise RuntimeError("uydurma")
    monkeypatch.setattr(imp, "apply_mapping", bozuk)
    pj = _paket(admin_client, ("canias.xlsx", _canias()))
    kids = [k["kaynak"] for k in pj["kaynaklar"] if k["durum"] == "hazir"]
    j = _uygula(admin_client, pj, _onayli(pj, *kids))
    assert j["durum"] == "hicbiri" and j["ok"] is False and j["geri_alinabilir"] == []
    assert [x["durum"] for x in j["kaynaklar"]] == ["hata", "yapilmadi", "yapilmadi"]


# ── Her kaynak ayrı geri alınır ────────────────────────────────────────────────────────────────────────────────────

def test_her_kaynak_ayri_geri_alinir(admin_client, db_path):
    pj = _paket(admin_client, ("canias.xlsx", _canias()))
    kids = [k["kaynak"] for k in pj["kaynaklar"] if k["durum"] == "hazir"]
    j = _uygula(admin_client, pj, _onayli(pj, *kids))
    run = {x["veri_turu"]: x["import_run_id"] for x in j["kaynaklar"]}
    # Tur 53 R5 (BİLEREK değişti): ortadaki kaynak son yükleme değil → 409, hiçbir şey değişmez
    r = admin_client.post("/api/settings/veri/sayim", json={"islem": "geri_al", "run_id": run["requisitions"]})
    assert r.status_code == 409 and "Yalnız son yükleme geri alınır" in r.json()["detail"]
    req = _say(db_path, "SELECT count(*) FROM requisitions")
    assert req > 0
    _geri_al(admin_client, run["quotes"])                            # son kaynak: yalnız kendisi geri alınır
    assert _say(db_path, "SELECT count(*) FROM quotes") == 0
    assert _say(db_path, "SELECT count(*) FROM requisitions") == req
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == N_SIP


# ── Ön denetim: hiçbir şey yazılmadan 400 ─────────────────────────────────────────────────────────────────────────

def test_on_denetim_hicbir_sey_yazmaz(admin_client, db_path):
    pj = _paket(admin_client, ("canias.xlsx", _canias()))
    kids = [k["kaynak"] for k in pj["kaynaklar"] if k["durum"] == "hazir"]
    once = _runs(db_path)
    k = _onayli(pj, *kids)
    k[-1]["mode"] = "replace"                                        # tümünü yaz, onaysız
    j = _uygula(admin_client, pj, k, durum=400)
    assert j["detail"]["alan"] == "replace_onay" and j["detail"]["kaynak"] == kids[-1]
    _uygula(admin_client, pj, _onayli(pj, *kids) + [{"kaynak": "yok-s1", "veri_turu": "orders", "mapping": {}}],
            durum=400)
    _uygula(admin_client, pj, _onayli(pj, kids[0], kids[0]), durum=400)            # iki kez
    assert _runs(db_path) == once and _say(db_path, "SELECT count(*) FROM purchase_orders") == 0
    # replace onaylı: pakette de mevcut kural (yalnız dosyadaki firma kapsamı) — kuru çalıştırma sayıyı söyler
    k = _onayli(pj, kids[0], mode="replace", replace_onay=True)
    j = _uygula(admin_client, pj, k, dry_run=True)
    assert j["ok"] and j["kaynaklar"][0]["replace_kapsami"]["kayit_silinen"] == 0     # boş DB: silinecek yok


# ── Kapı uyarısı gerekçe ister (mevcut akış) — gerekçesizse paket HİÇ başlamaz ─────────────────────────────────────

def _kapili():
    veri = _sip()
    alt = [["Genel Toplam", None, None, None, None, None, None, None, 99999.0, None]]     # kayıtların toplamı DEĞİL
    return _kitap([("Rapor", [H_SIP] + veri + alt)])


def test_kapi_uyarisi_gerekce_ister(admin_client, db_path):
    pj = _paket(admin_client, ("kapili.xlsx", _kapili()), ("talep.xlsx", _kitap([("T", [H_TAL] + _tal())])))
    k = _k(pj, "kapili.xlsx", "Rapor")
    assert k["kapi"]["uyarilar"], k["kapi"]
    assert k["durum"] == "onay_bekler" and any("gerekçe" in n for n in k["nedenler"])
    once = _runs(db_path)
    istek = _onayli(pj, *[x["kaynak"] for x in pj["kaynaklar"]], gerekce="")
    j = _uygula(admin_client, pj, istek, durum=400)
    assert [x["kaynak"] for x in j["detail"]["kaynaklar"]] == [k["kaynak"]]
    assert _runs(db_path) == once                                  # talep de yazılmadı (paket başlamadı)
    for x in istek:
        x["gerekce"] = "toplam satırı rapor başlığından — uydurma"
    j = _uygula(admin_client, pj, istek)
    assert j["ok"] and j["kaynaklar"][0]["kapi_uyarisi"] >= 1


# ── Kaldırma: kaynak / dosya / paket; belirteç ve önbellek düşer, önizleme kalanla güncellenir ─────────────────────

def test_kaldirma_kaynak_dosya_paket(admin_client):
    pj = _paket(admin_client, ("canias.xlsx", _canias()), ("cari.csv", _csv([H_CARI] + _cari())))
    tek = _k(pj, "canias.xlsx", "Teklifler")
    pj2 = admin_client.delete(f"/api/import/paket/{pj['paket']}/kaynak/{tek['kaynak']}").json()
    assert tek["kaynak"] not in [k["kaynak"] for k in pj2["kaynaklar"]] and tek["kaynak"] not in pj2["sira"]
    assert len(pj2["kaynaklar"]) == 4 and pj2["ozet"]["kaynak"] == 4
    # dosyanın diğer sayfaları durur, belirteç geçerli
    sip = _k(pj2, "canias.xlsx", "Siparişler")
    assert admin_client.post("/api/import/preview", data={"yukleme": sip["yukleme_belirteci"],
                                                          "sheet": "Siparişler"}).status_code == 200
    # yanlış dosya: kaldır → belirteç 410, yerine yenisini ekle
    cari = _k(pj2, "cari.csv")
    pj3 = admin_client.delete(f"/api/import/paket/{pj['paket']}/dosya/{cari['dosya_id']}").json()
    assert all(k["dosya"] != "cari.csv" for k in pj3["kaynaklar"]) and len(pj3["dosyalar"]) == 1
    assert admin_client.post("/api/import/preview", data={"yukleme": cari["yukleme_belirteci"]}).status_code == 410
    r = admin_client.post(f"/api/import/paket/{pj['paket']}/dosya",
                          files=[("files", ("cari2.csv", _csv([H_CARI] + _cari(3)), "text/csv"))])
    assert r.status_code == 200 and _k(r.json(), "cari2.csv")["satir"] == 3
    assert admin_client.get(f"/api/import/paket/{pj['paket']}").status_code == 200
    # tek sayfası kalan dosyadan son kaynağı kaldırmak dosyayı da düşürür
    pj4 = r.json()
    for s in ("Siparişler", "Talepler", "Özet"):
        pj4 = admin_client.delete(f"/api/import/paket/{pj['paket']}/kaynak/{_k(pj4, 'canias.xlsx', s)['kaynak']}").json()
    assert [d["ad"] for d in pj4["dosyalar"]] == ["cari2.csv"]
    assert admin_client.post("/api/import/preview", data={"yukleme": sip["yukleme_belirteci"]}).status_code == 410
    # tümünü temizle
    assert admin_client.delete(f"/api/import/paket/{pj['paket']}").status_code == 200
    assert admin_client.get(f"/api/import/paket/{pj['paket']}").status_code == 410
    assert admin_client.delete(f"/api/import/paket/{pj['paket']}/kaynak/x").status_code == 410


def test_desteklenmeyen_ve_bozuk_dosya_paketi_dusurmez(admin_client):
    pj = _paket(admin_client, ("not.txt", b"merhaba"), ("bozuk.xlsx", b"PK\x03\x04bozuk"),
                ("siparis.xlsx", _kitap([("S", [H_SIP] + _sip())])))
    assert _k(pj, "not.txt")["durum"] == "hata"
    assert _k(pj, "bozuk.xlsx")["durum"] == "hata"
    assert _k(pj, "siparis.xlsx", "S")["durum"] == "hazir"
    j = _uygula(admin_client, pj, [{"kaynak": _k(pj, "not.txt")["kaynak"], "veri_turu": "orders", "mapping": {}}],
                durum=400)
    assert "okunamadı" in j["detail"]["mesaj"]


# ── Yetki: yalnız yönetici; paket sahibine bağlı ─────────────────────────────────────────────────────────────────

def test_yetki_izleyici_giremez_baskasinin_paketi_410(admin_client):
    pj = _paket(admin_client, ("siparis.xlsx", _kitap([("S", [H_SIP] + _sip())])))
    # ikinci yönetici: aynı paket kimliğiyle erişemez (varlık sızdırılmaz — süresi dolmuşla aynı yanıt)
    assert admin_client.post("/api/auth/users", json={"username": "yonetici2", "password": "Gecici-123",
                                                      "role": "admin"}).status_code == 200
    assert admin_client.post("/api/auth/users", json={"username": "izleyici", "password": "Gecici-123",
                                                      "role": "viewer"}).status_code == 200
    from fastapi.testclient import TestClient
    from app.main import app
    for ad, yeni, beklenen in (("yonetici2", "Yonetici2-2026", 410), ("izleyici", "Izleyici-2026", 403)):
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"username": ad, "password": "Gecici-123"}).status_code == 200
        assert c.post("/api/auth/change-password", json={"old_password": "Gecici-123",
                                                         "new_password": yeni}).status_code == 200
        assert c.get(f"/api/import/paket/{pj['paket']}").status_code == beklenen
        k = _onayli(pj, pj["sira"][0])
        assert c.post(f"/api/import/paket/{pj['paket']}/uygula", json={"kaynaklar": k}).status_code == beklenen
        assert c.delete(f"/api/import/paket/{pj['paket']}").status_code == beklenen
        if beklenen == 403:
            r = c.post("/api/import/paket", files=[("files", ("s.xlsx", _kitap([("S", [H_SIP] + _sip())]), XLSX))])
            assert r.status_code == 403
            assert c.get("/api/import/paket-kayit/pk-x").status_code == 403
    assert admin_client.get(f"/api/import/paket/{pj['paket']}").status_code == 200     # sahibi hâlâ görür


# ── Tek dosya akışı değişmedi + paket sonucu tek tek yüklemeyle birebir ──────────────────────────────────────────

def _tek_tek(c, veri, ad, sayfa, tur):
    on = c.post("/api/import/preview", files={"file": (ad, veri, XLSX)},
                data={"sheet": sayfa, "otomatik_baslik": "true"}).json()
    mp = {f: v for f, v in on["suggested_mappings"][tur].items() if v is not None}
    par = on["dosya"]["parametreler"]
    r = c.post("/api/import/apply", files={"file": (ad, veri, XLSX)},
               data={"mapping_json": json.dumps(mp), "data_type": tur, "sheet": sayfa, "gerekce": "uydurma",
                     "header_row": str(par["baslik_satiri"]), "baslik_satir_sayisi": str(par["baslik_satir_sayisi"]),
                     "ayikla_json": json.dumps(par["ayikla"])})
    assert r.status_code == 200, r.text[:400]
    return r.json()


SAYIM = ("SELECT count(*) FROM purchase_orders", "SELECT count(*) FROM order_items", "SELECT count(*) FROM suppliers",
         "SELECT count(*) FROM quotes", "SELECT count(*) FROM requisitions", "SELECT count(*) FROM requisition_items",
         "SELECT round(sum(amount_excl_tax), 2) FROM order_items")


def test_tek_dosya_akisi_ve_paket_birebir(admin_client, db_path, tmp_path, monkeypatch):
    veri = _canias()
    for s, t in (("Siparişler", "orders"), ("Talepler", "requisitions"), ("Teklifler", "quotes")):
        j = _tek_tek(admin_client, veri, "canias.xlsx", s, t)
        assert j["ok"] and j.get("import_run_id")
    tek = [_say(db_path, q) for q in SAYIM]
    c = sqlite3.connect(db_path)
    esleme = [json.loads(r[0]) for r in c.execute("SELECT esleme FROM import_runs WHERE dry_run=0 ORDER BY id")]
    c.close()
    assert esleme and all("paket" not in e for e in esleme)                 # tek dosya kaydı paket işareti taşımaz
    # aynı dosya, boş ikinci veritabanında paketle
    import app.database as database
    ikinci = str(tmp_path / "ikinci.db")
    monkeypatch.setattr(database, "DB_PATH", ikinci)
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c2:
        assert c2.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).status_code == 200
        assert c2.post("/api/auth/change-password", json={"old_password": "admin123",
                                                          "new_password": "Test-Sifre-2026"}).status_code == 200
        pj = _paket(c2, ("canias.xlsx", veri))
        j = _uygula(c2, pj, _onayli(pj, *pj["sira"]))
        assert j["ok"], j
    paket = [_say(ikinci, q) for q in SAYIM]
    assert paket == tek, (paket, tek)
