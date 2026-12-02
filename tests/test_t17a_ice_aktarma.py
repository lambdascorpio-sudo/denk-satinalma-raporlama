"""Tur 17A — içe aktarma (yüzey: içe aktarma motoru + güvenlik kapısı). Tüm veri UYDURMA.

K1  birleştirmede (ekle/güncelle) dosyada EŞLENMEMİŞ alan mevcut değeri silmez (sipariş başlığı + kalem).
H3  "tümünü yaz" (replace) yalnız dosyadaki firma(lar)ın siparişini siler; kuru çalıştırma silinecek sayıyı döner.
K2  kapı satır düzeyinde miktar × birim fiyat ≈ tutar ve miktar/birim fiyat rolünü sınar — profil olmasa da.
Düşük  sipariş sayaçları tekil sipariştir; boş DB'ye ilk yüklemede "güncellendi" 0.
"""
import sqlite3

BASLIK = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Kodu", "Malzeme Adı", "Onay Tarihi", "Miktar",
          "Birim Fiyat", "Tutar", "Ödeme Şekli", "Talep Eden", "Termin", "Fatura No"]
TAM = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_code": 3, "product_name": 4,
       "approval_date": 5, "quantity": 6, "unit_price": 7, "amount_excl_tax": 8, "payment_method": 9,
       "requestor": 10, "termin_tarihi": 11, "fatura_no": 12}
# Demo 2b'nin kopyası: Ödeme Şekli, Talep Eden, Termin, Fatura No EŞLENMEDEN güncelleme
EKSIK = {k: v for k, v in TAM.items() if k not in ("payment_method", "requestor", "termin_tarihi", "fatura_no")}

SATIRLAR = [
    ["UYD-1", "01", "Uyd Ted 1", "UK-1", "Uyd Urun 1", "05.01.2026", "2", "10,5", "21", "Havale", "Uyd Kisi A",
     "20.01.2026", "FT-1"],
    ["UYD-1", "01", "Uyd Ted 1", "UK-2", "Uyd Urun 2", "05.01.2026", "3", "7,25", "21,75", "Havale", "Uyd Kisi A",
     "22.01.2026", "FT-2"],
    ["UYD-2", "01", "Uyd Ted 2", "UK-3", "Uyd Urun 3", "06.01.2026", "5", "3,4", "17", "Çek", "Uyd Kisi B",
     "25.01.2026", "FT-3"],
    ["UYD-3", "02", "Uyd Ted 3", "UK-4", "Uyd Urun 4", "07.01.2026", "4", "12,1", "48,4", "Havale", "Uyd Kisi C",
     "26.01.2026", "FT-4"],
    ["UYD-4", "02", "Uyd Ted 3", "UK-5", "Uyd Urun 5", "08.01.2026", "6", "2,35", "14,1", "Nakit", "Uyd Kisi C",
     "27.01.2026", "FT-5"],
]


def _metin(satirlar, baslik=BASLIK):
    return "".join("\t".join(r) + "\r\n" for r in [baslik] + satirlar)


def _yapistir(c, satirlar, esleme, *, mode="merge", dry_run=False, gerekce="", beklenen=200, baslik=None,
              data_type="orders", onay=None):
    r = c.post("/api/import/paste/apply", json={
        "metin": _metin(satirlar, baslik or (BASLIK_G if len(satirlar[0]) == 14 else BASLIK)), "ilk_satir_baslik": True, "data_type": data_type, "mapping": esleme,
        "mode": mode, "match_key": "order_no", "dry_run": dry_run, "binlik_nokta": False, "gerekce": gerekce,
        "replace_onay": (mode == "replace") if onay is None else onay})
    assert r.status_code == beklenen, r.text[:600]
    return r.json()


def _db(db_path):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    return c


def _alanlar(db_path):
    c = _db(db_path)
    try:
        return [tuple(r) for r in c.execute(
            "SELECT po.order_no, po.payment_method, po.requestor, oi.promised_date, oi.invoice_no, oi.unit_price "
            "FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id ORDER BY po.order_no, oi.id")]
    finally:
        c.close()


def _say(db_path, firma=None):
    c = _db(db_path)
    try:
        w = " JOIN companies co ON co.id = po.company_id WHERE co.code=?" if firma else ""
        prm = (firma,) if firma else ()
        return (c.execute(f"SELECT COUNT(*) FROM purchase_orders po{w}", prm).fetchone()[0],
                c.execute(f"SELECT COUNT(*) FROM order_items oi JOIN purchase_orders po ON po.id=oi.order_id{w}",
                          prm).fetchone()[0])
    finally:
        c.close()


# ── K1: eşlenmemiş alan korunur ─────────────────────────────────────────────

