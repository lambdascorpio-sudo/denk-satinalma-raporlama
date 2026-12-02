"""Tur 17E — K2 tamamlama + tanıma şüpheleri (yüzey: içe aktarma motoru + güvenlik kapısı). Tüm veri UYDURMA.

K2   miktar ↔ birim fiyat yer değişimi gelen miktar ve profil OLMADAN yakalanır: (a) dosya içi ürün fiyat kararlılığı,
     (b) DB geçmiş fiyatı. Normal / küsuratlı (kg) dosyada yanlış alarm yok.
P8   KESİN / ÖNERİ tanımalar eşleme önerisine girer; "Öd.Şek" ödeme şeklidir (malzeme grubu değil).
P7   başlıksız döküm: sipariş no (firma + no tekrarı), tarih rolleri (sıra kısıtı), durum sütunları (sözlük) içerikten.
4d   API başlık satırı göndermeden uygulasa da önizlemenin başlık kararı kullanılır.
"""
import io
import json
import random

import openpyxl

BASLIK = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Kodu", "Malzeme Adı", "Onay Tarihi", "Miktar",
          "Birim Fiyat", "Tutar"]
ESLEME = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_code": 3, "product_name": 4,
          "approval_date": 5, "quantity": 6, "unit_price": 7, "amount_excl_tax": 8}
TERS = dict(ESLEME, quantity=7, unit_price=6)


def _tr(x):
    return f"{x:.3f}".rstrip("0").rstrip(".").replace(".", ",")


def _satirlar(urun=8, tekrar=4, kusurat=False, bas=0, tohum=1, fa=(3, 900), ma=(1, 400)):
    """Her ürün `tekrar` satırda: birim fiyat ürün içinde sabit (arada %3 oynama), miktar oynak. Gelen miktar YOK."""
    R = random.Random(tohum)
    out = []
    for u in range(bas, bas + urun):
        fiyat = float(R.choice([12, 25, 40, 85, 150])) if kusurat else round(R.uniform(*fa), 2)
        for t in range(tekrar):
            f = fiyat if t % 3 else round(fiyat * 1.03, 2)
            m = round(R.uniform(0.4, 60), 3) if kusurat else R.randint(*ma)
            out.append([f"UYD-{u}-{t}", "01", f"Uyd Ted {u % 3}", f"UK-{u}", f"Uyd Urun {u}", "05.01.2026", _tr(m),
                        _tr(f), _tr(round(m * f, 2))])
    return out


def _yapistir(c, satirlar, esleme, *, dry_run=True, gerekce="", beklenen=200):
    metin = "".join("\t".join(r) + "\r\n" for r in [BASLIK] + satirlar)
    r = c.post("/api/import/paste/apply", json={
        "metin": metin, "ilk_satir_baslik": True, "data_type": "orders", "mapping": esleme, "mode": "merge",
        "match_key": "order_no", "dry_run": dry_run, "binlik_nokta": False, "gerekce": gerekce})
    assert r.status_code == beklenen, r.text[:600]
    return r.json()


def _olcu(j):
    return {u["olcu"] for u in j["kapi"]["uyarilar"]}


# ── K2 (a) dosya içi ────────────────────────────────────────────────────────

def test_k2a_gelen_miktarsiz_yer_degisimi_dosya_icinde_yakalanir_ve_gerekce_ister(admin_client, db_path):
    j = _yapistir(admin_client, _satirlar(), TERS)
    assert "miktar_fiyat_kararliligi" in _olcu(j)                    # eski hata: "denetlenemedi", uyarı 0
    k = j["kapi"]["satir_denetimi"]["fiyat_kararliligi"]
    assert k["durum"] == "uyari" and k["sapma_fiyat"] > k["sapma_miktar"]
    assert j["kapi"]["gerekce_gerekli"] is True
    _yapistir(admin_client, _satirlar(), TERS, dry_run=False, beklenen=400)


def test_k2a_normal_dosya_uyarisiz(admin_client):
    j = _yapistir(admin_client, _satirlar(), ESLEME)
    assert _olcu(j) == set(), j["kapi"]["uyarilar"]
    assert j["kapi"]["satir_denetimi"]["fiyat_kararliligi"]["durum"] == "tamam"


