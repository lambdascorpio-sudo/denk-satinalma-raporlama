"""Tur 31-E — içe aktarmada SESSİZ KALEM SİLİNMESİ görünür. Tüm veri UYDURMA (gerçek firma/ürün adı yok).

Kural DEĞİŞMEDİ (`importer.KalemYenileme`): veritabanında var olan sipariş yeniden yüklenince eski kalemleri silinir,
dosyadakiler yazılır ("dosyadaki sipariş = siparişin tam hâli"). Yeni olan yalnız ÖLÇÜM:
- tek dosya (kuru çalıştırma + uygulama): `kalem_silinen_dosyada_yok` = Σ max(0, eski kalem − bu çalıştırmada yazılan),
  `kalem_azalan_siparis` (sayı), `kalem_azalan_ornekler` (en çok 3 sipariş no). Kalem sayısı aynı/fazla → 0 (uyarı yok).
- replace: sayı aynı tanımla (dosyadaki siparişin eski kalemi − yeni kalemi); ayrı uyarı yok, sayı gösterilir.
- toplu paket önizlemesi (`turler[].kalem_kaybi`): her dosya ayrı çalıştırma olduğu için siparişin kalemleri birden çok
  dosyaya bölünmüşse SON dosyadaki kalemler kalır (güncelle/hepsi); önizleme uygulamanın sayaçlarının toplamını öngörür.
  Atla seçiminde veritabanındaki ve önceki dosyadaki sipariş yerinde kalır (kalem silinmez) — kilitlendi.
"""
import io

import sqlite3

import openpyxl

BASLIK = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Kodu", "Malzeme Adı", "Onay Tarihi",
          "Tutar (KDV Hariç)", "Miktar"]
ESLEME = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_code": 3, "product_name": 4,
          "approval_date": 5, "amount_excl_tax": 6, "quantity": 7}
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _k(no, i, tutar=None):
    return [no, "01", "Uyd Ted 1", f"UK-{i}", f"Uyd Urun {i}", "05.01.2026", str(tutar or 100 * i), "1"]


A3 = [_k("UYD-A", 1), _k("UYD-A", 2), _k("UYD-A", 3)]
B1 = [_k("UYD-B", 4)]


def _metin(satirlar, baslik=None):
    return "".join("\t".join(r) + "\r\n" for r in [baslik or BASLIK] + satirlar)


def _yapistir(c, satirlar, *, mode="merge", dry_run=False, esleme=None, baslik=None):
    r = c.post("/api/import/paste/apply", json={
        "metin": _metin(satirlar, baslik), "ilk_satir_baslik": True, "data_type": "orders", "mapping": esleme or ESLEME,
        "mode": mode, "replace_onay": mode == "replace", "match_key": "order_no", "dry_run": dry_run,
        "binlik_nokta": False})
    assert r.status_code == 200, r.text[:500]
    j = r.json()
    assert j["errors"] == [], j["errors"]
    return j


def _kalem(db_path, order_no):
    c = sqlite3.connect(db_path)
    try:
        return c.execute("SELECT count(*) FROM order_items oi JOIN purchase_orders po ON po.id=oi.order_id "
                         "WHERE po.order_no=?", (order_no,)).fetchone()[0]
    finally:
        c.close()


# ── tek dosya ───────────────────────────────────────────────────────────────────────────────────────────────────

def test_tek_dosya_azalan_kalem_onizlemede_ve_uygulamada_sayilir(admin_client, db_path):
    _yapistir(admin_client, A3 + B1)
    kuru = _yapistir(admin_client, [_k("UYD-A", 1)], dry_run=True)
    assert kuru["kalem_silinen_dosyada_yok"] == 2
    assert kuru["kalem_azalan_siparis"] == 1
    assert kuru["kalem_azalan_ornekler"] == ["UYD-A"]
    assert _kalem(db_path, "UYD-A") == 3                       # kuru çalıştırma yazmaz
    j = _yapistir(admin_client, [_k("UYD-A", 1)])
    assert j["kalem_silinen_dosyada_yok"] == 2 and j["kalem_azalan_siparis"] == 1
    assert _kalem(db_path, "UYD-A") == 1                       # kural değişmedi: dosya = siparişin tam hâli
    assert _kalem(db_path, "UYD-B") == 1                       # dosyada olmayan siparişe dokunulmaz, sayılmaz