def test_k1_eslenmemis_alan_guncellemede_korunur(admin_client, db_path):
    _yapistir(admin_client, SATIRLAR, TAM)
    once = _alanlar(db_path)
    assert all(r[1] and r[2] and r[3] and r[4] for r in once)
    # aynı dosya, 4 sütun eşlenmeden; fiyat değişti (eşlenmiş alan dosyadan gelir)
    yeni = [r[:7] + ["99", str(int(r[6]) * 99)] + r[9:] for r in SATIRLAR]
    j = _yapistir(admin_client, yeni, EKSIK)
    sonra = _alanlar(db_path)
    assert [r[:5] for r in sonra] == [r[:5] for r in once]          # eski hata: ödeme/talepçi/termin/fatura None
    assert {r[5] for r in sonra} == {99.0}
    assert j["items_alan_korunamadi"] == 0


def test_k1_eslenmis_bos_hucre_bos_yazilir_kural_degismedi(admin_client, db_path):
    """Eşlenmiş ama hücresi boş alan: dosyadaki değeri (boş) alır — T12F kuralı, değişmedi."""
    _yapistir(admin_client, SATIRLAR, TAM)
    bos = [r[:9] + [""] + r[10:] for r in SATIRLAR]
    _yapistir(admin_client, bos, TAM)
    assert {r[1] for r in _alanlar(db_path)} == {None}


def test_k1_urun_eslesmezse_korunamadi_sayilir(admin_client, db_path):
    _yapistir(admin_client, SATIRLAR[:2], TAM)
    farkli = [["UYD-1", "01", "Uyd Ted 1", "UK-9", "Uyd Urun 9", "05.01.2026", "1", "5", "5"] + [""] * 4,
              ["UYD-1", "01", "Uyd Ted 1", "UK-8", "Uyd Urun 8", "05.01.2026", "1", "6", "6"] + [""] * 4]
    j = _yapistir(admin_client, farkli, EKSIK)
    assert j["items_alan_korunamadi"] == 2                           # sessiz değil
    assert [r[3] for r in _alanlar(db_path)] == [None, None]


def test_k1_replace_modunda_eslenmemis_alan_yazilmaz(admin_client, db_path):
    """'Tümünü yaz' ayrı ve açık: kapsamdaki sipariş silinip dosyadan yazılır; eşlenmemiş alan boş kalır."""
    _yapistir(admin_client, SATIRLAR, TAM)
    _yapistir(admin_client, SATIRLAR, EKSIK, mode="replace")
    assert {r[1] for r in _alanlar(db_path)} == {None}


# ── H3: replace kapsamı = dosyadaki firma(lar) ──────────────────────────────

def test_h3_replace_yalniz_dosyadaki_firmayi_siler_ve_dene_sayiyi_doner(admin_client, db_path):
    _yapistir(admin_client, SATIRLAR, TAM)
    assert _say(db_path, "02") == (2, 2)
    dene = _yapistir(admin_client, SATIRLAR[:1], TAM, mode="replace", dry_run=True)
    assert dene["replace_kapsami"] == {"birim": "siparis", "firmalar": ["01"], "kayit_silinen": 2, "kalem_silinen": 3}
    assert _say(db_path) == (4, 5)                                   # kuru: hiçbir şey silinmedi
    j = _yapistir(admin_client, SATIRLAR[:1], TAM, mode="replace")
    assert j["replace_kapsami"]["kayit_silinen"] == 2
    assert _say(db_path, "02") == (2, 2)                             # eski hata: (0, 0) — tüm firmalar silinirdi
    assert _say(db_path, "01") == (1, 1)


def test_h3_merge_yaniti_replace_kapsami_bos(admin_client, db_path):
    j = _yapistir(admin_client, SATIRLAR, TAM)
    assert j["replace_kapsami"] is None


# ── H3 ek: talep / teklif / cari de dosyadaki firma(lar)la sınırlı ─────────

TH = ["Talep No", "Firma Kodu", "Malzeme Kodu", "Malzeme Adı", "Miktar"]
TM = {"req_no": 0, "company_code": 1, "product_code": 2, "product_name": 3, "quantity": 4}
TALEP = [["T-1", "01", "UK-1", "Uyd Urun 1", "2"], ["T-1", "01", "UK-2", "Uyd Urun 2", "3"],
         ["T-2", "02", "UK-3", "Uyd Urun 3", "1"]]
QH = ["Dahili Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Fiyat"]
QM = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "price": 4}
TEKLIF = [["D-1", "01", "Uyd Ted 1", "Uyd Urun 1", "10"], ["D-1", "01", "Uyd Ted 2", "Uyd Urun 1", "11"],
          ["D-2", "02", "Uyd Ted 1", "Uyd Urun 2", "12"]]