def test_k2a_kusuratli_kg_miktar_yuvarlak_fiyat_yanlis_alarm_yok(admin_client):
    j = _yapistir(admin_client, _satirlar(kusurat=True), ESLEME)
    assert _olcu(j) == set(), j["kapi"]["uyarilar"]
    assert j["kapi"]["satir_denetimi"]["fiyat_kararliligi"]["durum"] == "tamam"
    j = _yapistir(admin_client, _satirlar(kusurat=True), TERS)       # kg dosyasının yer değişmiş hâli yine yakalanır
    assert "miktar_fiyat_kararliligi" in _olcu(j)


def test_k2a_tekrar_eden_urun_azsa_yapilamadi_yazar(admin_client):
    j = _yapistir(admin_client, _satirlar(urun=12, tekrar=1), TERS)
    assert j["kapi"]["satir_denetimi"]["fiyat_kararliligi"]["durum"] == "yapilamadi"
    assert "yapılamadı" in j["kapi"]["metin"]                        # sessiz geçmez


# ── K2 (b) DB geçmişi ───────────────────────────────────────────────────────

def test_k2b_db_gecmisiyle_yer_degisimi_yakalanir(admin_client):
    tek = dict(urun=10, tekrar=1, fa=(120, 900), ma=(1, 30))
    _yapistir(admin_client, _satirlar(**tek), ESLEME, dry_run=False)                  # geçmiş: her ürün bir kez
    yeni = [[f"UYD-Y{i}"] + r[1:] for i, r in enumerate(_satirlar(**tek))]            # aynı ürünler, tek satır
    j = _yapistir(admin_client, yeni, TERS)
    assert j["kapi"]["satir_denetimi"]["fiyat_kararliligi"]["durum"] == "yapilamadi"     # (a) kurulamıyor
    g = j["kapi"]["satir_denetimi"]["fiyat_gecmisi"]
    assert g["durum"] == "uyari" and g["yer_degismis"] == g["n"] == 10
    assert "miktar_fiyat_gecmisi" in _olcu(j)
    j = _yapistir(admin_client, yeni, ESLEME)                         # doğru eşleme: uyarı yok
    assert _olcu(j) == set() and j["kapi"]["satir_denetimi"]["fiyat_gecmisi"]["durum"] == "tamam"


def test_k2b_bos_db_gecmis_yapilamadi(admin_client):
    j = _yapistir(admin_client, _satirlar(urun=10, tekrar=1), TERS)
    assert j["kapi"]["satir_denetimi"]["fiyat_gecmisi"]["durum"] == "yapilamadi"


# ── P8: kısaltmalı başlık — Öd.Şek ödeme şeklidir; KESİN tanıma öneriye girer ────────────────────────────────

H_KISA = ["Sip.No", "Frm.Kd", "Cari Unvan", "Mlz.Tanım", "Mlz.Kd.", "Sip.Trh", "Mkt", "Br.Fyt", "Tut.KDV Hr.", "Öd.Şek"]


def _kisa_satirlar(n=40):
    R = random.Random(5)
    out = []
    for i in range(n):
        m, f = R.randint(1, 90), round(R.uniform(5, 400), 2)
        out.append([f"UYD-{i // 2}", "100", f"Uyd Tedarik {i % 25} Ltd. Şti.", f"Uyd Malzeme {i} Parça", f"MK-{i:04d}",
                    f"{1 + i % 27:02d}.03.2026", m, f, round(m * f, 2), ["Havale", "Kredi Kartı", "Çek"][i % 3]])
    return out