def test_tek_dosya_ayni_ya_da_fazla_kalem_uyari_yok(admin_client):
    _yapistir(admin_client, A3)
    ayni = _yapistir(admin_client, [_k("UYD-A", i, tutar=7) for i in (1, 2, 3)], dry_run=True)   # yalnız içerik
    assert ayni["items_deleted"] == 3                          # eski davranış: kalemler yine yenilenir
    assert ayni["kalem_silinen_dosyada_yok"] == 0 and ayni["kalem_azalan_siparis"] == 0
    assert ayni["kalem_azalan_ornekler"] == []
    fazla = _yapistir(admin_client, A3 + [_k("UYD-A", 5)], dry_run=True)
    assert fazla["kalem_silinen_dosyada_yok"] == 0
    yeni = _yapistir(admin_client, [_k("UYD-Y", 1)], dry_run=True)   # veritabanında olmayan sipariş
    assert yeni["kalem_silinen_dosyada_yok"] == 0


def test_replace_sayiyi_ayni_tanimla_verir(admin_client, db_path):
    _yapistir(admin_client, A3 + B1)
    kuru = _yapistir(admin_client, [_k("UYD-A", 1)], mode="replace", dry_run=True)
    # dosyadaki siparişin dosyada olmayan kalemi; dosyada hiç olmayan B replace kapsamında (mevcut uyarı) sayılır
    assert kuru["kalem_silinen_dosyada_yok"] == 2 and kuru["kalem_azalan_ornekler"] == ["UYD-A"]
    assert kuru["replace_kapsami"]["kalem_silinen"] == 4
    assert _kalem(db_path, "UYD-A") == 3


def test_diger_turlerde_alan_yok(admin_client):
    r = admin_client.post("/api/import/paste/apply", json={
        "metin": "Firma Kodu\tCari Kod\tCari Adı\tBakiye\r\n01\tC-1\tUyd Cari\t5\r\n", "ilk_satir_baslik": True,
        "data_type": "ledger", "mapping": {"company_code": 0, "cari_code": 1, "cari_name": 2, "balance": 3},
        "mode": "merge", "match_key": "order_no", "dry_run": True, "binlik_nokta": False})
    assert r.status_code == 200, r.text[:300]
    assert r.json().get("kalem_silinen_dosyada_yok") is None


# ── toplu paket ─────────────────────────────────────────────────────────────────────────────────────────────────

def _kitap(satirlar, baslik=None, ek_sayfa=None):
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in [baslik or BASLIK] + satirlar:
        ws.append(r)
    if ek_sayfa:                                  # T31F: çok sayfalı tek dosya (ikinci sayfa başka içerik)
        ws2 = wb.create_sheet("Notlar")
        for r in ek_sayfa:
            ws2.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _paket(c, *dosyalar):
    r = c.post("/api/import/paket", files=[("files", (ad, veri, XLSX)) for ad, veri in dosyalar])
    assert r.status_code == 200, r.text[:600]
    return r.json()


def _uygula(c, pj, secim, dry_run=False):
    t = next(t for t in pj["turler"] if t["veri_turu"] == "orders")
    r = c.post(f"/api/import/paket/{pj['paket']}/uygula", json={"dry_run": dry_run, "turler": [{
        "veri_turu": "orders", "mapping": t["esleme"]["mapping"], "gerekce": "uydurma test", "mukerrer_secim": secim}]})
    assert r.status_code == 200, r.text[:800]
    j = r.json()
    assert j["ok"] is True, j
    return j


def _bolunmus(c):
    """DB: UYD-A 3 kalem. hafta1: A 2 kalem + N (yeni) 2 kalem · hafta2: A 1 kalem + N 1 kalem."""
    _yapistir(c, A3)
    h1 = _kitap([_k("UYD-A", 1), _k("UYD-A", 2), _k("UYD-N", 6), _k("UYD-N", 7)])
    h2 = _kitap([_k("UYD-A", 3), _k("UYD-N", 8)])
    return _paket(c, ("hafta1.xlsx", h1), ("hafta2.xlsx", h2))