LH = ["Firma Kodu", "Cari Kod", "Cari Adı"]
LM = {"company_code": 0, "cari_code": 1, "supplier_name": 2}
CARI = [["01", "C-1", "Uyd Ted 1"], ["01", "C-2", "Uyd Ted 2"], ["02", "C-3", "Uyd Ted 3"]]


def _tablo_say(db_path, tablo, firma):
    c = _db(db_path)
    try:
        return c.execute(f"SELECT COUNT(*) FROM {tablo} t JOIN companies co ON co.id=t.company_id WHERE co.code=?",
                         (firma,)).fetchone()[0]
    finally:
        c.close()


def test_h3_talep_replace_yalniz_dosyadaki_firma(admin_client, db_path):
    _yapistir(admin_client, TALEP, TM, data_type="requisitions", baslik=TH)
    dene = _yapistir(admin_client, TALEP[:1], TM, data_type="requisitions", baslik=TH, mode="replace", dry_run=True)
    assert dene["replace_kapsami"] == {"birim": "talep", "firmalar": ["01"], "kayit_silinen": 1, "kalem_silinen": 2}
    _yapistir(admin_client, TALEP[:1], TM, data_type="requisitions", baslik=TH, mode="replace")
    assert _tablo_say(db_path, "requisitions", "02") == 1              # eski hata: 0 — tüm firmalar silinirdi
    assert _tablo_say(db_path, "requisitions", "01") == 1


def test_h3_cari_replace_yalniz_dosyadaki_firma(admin_client, db_path):
    _yapistir(admin_client, CARI, LM, data_type="ledger", baslik=LH)
    dene = _yapistir(admin_client, CARI[:1], LM, data_type="ledger", baslik=LH, mode="replace", dry_run=True)
    assert dene["replace_kapsami"] == {"birim": "cari", "firmalar": ["01"], "kayit_silinen": 2, "kalem_silinen": None}
    _yapistir(admin_client, CARI[:1], LM, data_type="ledger", baslik=LH, mode="replace")
    assert (_tablo_say(db_path, "ledger_balances", "01"), _tablo_say(db_path, "ledger_balances", "02")) == (1, 1)


def test_h3_teklif_replace_dene_silinecek_sayi_ve_firma(admin_client, db_path):
    _yapistir(admin_client, TEKLIF, QM, data_type="quotes", baslik=QH)
    dene = _yapistir(admin_client, TEKLIF[:1], QM, data_type="quotes", baslik=QH, mode="replace", dry_run=True)
    assert dene["replace_kapsami"] == {"birim": "teklif", "firmalar": ["01"], "kayit_silinen": 2, "kalem_silinen": None}
    _yapistir(admin_client, TEKLIF[:1], QM, data_type="quotes", baslik=QH, mode="replace")
    assert (_tablo_say(db_path, "quotes", "01"), _tablo_say(db_path, "quotes", "02")) == (1, 1)


# ── H3 ek: sunucu tarafı açık onay ──────────────────────────────────────────

def test_h3_replace_onaysiz_400_hicbir_sey_silinmez(admin_client, db_path):
    _yapistir(admin_client, SATIRLAR, TAM)
    j = _yapistir(admin_client, SATIRLAR[:1], TAM, mode="replace", onay=False, beklenen=400)
    assert j["detail"]["alan"] == "replace_onay"
    assert _say(db_path) == (4, 5)
    _yapistir(admin_client, SATIRLAR[:1], TAM, mode="replace", dry_run=True, onay=False)   # kuru çalıştırma onay istemez
    r = admin_client.post("/api/import/apply", files={"file": ("u.csv", _metin(SATIRLAR[:1]).encode(), "text/csv")},
                          data={"data_type": "orders", "mapping_json": __import__("json").dumps(TAM), "mode": "replace",
                                "dry_run": "false", "header_row": "0"})
    assert r.status_code == 400 and r.json()["detail"]["alan"] == "replace_onay"
    assert _say(db_path) == (4, 5)


# ── K2: satır düzeyi kapı ───────────────────────────────────────────────────

BASLIK_G = BASLIK + ["Gelen Miktar"]
TAM_G = dict(TAM, received_qty=13)


def _cok(satir_sayisi=12, kusurat=False):
    """Tamsayı miktar, küsuratlı birim fiyat (kusurat=True: küsuratlı kg miktar, yuvarlak fiyat); tutar = miktar × fiyat;
    gelen miktar ≤ miktar (kısmi teslim her 3. satırda)."""
    out = []
    for i in range(satir_sayisi):
        if kusurat:
            m, f = round(1.25 + i * 0.37, 2), float(40 + 5 * (i % 4))
        else:
            m, f = i % 5 + 1, round(3.17 + i * 1.13, 2)
        gelen = m if i % 3 else round(m / 2, 2)
        tr = lambda x: f"{x:.2f}".replace(".", ",")
        out.append([f"UYD-{100 + i}", "01", "Uyd Ted 1", f"UK-{i}", f"Uyd Urun {i}", "05.01.2026", tr(m), tr(f),
                    tr(round(m * f, 2)), "", "", "", "", tr(gelen)])
    return out


