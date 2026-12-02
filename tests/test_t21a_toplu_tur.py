"""Tur 21-A — toplu içe aktarma: tür başına tek eşleme + mükerrer satır. Uydurma fixture; gerçek firma/ürün adı YOK.

Sözleşme (Mesaj 17 Data): paket önizlemesinde `turler[]` — aynı türdeki ve AYNI SÜTUNLU dosyalar tek eşlemeyle kümelenir;
sütunları uymayan dosya sessizce birleşmez (`durum: farkli`, `neden`). Sağlama türdeki tüm dosyaların birleşiminden +
dosya dosya oran. Mükerrer satır: dosyalar arası · veritabanında · dosya içi sayıları + örnekler + kimlik_var. Uygulama:
tür kararı (`turler[]`) o türdeki tüm kaynaklara yayılır; `mukerrer_secim` atla | guncelle (varsayılan, Tur 21D) | hepsi; sonuçta
kaynak başına `mukerrer_atlandi`. Parametresiz (eski) çağrı AYNEN eski davranış. Türdeki tüm kaynaklar tek çağrıda geri
alınır (her biri ayrı yükleme kaydı olarak).
"""
import io
import sqlite3

import openpyxl

H_SIP = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Malzeme Kodu", "Onay Tarihi", "Miktar",
         "Birim Fiyat", "Tutar", "Para Birimi"]