def test_paket_bolunmus_siparis_onizleme_olcer(admin_client):
    pj = _bolunmus(admin_client)
    kk = next(t for t in pj["turler"] if t["veri_turu"] == "orders")["kalem_kaybi"]
    # T31F kimlik tabanlı: A {1,2,3} → h1 {1,2} (UK-3 silinir) → h2 {3} (UK-1, UK-2 silinir) · N h1 {6,7} → h2 {8}
    # (UK-6, UK-7 silinir) — uygulamanın sayaç toplamı. (T31E sayı tabanlıydı: 3 / bölünmüş 2 — eşit/az sayıda FARKLI
    # kalemi görmüyordu, DENETIM-31E ORTA-1.)
    assert kk["secim"] == "guncelle"
    assert kk["kalem"] == 5 and kk["siparis"] == 2
    assert sorted(kk["ornekler"]) == ["UYD-A", "UYD-N"]
    assert kk["bolunmus_siparis"] == 2 and kk["bolunmus_kalem"] == 4
    assert sorted(kk["bolunmus_ornekler"]) == ["UYD-A", "UYD-N"]


def test_paket_bolunmus_guncelle_son_dosya_kazanir_sayac_tutar(admin_client, db_path):
    pj = _bolunmus(admin_client)
    j = _uygula(admin_client, pj, "guncelle")
    assert sum(x["kalem_silinen_dosyada_yok"] for x in j["kaynaklar"]) == 5      # önizlemeyle aynı (T31F kimlik)
    assert [x["kalem_silinen_dosyada_yok"] for x in j["kaynaklar"]] == [1, 4]
    assert _kalem(db_path, "UYD-A") == 1 and _kalem(db_path, "UYD-N") == 1      # KİLİT: son dosyanın kalemleri


def test_paket_bolunmus_atla_kalem_silmez(admin_client, db_path):
    pj = _bolunmus(admin_client)
    j = _uygula(admin_client, pj, "atla")
    assert sum(x["kalem_silinen_dosyada_yok"] or 0 for x in j["kaynaklar"]) == 0
    assert _kalem(db_path, "UYD-A") == 3 and _kalem(db_path, "UYD-N") == 2      # KİLİT: ilk görülen kalır


def test_paket_ayni_kalem_sayisi_kayip_yok(admin_client):
    _yapistir(admin_client, A3)
    h1 = _kitap([_k("UYD-A", i, tutar=9) for i in (1, 2, 3)])
    h2 = _kitap([_k("UYD-C", 1)])
    pj = _paket(admin_client, ("h1.xlsx", h1), ("h2.xlsx", h2))
    kk = next(t for t in pj["turler"] if t["veri_turu"] == "orders")["kalem_kaybi"]
    assert kk["kalem"] == 0 and kk["siparis"] == 0 and kk["ornekler"] == []
    assert kk["bolunmus_siparis"] == 0


# ── Tur 31F: KİMLİK tabanlı kayıp (DENETIM-31E ORTA-1/2, DÜŞÜK-1/2/3) ─────────────────────────────────────────────
# "Silinecek" = eşleşmeyen eski kalem; eşleşme KalemYenileme'nin anahtarıyla: ürün kimliği, ürün yoksa sipariş içi sıra.

def _tur(pj):
    return next(t for t in pj["turler"] if t["veri_turu"] == "orders")


def test_t31f_tek_dosya_esit_sayida_farkli_kalem(admin_client, db_path):
    _yapistir(admin_client, [_k("UYD-A", 1), _k("UYD-A", 2)])
    yeni = [_k("UYD-A", 3), _k("UYD-A", 4)]
    kuru = _yapistir(admin_client, yeni, dry_run=True)
    assert kuru["kalem_silinen_dosyada_yok"] == 2 and kuru["kalem_azalan_siparis"] == 1
    assert kuru["kalem_azalan_ornekler"] == ["UYD-A"]
    j = _yapistir(admin_client, yeni)
    assert j["kalem_silinen_dosyada_yok"] == 2
    assert _kalem(db_path, "UYD-A") == 2                       # kural değişmedi: dosya = siparişin tam hâli