def _xlsx(rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _onizle(c, veri, ad="d.xlsx"):
    r = c.post("/api/import/preview", files={"file": (ad, veri)}, data={"otomatik_baslik": "true"})
    assert r.status_code == 200, r.text[:400]
    return r.json()


def test_p8_od_sek_odeme_sekli_malzeme_grubu_degil():
    from app.services.tanima.atama import tani_hepsi
    t = tani_hepsi(H_KISA, _kisa_satirlar())["turler"]["orders"]
    assert t["payment_method"]["sutun"] == 9                          # eski hata: malzeme_grubu → 'Öd.Şek'
    assert t["malzeme_grubu"]["sutun"] != 9


def test_17h_kisaltmalar_acilir():
    from app.services.tanima.atama import kisaltma_ac
    assert kisaltma_ac("Grş.Trh") == "stok giris tarihi"
    assert kisaltma_ac("Kpn.Trh") == "kapanis tarihi"
    assert kisaltma_ac("İç Sip.No") == "dahili siparis no"
    assert kisaltma_ac("Onaylar") == "onay bilgileri"


def test_17h_demo11_kisaltmalari_dogru_alana_tanir():
    """Demo 11'de tanınmayan dört başlık (Grş.Trh, Onaylar, Kpn.Trh, İç Sip.No) kendi alanına atanır."""
    from app.services.tanima.atama import tani_hepsi
    h = H_KISA + ["Grş.Trh", "Onaylar", "Kpn.Trh", "İç Sip.No"]
    rows = [r + [f"{2 + i % 26:02d}.04.2026", f"Uyd Onayci {i % 4} / Uyd Mudur {i % 3}",
                 (f"{3 + i % 25:02d}.05.2026" if i % 3 == 0 else None), f"IC-{7000 + i:05d}"]
            for i, r in enumerate(_kisa_satirlar())]
    t = tani_hepsi(h, rows)["turler"]["orders"]
    for alan, sutun in (("stock_entry_date", 10), ("approval_info", 11), ("kapanma_tarihi", 12),
                        ("internal_req_no", 13)):
        assert t[alan]["sutun"] == sutun and t[alan]["kademe"] in ("KESIN", "ONERI"), (alan, t[alan])


def test_p8_kesin_ve_oneri_tanimalar_eslesme_onerisine_girer(admin_client):
    j = _onizle(admin_client, _xlsx([H_KISA] + _kisa_satirlar()))
    tn = j["tanima"]["turler"]["orders"]
    oneri = j["suggested_mappings"]["orders"]
    for f, a in tn.items():
        if a["kademe"] in ("KESIN", "ONERI") and a["sutun"] is not None:
            assert oneri[f] == a["sutun"], (f, a["kademe"])           # eski hata: 'Mkt', 'Br.Fyt' öneride yok
    assert oneri["quantity"] == 6 and oneri["unit_price"] == 7 and oneri["payment_method"] == 9
    assert len(set(c for c in oneri.values() if c is not None)) == len([c for c in oneri.values() if c is not None])


# ── P7: başlıksız ERP dökümü — sipariş no, tarih rolleri, durum sütunları içerikten ───────────────────────────

# mantıksal sütunlar → dosyadaki karışık sıra (başlık yok)
P7_ALANLAR = ["order_no", "company_code", "supplier_name", "product_code", "product_name", "request_date",
              "approval_date", "termin_tarihi", "stock_entry_date", "invoice_date", "quantity", "unit_price",
              "amount_excl_tax", "delivery_status", "invoice_status", "siparis_durumu"]
P7_SIRA = [4, 13, 0, 9, 6, 15, 2, 11, 7, 1, 14, 3, 8, 12, 5, 10]         # dosya sütunu i ← P7_ALANLAR[P7_SIRA[i]]


def _p7_satirlar():
    import datetime as dt
    R = random.Random(17)
    out = []
    for firma in ("100", "200", "300"):                                   # üç firma AYNI numaralamayı kullanır
        for s in range(25):
            ted = f"Uyd Tedarik {R.randint(0, 40)} {R.choice(['Ltd. Şti.', 'A.Ş.', 'San. Tic. A.Ş.'])}"
            talep = dt.date(2026, 1, 1) + dt.timedelta(days=R.randint(0, 120))
            onay = talep + dt.timedelta(days=R.randint(0, 9))
            durum = R.choice(["Kapandı"] * 6 + ["Açık", "İptal"])
            for k in range(R.randint(2, 3)):
                u = R.randint(0, 60)
                termin = onay + dt.timedelta(days=R.randint(5, 30))
                teslim = R.choice(["OK"] * 6 + ["Kısmen", "Hiç"])
                fatura = "Hiç" if teslim == "Hiç" else R.choice(["OK"] * 4 + ["Kısmen", "Hiç"])
                stok = None if teslim == "Hiç" else onay + dt.timedelta(days=R.randint(3, 40))
                ftr = None if fatura == "Hiç" else stok + dt.timedelta(days=R.randint(0, 20))
                m, f = R.randint(1, 200), round(R.uniform(4, 600), 2)
                v = [f"SA26-{s:05d}", firma, ted, f"HM-{u:03d}-{u % 7}", f"Uyd Hammadde {u} Çeşit", talep, onay, termin,
                     stok, ftr, m, f, round(m * f, 2), teslim, fatura, durum]
                out.append([v[j] for j in P7_SIRA])
    return out


def test_p7_basliksiz_siparis_no_tarih_ve_durum_icerikten_taninir(admin_client):
    satirlar = _p7_satirlar()
    j = _onizle(admin_client, _xlsx(satirlar), "erp.xlsx")
    assert j["dosya"]["baslik_yok"] is True
    tn = j["tanima"]["turler"]["orders"]
    dogru = {P7_ALANLAR[a]: i for i, a in enumerate(P7_SIRA)}
    for f in ("order_no", "request_date", "approval_date", "termin_tarihi", "stock_entry_date", "invoice_date",
              "delivery_status", "invoice_status", "siparis_durumu"):
        assert tn[f]["sutun"] == dogru[f], (f, tn[f]["sutun"], tn[f]["kademe"], tn[f]["kanit"])   # eski: tanınmıyordu
        assert j["suggested_mappings"]["orders"][f] == dogru[f]
    yanlis_kesin = [f for f, a in tn.items() if a["kademe"] == "KESIN" and a["sutun"] != dogru.get(f)]
    assert yanlis_kesin == []
    for f in ("request_date", "approval_date", "termin_tarihi", "stock_entry_date", "invoice_date",
              "delivery_status", "invoice_status", "siparis_durumu"):
        assert tn[f]["kademe"] == "ONERI"                                 # içerik sezgisi: onay ister


def test_p7_teslim_fatura_ayrilamazsa_iki_alan_da_kesin_degil():
    """Tek durum sütunu (OK/Kısmen/Hiç) hem teslim hem fatura sözlüğüne uyar → KESİN atanmaz."""
    from app.services.tanima.atama import tani_hepsi
    satirlar = [r[:13] + [r[13]] for r in _p7_satirlar()]                 # yalnız teslim durumu sütunu kalır
    tn = tani_hepsi([f"Sütun {i + 1}" for i in range(14)], satirlar)["turler"]["orders"]
    assert tn["delivery_status"]["kademe"] != "KESIN" and tn["invoice_status"]["kademe"] != "KESIN"


# ── 4d: API başlık satırı göndermeden uygularsa önizlemenin başlık kararı ──────────────────────────────────────

H_4D = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Onay Tarihi", "Miktar", "Birim Fiyat", "Tutar"]
E_4D = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "approval_date": 4, "quantity": 5,
        "unit_price": 6, "amount_excl_tax": 7}