def _kapi(j):
    return {u["olcu"] for u in j["kapi"]["uyarilar"]}


def test_k2_tutarli_dosya_uyarisiz(admin_client):
    j = _yapistir(admin_client, _cok(), TAM_G, dry_run=True)
    assert _kapi(j) == set()
    assert j["kapi"]["satir_denetimi"]["tutarlilik"]["durum"] == "tamam"


def test_k2_miktar_fiyat_yer_degisimi_profilsiz_uyarir_ve_gerekce_ister(admin_client, db_path):
    ters = dict(TAM_G, quantity=TAM["unit_price"], unit_price=TAM["quantity"])
    j = _yapistir(admin_client, _cok(), ters, dry_run=True)
    assert "miktar_fiyat_rolu" in _kapi(j)                           # eski hata: profilsizde uyarı 0
    assert j["kapi"]["gerekce_gerekli"] is True
    _yapistir(admin_client, _cok(), ters, beklenen=400)              # gerekçesiz gerçek yazım reddedilir
    assert _say(db_path) == (0, 0)


def test_k2_tutar_tutmuyor_uyarir(admin_client):
    bozuk = [r[:8] + [str(int(float(r[8].replace(",", ".")) * 3))] + r[9:] for r in _cok()]
    j = _yapistir(admin_client, bozuk, TAM_G, dry_run=True)
    assert "satir_tutarlilik" in _kapi(j)
    t = j["kapi"]["satir_denetimi"]["tutarlilik"]
    assert t["durum"] == "uyari" and t["tutarsiz"] == t["n"] == 12


def test_k2_tutar_eslenmemisse_yapilamadi_der(admin_client):
    esleme = {k: v for k, v in TAM_G.items() if k != "amount_excl_tax"}
    j = _yapistir(admin_client, _cok(), esleme, dry_run=True)
    assert j["kapi"]["satir_denetimi"]["tutarlilik"]["durum"] == "yapilamadi"
    assert "yapılamadı" in j["kapi"]["metin"]


def test_k2_az_iskonto_esigin_altinda_uyarmaz(admin_client):
    """Tek satırda %5 iskonto (12 satırın %8'i) — eşik %10 aşılmaz."""
    s = _cok()
    s[0][8] = f"{float(s[0][8].replace(',', '.')) * 0.95:.2f}".replace(".", ",")
    j = _yapistir(admin_client, s, TAM_G, dry_run=True)
    assert "satir_tutarlilik" not in _kapi(j)
    assert j["kapi"]["satir_denetimi"]["tutarlilik"]["tutarsiz"] == 1


def test_k2_kusuratli_miktar_yuvarlak_fiyat_yanlis_alarm_yok(admin_client):
    """kg/lt: miktar küsuratlı, fiyat yuvarlak — tamsayı sezgisi bunu 'yer değişmiş' sanıyordu (17A ek)."""
    j = _yapistir(admin_client, _cok(kusurat=True), TAM_G, dry_run=True)
    assert _kapi(j) == set(), j["kapi"]["uyarilar"]
    assert j["kapi"]["satir_denetimi"]["rol"]["durum"] == "tamam"


def test_k2_gelen_miktar_yoksa_rol_yapilamadi_der(admin_client):
    """Gelen miktar sütunu dosyada yok → yer değişimi denetlenemez; sessiz değil, kapı metninde yazar."""
    j = _yapistir(admin_client, [r[:13] for r in _cok(kusurat=True)], TAM, dry_run=True)
    assert _kapi(j) == set()
    assert j["kapi"]["satir_denetimi"]["rol"]["durum"] == "yapilamadi"
    assert "denetlenemedi" in j["kapi"]["metin"]


# ── Düşük: sayaçlar tekil sipariş ───────────────────────────────────────────

def test_sayac_bos_db_guncellendi_sifir(admin_client):
    j = _yapistir(admin_client, SATIRLAR, TAM)
    assert (j["inserted"], j["updated"], j["items_inserted"]) == (4, 0, 5)   # eski hata: (4, 1)
    assert j["sayac_birimi"] == "siparis"
    j2 = _yapistir(admin_client, SATIRLAR, TAM)
    assert (j2["inserted"], j2["updated"], j2["items_inserted"]) == (0, 4, 5)