def test_t31f_yanlis_alarm_yok_ve_kismi_degisim(admin_client):
    _yapistir(admin_client, A3)
    sira = _yapistir(admin_client, [_k("UYD-A", 3), _k("UYD-A", 1), _k("UYD-A", 2, tutar=5)], dry_run=True)
    assert sira["kalem_silinen_dosyada_yok"] == 0               # aynı kalemler, sıra + içerik farklı
    assert _yapistir(admin_client, A3 + [_k("UYD-A", 9)], dry_run=True)["kalem_silinen_dosyada_yok"] == 0
    bir = _yapistir(admin_client, [_k("UYD-A", 1), _k("UYD-A", 2), _k("UYD-A", 4)], dry_run=True)
    assert bir["kalem_silinen_dosyada_yok"] == 1                # UK-3 gitti, UK-4 geldi (sayı aynı)


def test_t31f_urun_eslenmemisse_sira(admin_client):
    _yapistir(admin_client, A3)
    esl = {k: v for k, v in ESLEME.items() if k not in ("product_code", "product_name")}
    assert _yapistir(admin_client, A3, dry_run=True, esleme=esl)["kalem_silinen_dosyada_yok"] == 0
    assert _yapistir(admin_client, A3[:2], dry_run=True, esleme=esl)["kalem_silinen_dosyada_yok"] == 1


def test_t31f_replace_kimlikle(admin_client):
    _yapistir(admin_client, [_k("UYD-A", 1), _k("UYD-A", 2)])
    kuru = _yapistir(admin_client, [_k("UYD-A", 3), _k("UYD-A", 4)], mode="replace", dry_run=True)
    assert kuru["kalem_silinen_dosyada_yok"] == 2 and kuru["kalem_azalan_ornekler"] == ["UYD-A"]


def test_t31f_paket_bolunmus_esit_sayida_farkli_kalem(admin_client, db_path):
    h0 = _kitap([_k("UYD-H", 1), _k("UYD-H", 2)])
    h1 = _kitap([_k("UYD-H", 3), _k("UYD-H", 4)])
    pj = _paket(admin_client, ("h0.xlsx", h0), ("h1.xlsx", h1))
    kk = _tur(pj)["kalem_kaybi"]
    assert kk["kalem"] == 2 and kk["siparis"] == 1 and kk["ornekler"] == ["UYD-H"]
    assert kk["bolunmus_kalem"] == 2 and kk["bolunmus_siparis"] == 1
    assert kk["veritabani_siparis"] == 0                       # yeni sipariş: kayıp önceki DOSYADAN
    j = _uygula(admin_client, pj, "guncelle")
    assert [x["kalem_silinen_dosyada_yok"] for x in j["kaynaklar"]] == [0, 2]
    assert _kalem(db_path, "UYD-H") == 2


def test_t31f_paket_ayni_kalemler_yanlis_alarm_yok(admin_client):
    _yapistir(admin_client, A3)
    pj = _paket(admin_client, ("h1.xlsx", _kitap([_k("UYD-A", i, tutar=4) for i in (3, 1, 2)])),
                ("h2.xlsx", _kitap([_k("UYD-A", i) for i in (1, 2, 3, 5)])))
    kk = _tur(pj)["kalem_kaybi"]
    assert kk["kalem"] == 0 and kk["siparis"] == 0


def test_t31f_tek_kaynak_paket_onizleme_ve_kuru(admin_client):
    _yapistir(admin_client, A3)
    pj = _paket(admin_client, ("tek.xlsx", _kitap([_k("UYD-A", 1)])))
    t = _tur(pj)
    assert sum(1 for d in t["dosyalar"] if d["uyumlu"]) == 1
    assert t["kalem_kaybi"]["kalem"] == 2 and t["kalem_kaybi"]["veritabani_siparis"] == 1
    j = _uygula(admin_client, pj, "guncelle", dry_run=True)
    k = j["kaynaklar"][0]
    assert k["kalem_silinen_dosyada_yok"] == 2 and k["kalem_azalan_ornekler"] == ["UYD-A"]