def _dosya_4d():
    veri = [[f"UYD-{i}", "100", f"Uyd Ted {i % 4}", f"Uyd Malzeme {i}", "05.01.2026", i + 1, 10.0, 10.0 * (i + 1)]
            for i in range(12)]
    ust = [["UYDURMA A.Ş. — SİPARİŞ SATIRLARI DÖKÜMÜ"], ["Rapor tarihi: 28.09.2026   Firma: 100"]]
    alt = [["Genel Toplam", None, None, None, None, None, None, sum(r[7] for r in veri)]]
    return _xlsx(ust + [H_4D] + veri + alt)


def _uygula_4d(c, **ek):
    r = c.post("/api/import/apply", files={"file": ("rapor.xlsx", _dosya_4d())},
               data={"mapping_json": json.dumps(E_4D), "data_type": "orders", "dry_run": "true", **ek})
    assert r.status_code == 200, r.text[:400]
    return r.json()


def test_4d_header_row_gonderilmeden_onizleme_karari_kullanilir(admin_client):
    on = _onizle(admin_client, _dosya_4d(), "rapor.xlsx")
    assert on["dosya"]["parametreler"]["baslik_satiri"] == 2
    for ek in ({"yukleme": on["yukleme_belirteci"]}, {}):                 # belirteçle ve belirteçsiz (aynı K1)
        j = _uygula_4d(admin_client, **ek)
        assert j["inserted"] == 12, (ek, j.get("inserted"), j.get("errors"))   # eski hata: başlık satırı KAYIT oldu
        assert (j.get("kontrol_toplami") or {}).get("esit") is True, j.get("kontrol_toplami")