H_CARI = ["Firma Kodu", "Cari Kod", "Cari Adı", "Borç", "Alacak", "Bakiye", "Para Birimi"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _s(no, i, miktar=None, tutar=None, tedarikci="Uyd Tedarik A Ltd. Şti."):
    m = i + 1 if miktar is None else miktar
    return [no, "01", tedarikci, f"Uyd Parça {i}", f"UP-{i:03d}", "05.01.2026", m, 10.0,
            10.0 * m if tutar is None else tutar, "TRY"]


def _kitap(satirlar, basliklar=H_SIP):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sayfa1"
    for r in [basliklar] + satirlar:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _paket(c, *dosyalar):
    r = c.post("/api/import/paket", files=[("files", (ad, veri, XLSX)) for ad, veri in dosyalar])
    assert r.status_code == 200, r.text[:600]
    return r.json()


def _tur(pj, vt):
    return next(t for t in pj["turler"] if t["veri_turu"] == vt)


def _uygula(c, pj, govde, durum=200):
    r = c.post(f"/api/import/paket/{pj['paket']}/uygula", json=govde)
    assert r.status_code == durum, r.text[:800]
    return r.json()


def _tur_karari(pj, vt, **ek):
    t = _tur(pj, vt)
    return {"veri_turu": vt, "mapping": t["esleme"]["mapping"], "gerekce": "uydurma test", **ek}


def _say(db_path, sql, *p):
    c = sqlite3.connect(db_path)
    try:
        return c.execute(sql, p).fetchone()[0]
    finally:
        c.close()


def _kalem(db_path, order_no):
    return _say(db_path, "SELECT count(*) FROM order_items oi JOIN purchase_orders po ON po.id=oi.order_id "
                         "WHERE po.order_no=?", order_no)


# ── (1) Türe göre kümeleme: aynı sütunlu dosyalar tek eşleme; satır sayısı fark etmez ─────────────────────────────

def test_ayni_sutunlu_dosyalar_tek_turde_tek_eslemeyle(admin_client):
    a = _kitap([_s(f"UYD-A-{i}", i) for i in range(12)])
    b = _kitap([_s(f"UYD-B-{i}", i) for i in range(5)])
    tek = _kitap([_s("UYD-C-0", 3)])                                    # 1 satırlık dosya da aynı türe girer
    cari = _kitap([["01", f"C-{i:03d}", f"Uyd Tedarik {i} Ltd. Şti.", 100.0, 40.0, 60.0, "TRY"] for i in range(4)],
                  H_CARI)
    pj = _paket(admin_client, ("ocak.xlsx", a), ("subat.xlsx", b), ("mart.xlsx", tek), ("cari.xlsx", cari))
    # mevcut alanlar KALIR
    assert len(pj["kaynaklar"]) == 4 and pj["sira"] and pj["ozet"]["dosya"] == 4
    assert {t["veri_turu"] for t in pj["turler"]} == {"orders", "ledger"}
    assert pj["ozet"]["tur_sayisi"] == 2
    s = _tur(pj, "orders")
    assert [d["ad"] for d in s["dosyalar"]] == ["ocak.xlsx", "subat.xlsx", "mart.xlsx"]
    assert all(d["uyumlu"] for d in s["dosyalar"]), s["dosyalar"]
    assert [d["satir"] for d in s["dosyalar"]] == [12, 5, 1]
    assert s["toplam_satir"] == 18 and s["dosya_sayisi"] == 3
    assert s["esleme"]["tam"] is True and s["esleme"]["mapping"]["order_no"] == 0
    assert s["durum"] in ("hazir", "onay_bekler") and isinstance(s["guven"], (int, float))
    assert s["mukerrer_secim"] == "guncelle"                      # Tur 21D Ş1 (KAPI): önerilen varsayılan
    # türün kaynakları: her dosyanın kaynak kimliği ve dosya kimliği
    kids = {k["dosya"]: k["kaynak"] for k in pj["kaynaklar"]}
    assert [d["kaynak"] for d in s["dosyalar"]] == [kids["ocak.xlsx"], kids["subat.xlsx"], kids["mart.xlsx"]]
    assert len(_tur(pj, "ledger")["dosyalar"]) == 1


def test_farkli_sutunlu_dosya_sessizce_birlesmez(admin_client, db_path):
    a = _kitap([_s(f"UYD-A-{i}", i) for i in range(6)])
    b = _kitap([_s(f"UYD-B-{i}", i) for i in range(4)])
    eksik_h = [h for h in H_SIP if h != "Tutar"]
    eksik = _kitap([[v for j, v in enumerate(_s(f"UYD-X-{i}", i)) if j != 8] for i in range(3)], eksik_h)
    pj = _paket(admin_client, ("a.xlsx", a), ("b.xlsx", b), ("tuhaf.xlsx", eksik))
    s = _tur(pj, "orders")
    d = {x["ad"]: x for x in s["dosyalar"]}
    assert d["tuhaf.xlsx"]["uyumlu"] is False and d["tuhaf.xlsx"]["durum"] == "farkli"
    assert "Sütunlar farklı" in d["tuhaf.xlsx"]["neden"] and "'Tutar' yok" in d["tuhaf.xlsx"]["neden"]
    assert s["toplam_satir"] == 10 and s["dosya_sayisi"] == 2               # farklı dosya toplama girmez
    # tür kararı farklı dosyayı KATMAZ
    j = _uygula(admin_client, pj, {"turler": [_tur_karari(pj, "orders")]})
    assert j["ok"] is True and len(j["kaynaklar"]) == 2, j
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == 10
    # açıkça katılmak istenirse 400, hiçbir şey yazılmaz
    pj2 = _paket(admin_client, ("a.xlsx", a), ("tuhaf.xlsx", eksik))
    tuhaf = next(x["kaynak"] for x in _tur(pj2, "orders")["dosyalar"] if x["ad"] == "tuhaf.xlsx")
    runs = _say(db_path, "SELECT count(*) FROM import_runs")
    r = _uygula(admin_client, pj2, {"turler": [_tur_karari(pj2, "orders", kaynaklar=[tuhaf])]}, durum=400)
    assert "Sütunlar farklı" in str(r)
    assert _say(db_path, "SELECT count(*) FROM import_runs") == runs


def test_saglama_tur_birlesimi_ve_dosya_dosya_oran(admin_client):
    h = [("Net Tutar" if x == "Tutar" else x) for x in H_SIP]              # öneri tutarı eşlesin
    iyi = _kitap([_s(f"UYD-A-{i}", i) for i in range(10)], h)
    bozuk = _kitap([_s(f"UYD-B-{i}", i, tutar=999.0 + i) for i in range(10)], h)  # tutar çarpımı tutmaz
    pj = _paket(admin_client, ("iyi.xlsx", iyi), ("bozuk.xlsx", bozuk))
    s = _tur(pj, "orders")
    carpim = s["saglama"]["carpim"]
    assert carpim["durum"] == "hesaplandi" and carpim["toplam"] == 20 and carpim["tutan"] == 10, carpim
    oran = {x["kaynak"]: x["oran"] for x in s["saglama_dosya"]}
    kid = {x["ad"]: x["kaynak"] for x in s["dosyalar"]}
    assert oran[kid["iyi.xlsx"]] == 100.0 and oran[kid["bozuk.xlsx"]] == 0.0
    assert all("dosya_id" in x for x in s["saglama_dosya"])


# ── (3) Mükerrer satır: önizleme sayıları ─────────────────────────────────────────────────────────────────────────

def _on_yukle(c, db_path):
    """Veritabanında zaten olan siparişler: UYD-V-0..2."""
    pj = _paket(c, ("eski.xlsx", _kitap([_s(f"UYD-V-{i}", i) for i in range(3)])))
    j = _uygula(c, pj, {"turler": [_tur_karari(pj, "orders")]})
    assert j["ok"] is True, j
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == 3


def _kumulatif():
    a = [_s(f"UYD-A-{i}", i) for i in range(10)]
    a.append(_s("UYD-A-3", 3))                                       # dosya içi birebir tekrar
    b = [_s(f"UYD-A-{i}", i) for i in range(5, 10)]                 # kümülatif: A-5..A-9 yeniden
    b += [_s("UYD-A-7", 77, miktar=2), _s(f"UYD-B-0", 0)]           # A-7'ye yeni kalem (içerik farklı) + yeni sipariş
    c = [_s("UYD-V-1", 1, tedarikci="Uyd Tedarik Yeni Ltd. Şti."), _s("UYD-C-0", 0)]   # V-1 veritabanında
    return _kitap(a), _kitap(b), _kitap(c)


def test_mukerrer_onizleme_sayilari(admin_client, db_path):
    _on_yukle(admin_client, db_path)
    a, b, c = _kumulatif()
    pj = _paket(admin_client, ("hafta1.xlsx", a), ("hafta2.xlsx", b), ("hafta3.xlsx", c))
    m = _tur(pj, "orders")["mukerrer"]
    assert m["kimlik_var"] is True
    assert m["dosya_ici"] == 1, m                 # A-3 iki kez
    assert m["dosyalar_arasi"] == 6, m            # hafta2'de A-5..A-9 (5) + A-7 yeni kalem (1)
    assert m["icerik_farkli"] == 1, m             # A-7 yeni kalemi birebir tekrar değil
    assert m["veritabaninda"] == 1, m             # V-1
    assert 1 <= len(m["ornekler"]) <= 3
    o = m["ornekler"][0]
    assert {"dosya_id", "kaynak", "dosya", "satir", "tur"} <= set(o) and o["satir"] >= 2


def test_mukerrer_kimliksiz_olasi(admin_client):
    # eşlemede kimlik alanı yoksa (sipariş no eşlenmemiş) "olası": yalnız birebir satır tekrarı sayılır
    from app.routers import import_paket as ip
    satirlar = [[1, "x"], [2, "y"], [1, "x"]]
    parca = [(None, satirlar, 1, None, "merge")]
    oz, haric = ip._mukerrer_tara("orders", parca, {"product_name": 1}, None)
    assert oz["kimlik_var"] is False and oz["dosya_ici"] == 1 and oz["veritabaninda"] is None
    assert haric == {}


H_TEK = ["Dahili Sipariş No", "RFQ / Teklif İsteği No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Fiyat",
         "Miktar", "Para Birimi", "Teklif Tarihi"]


def _t(req, tedarikci, fiyat=10.0, urun="Uyd Parça 1"):
    return [req, "RFQ-1", "01", tedarikci, urun, fiyat, 5, "TRY", "03.01.2026"]


def test_teklif_kimligi_tedarikci_duzeyinde(admin_client, db_path):
    # aynı talebe YENİ tedarikçi teklifi mükerrer değildir; aynı tedarikçi + ürün tekrar ise mükerrer
    a = [_t("UYD-S-1", "Uyd Tedarik X Ltd. Şti."), _t("UYD-S-2", "Uyd Tedarik X Ltd. Şti.")]
    b = [_t("UYD-S-1", "Uyd Tedarik Y Ltd. Şti.", 9.0), _t("UYD-S-1", "Uyd Tedarik X Ltd. Şti.")]
    pj = _paket(admin_client, ("t1.xlsx", _kitap(a, H_TEK)), ("t2.xlsx", _kitap(b, H_TEK)))
    m = _tur(pj, "quotes")["mukerrer"]
    assert m["kimlik_var"] is True and "supplier_name" in m["kimlik_alanlari"], m
    assert m["dosyalar_arasi"] == 1 and m["veritabaninda"] == 0, m
    j = _uygula(admin_client, pj, {"turler": [_tur_karari(pj, "quotes")]})
    assert j["ok"] is True and _say(db_path, "SELECT count(*) FROM quotes") == 3, j
    # veritabanına karşı: aynı teklif yeniden gelirse "veritabanında", yeni tedarikçi gelmez
    c = [_t("UYD-S-2", "Uyd Tedarik X Ltd. Şti."), _t("UYD-S-2", "Uyd Tedarik Z Ltd. Şti.")]
    pj2 = _paket(admin_client, ("t3.xlsx", _kitap(c, H_TEK)))
    m2 = _tur(pj2, "quotes")["mukerrer"]
    assert m2["veritabaninda"] == 1 and m2["dosyalar_arasi"] == 0, m2


# ── (3) Uygulama: atla (varsayılan) · güncelle · hepsi ─────────────────────────────────────────────────────────

def test_uygula_atla_ilk_kazanir(admin_client, db_path):
    # Tur 21D Ş1 (KAPI): atla artık varsayılan değil — açıkça seçilir (varsayılan güncelle: t21d)
    _on_yukle(admin_client, db_path)
    tedarikci_once = _say(db_path, "SELECT s.name FROM purchase_orders po JOIN suppliers s ON s.id=po.supplier_id "
                                   "WHERE po.order_no='UYD-V-1'")
    a, b, c = _kumulatif()
    pj = _paket(admin_client, ("hafta1.xlsx", a), ("hafta2.xlsx", b), ("hafta3.xlsx", c))
    j = _uygula(admin_client, pj, {"turler": [_tur_karari(pj, "orders", mukerrer_secim="atla")]})
    assert j["ok"] is True, j
    atl = {x["dosya"]: x["mukerrer_atlandi"] for x in j["kaynaklar"]}
    # Tur 21D Ş2 (KAPI): hafta1'deki dosya içi birebir tekrar (A-3) atlanmaz, yalnız sayılır
    assert atl == {"hafta1.xlsx": 0, "hafta2.xlsx": 6, "hafta3.xlsx": 1}, atl
    assert {x["dosya"]: x["mukerrer"]["dosya_ici"] for x in j["kaynaklar"]} ==         {"hafta1.xlsx": 1, "hafta2.xlsx": 0, "hafta3.xlsx": 0}
    assert all(x["mukerrer_secim"] == "atla" for x in j["kaynaklar"])
    # her kaynak ayrı yükleme kaydı
    assert len({x["import_run_id"] for x in j["kaynaklar"]}) == 3
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == 3 + 10 + 1 + 1     # V + A + B-0 + C-0
    assert _kalem(db_path, "UYD-A-3") == 2                          # Ş2: dosya içi birebir tekrar da yazıldı
    assert _kalem(db_path, "UYD-A-7") == 1                          # ilk kazanır: hafta2'nin A-7'si atlandı
    assert _say(db_path, "SELECT s.name FROM purchase_orders po JOIN suppliers s ON s.id=po.supplier_id "
                         "WHERE po.order_no='UYD-V-1'") == tedarikci_once      # veritabanındaki kayıt korunur


def test_uygula_guncelle_son_kazanir(admin_client, db_path):
    _on_yukle(admin_client, db_path)
    a, b, c = _kumulatif()
    pj = _paket(admin_client, ("hafta1.xlsx", a), ("hafta2.xlsx", b), ("hafta3.xlsx", c))
    j = _uygula(admin_client, pj, {"turler": [_tur_karari(pj, "orders", mukerrer_secim="guncelle")]})
    assert j["ok"] is True, j
    atl = {x["dosya"]: x["mukerrer_atlandi"] for x in j["kaynaklar"]}
    assert atl == {"hafta1.xlsx": 0, "hafta2.xlsx": 0, "hafta3.xlsx": 0}, atl    # Ş2: dosya içi atlanmaz
    assert j["kaynaklar"][0]["mukerrer"]["dosya_ici"] == 1                       # ama sayılır
    assert _kalem(db_path, "UYD-A-3") == 2
    assert _kalem(db_path, "UYD-A-7") == 2                          # son dosyanın hali (2 kalem)
    assert _say(db_path, "SELECT s.name FROM purchase_orders po JOIN suppliers s ON s.id=po.supplier_id "
                         "WHERE po.order_no='UYD-V-1'") == "Uyd Tedarik Yeni Ltd. Şti."


def test_uygula_hepsi_ve_parametresiz_eski_davranis(admin_client, db_path):
    a, _b, _c = _kumulatif()
    pj = _paket(admin_client, ("hafta1.xlsx", a))
    j = _uygula(admin_client, pj, {"turler": [_tur_karari(pj, "orders", mukerrer_secim="hepsi")]})
    assert j["kaynaklar"][0]["mukerrer_atlandi"] == 0
    assert _kalem(db_path, "UYD-A-3") == 2                          # hepsi: tekrar da yazılır
    # eski kaynak-başı çağrı (mukerrer_secim yok) = eski davranış: hiçbir satır atlanmaz, alan None
    pj2 = _paket(admin_client, ("hafta1b.xlsx", _kitap([_s("UYD-Z-0", 0), _s("UYD-Z-0", 0)])))
    k = pj2["kaynaklar"][0]
    j2 = _uygula(admin_client, pj2, {"kaynaklar": [{"kaynak": k["kaynak"], "veri_turu": "orders",
                                                     "mapping": k["esleme"]["mapping"], "gerekce": "uydurma"}]})
    assert j2["ok"] is True and j2["kaynaklar"][0]["mukerrer_atlandi"] is None
    assert _kalem(db_path, "UYD-Z-0") == 2


def test_tur_karari_kaynak_karariyla_birlikte_ayri_esle(admin_client, db_path):
    a = _kitap([_s(f"UYD-A-{i}", i) for i in range(4)])
    b = _kitap([_s(f"UYD-B-{i}", i) for i in range(3)])
    pj = _paket(admin_client, ("a.xlsx", a), ("b.xlsx", b))
    kb = next(k for k in pj["kaynaklar"] if k["dosya"] == "b.xlsx")
    # b ayrı eşlenir (kaynak kararı), tür kararı yalnız kalanlara yayılır — iki kez seçilmiş sayılmaz
    j = _uygula(admin_client, pj, {"turler": [_tur_karari(pj, "orders")],
                                   "kaynaklar": [{"kaynak": kb["kaynak"], "veri_turu": "orders",
                                                  "mapping": kb["esleme"]["mapping"], "gerekce": "u"}]})
    assert j["ok"] is True and len(j["kaynaklar"]) == 2, j
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == 7


# ── (4) Ön denetim reddi: hiçbir şey yazılmaz; sıra korunur ───────────────────────────────────────────────────────

def test_on_denetim_reddi_hicbir_sey_yazmaz(admin_client, db_path):
    a = _kitap([_s(f"UYD-A-{i}", i) for i in range(4)])
    pj = _paket(admin_client, ("a.xlsx", a))
    runs = _say(db_path, "SELECT count(*) FROM import_runs")
    r = _uygula(admin_client, pj, {"turler": [_tur_karari(pj, "orders", mukerrer_secim="sil")]}, durum=400)
    assert "mukerrer_secim" in str(r)
    _uygula(admin_client, pj, {"turler": [{"veri_turu": "quotes", "mapping": {"company_code": 1}}]}, durum=400)  # yok
    k = pj["kaynaklar"][0]
    _uygula(admin_client, pj, {"kaynaklar": [{"kaynak": k["kaynak"], "veri_turu": "orders",
                                              "mapping": k["esleme"]["mapping"], "mukerrer_secim": "x"}]}, durum=400)
    assert _say(db_path, "SELECT count(*) FROM import_runs") == runs
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == 0


def test_tur_karari_sirayi_bozmaz(admin_client):
    cari = _kitap([["01", f"C-{i:03d}", f"Uyd Tedarik {i} Ltd. Şti.", 100.0, 40.0, 60.0, "TRY"] for i in range(3)],
                  H_CARI)
    pj = _paket(admin_client, ("cari.xlsx", cari), ("s1.xlsx", _kitap([_s("UYD-A-0", 0)] * 1)),
                ("s2.xlsx", _kitap([_s("UYD-B-0", 0)])))
    j = _uygula(admin_client, pj, {"turler": [_tur_karari(pj, "ledger"), _tur_karari(pj, "orders")]})
    assert j["ok"] is True, j
    assert [x["veri_turu"] for x in j["kaynaklar"]] == ["orders", "orders", "ledger"]


# ── (4) Türdeki tüm kaynakları tek çağrıda geri al (her biri ayrı yükleme kaydı) ──────────────────────────────────

def test_turdeki_tum_kaynaklari_tek_cagrida_geri_al(admin_client, db_path):
    cari = _kitap([["01", f"C-{i:03d}", f"Uyd Tedarik {i} Ltd. Şti.", 100.0, 40.0, 60.0, "TRY"] for i in range(3)],
                  H_CARI)
    pj = _paket(admin_client, ("s1.xlsx", _kitap([_s(f"UYD-A-{i}", i) for i in range(4)])),
                ("s2.xlsx", _kitap([_s(f"UYD-B-{i}", i) for i in range(3)])), ("cari.xlsx", cari))
    j = _uygula(admin_client, pj, {"turler": [_tur_karari(pj, "orders"), _tur_karari(pj, "ledger")]})
    assert j["ok"] is True and _say(db_path, "SELECT count(*) FROM purchase_orders") == 7
    yol = f"/api/import/paket-kayit/{j['paket_kimligi']}/geri-al"
    s = admin_client.post(yol, json={"veri_turu": "orders"})
    assert s.status_code == 200, s.text
    sj = s.json()
    run_ids = [x["import_run_id"] for x in j["kaynaklar"] if x["veri_turu"] == "orders"]
    assert [x["run_id"] for x in sj["kayitlar"]] == sorted(run_ids, reverse=True)     # en yeniden geriye
    assert sj["uygulandi"] is False and sj["onay_metni"]
    # yanlış onay: hiçbir şey geri alınmaz
    r = admin_client.post(yol, json={"veri_turu": "orders", "uygula": True, "onay": "yanlış",
                                     "beklenen": sj["beklenen"]})
    assert r.status_code == 400 and _say(db_path, "SELECT count(*) FROM purchase_orders") == 7
    # Tur 53 R5 (BİLEREK değişti): yalnız son yükleme geri alınır — türün kayıtlarından biri bile son değilse
    # deneme sayımı nedenini söyler ve uygulama TAMAMEN reddedilir (yarım geri alma yok)
    assert all(x["hata"] and x["hata"]["http"] == 409 and "Yalnız son yükleme" in x["hata"]["mesaj"] for x in sj["kayitlar"])
    r = admin_client.post(yol, json={"veri_turu": "orders", "uygula": True, "onay": sj["onay_metni"],
                                     "beklenen": sj["beklenen"]})
    assert r.status_code == 409, r.text
    assert "hiçbiri geri alınmadı" in r.json()["detail"]["mesaj"]
    assert _say(db_path, "SELECT count(*) FROM purchase_orders") == 7
    assert _say(db_path, "SELECT count(*) FROM ledger_balances") == 3


def test_yeni_uc_yalniz_yonetici(client):
    r = client.post("/api/import/paket-kayit/pk-yok/geri-al", json={"veri_turu": "orders"})
    assert r.status_code in (401, 403)


def test_yeniden_esleme_atlanan_mukerreri_yazmaz(admin_client, db_path):
    # paket mükerreri atladıysa (aralıklar yükleme kaydında) yeniden eşleme aynı satırları yine atlar.
    # Tur 21D Ş2: dosya içi tekrar artık atlanmadığından senaryo dosyalar arası tekrarla kurulur (r2'deki R-0).
    pj = _paket(admin_client, ("r1.xlsx", _kitap([_s("UYD-R-0", 0)])),
                ("r2.xlsx", _kitap([_s("UYD-R-0", 0, miktar=5), _s("UYD-R-1", 1)])))     # R-0 içerik farklı
    j = _uygula(admin_client, pj, {"turler": [_tur_karari(pj, "orders", mukerrer_secim="atla")]})
    r2 = next(x for x in j["kaynaklar"] if x["dosya"] == "r2.xlsx")
    assert r2["mukerrer_atlandi"] == 1 and _kalem(db_path, "UYD-R-0") == 1
    run_id = r2["import_run_id"]
    mapping = {a: v for a, v in _tur(pj, "orders")["esleme"]["mapping"].items() if a != "currency"}
    r = admin_client.post(f"/api/import/runs/{run_id}/yeniden-esle",
                          json={"mapping": mapping, "dry_run": False, "gerekce": "uydurma"})
    assert r.status_code == 200, r.text[:500]
    assert _kalem(db_path, "UYD-R-0") == 1
    assert _say(db_path, "SELECT sum(oi.quantity) FROM order_items oi JOIN purchase_orders po ON po.id=oi.order_id "
                         "WHERE po.order_no='UYD-R-0'") == 1                 # r2'nin miktar 5'li R-0'ı yine atlandı