def test_t31f_cok_sayfali_tek_dosya(admin_client):
    _yapistir(admin_client, A3)
    pj = _paket(admin_client, ("cok.xlsx", _kitap([_k("UYD-A", 2)], ek_sayfa=[["Not"], ["uydurma açıklama"]])))
    assert _tur(pj)["kalem_kaybi"]["kalem"] == 2


def test_t31f_numara_cakismasi_onizleme_uygulamayla_ayni(admin_client):
    _yapistir(admin_client, [_k("123", 1), _k("123", 2), _k("123", 3)])
    cakisan = ["0123", "01", "Uyd Ted 9", "UK-2", "Uyd Urun 2", "05.01.2026", "50", "1"]   # başka tedarikçi
    satirlar = [_k("123", 1), cakisan]
    # Tur 38 (siparkimlik B6): tipsiz dosyada "123" = "0123" aynı firma, farklı tedarikçi → uygulama REDDEDER, hiçbir şey
    # yazılmaz. Önizleme = uygulama: paket önizlemesi aynı engeli aynı mesajla gösterir, reddedilecek kaynağın kalem
    # kaybı sayılmaz (yazılmayan satır yazılmış sayılmaz).
    r = admin_client.post("/api/import/paste/apply", json={
        "metin": _metin(satirlar), "ilk_satir_baslik": True, "data_type": "orders", "mapping": ESLEME, "mode": "merge",
        "match_key": "order_no", "dry_run": True, "binlik_nokta": False})
    assert r.status_code == 400 and r.json()["detail"].startswith("Sipariş Tipi sütununu eşleyin")
    mesaj = r.json()["detail"]
    pj = _paket(admin_client, ("c.xlsx", _kitap(satirlar)))
    t = _tur(pj)
    assert t["durum"] == "onay_bekler" and [d["neden"] for d in t["dosyalar"]] == [mesaj]
    assert t["kalem_kaybi"]["kalem"] == 0
    u = admin_client.post(f"/api/import/paket/{pj['paket']}/uygula", json={"dry_run": True, "turler": [{
        "veri_turu": "orders", "mapping": t["esleme"]["mapping"], "gerekce": "uydurma test",
        "mukerrer_secim": "guncelle"}]}).json()
    assert u["ok"] is False and u["hata"]["http"] == 400 and u["hata"]["mesaj"] == mesaj


BASLIK_T = BASLIK + ["Sipariş Tipi"]
ESLEME_T = {**ESLEME, "order_type": 8}


def _kt(no, i, tip):
    return _k(no, i) + [tip]


def test_t31f_tipli_ornek_tip_yazar(admin_client):
    _yapistir(admin_client, [_kt("UYD-T", 1, "ZS"), _kt("UYD-T", 2, "ZS"), _kt("UYD-T", 1, "ZN"),
                             _kt("UYD-T", 2, "ZN")], esleme=ESLEME_T, baslik=BASLIK_T)
    satirlar = [_kt("UYD-T", 1, "ZS"), _kt("UYD-T", 1, "ZN")]
    kuru = _yapistir(admin_client, satirlar, dry_run=True, esleme=ESLEME_T, baslik=BASLIK_T)
    assert kuru["kalem_silinen_dosyada_yok"] == 2
    assert sorted(kuru["kalem_azalan_ornekler"]) == ["UYD-T · ZN", "UYD-T · ZS"]
    pj = _paket(admin_client, ("t.xlsx", _kitap(satirlar, baslik=BASLIK_T)))
    kk = _tur(pj)["kalem_kaybi"]
    assert kk["kalem"] == 2 and sorted(kk["ornekler"]) == ["UYD-T · ZN", "UYD-T · ZS"]


def test_t31f_db_okunamazsa_olculemedi(admin_client, monkeypatch):
    from app.routers import import_paket

    def patla(*a, **k):
        raise RuntimeError("uydurma okuma hatası")
    monkeypatch.setattr(import_paket, "_db_kalemleri", patla)
    pj = _paket(admin_client, ("x.xlsx", _kitap([_k("UYD-Z", 1)])))
    kk = _tur(pj)["kalem_kaybi"]
    assert kk is not None and kk["kalem"] is None and kk["siparis"] is None   # "ölçülemedi", 0 değil
