"""Tur 17 hat 17I — DENETIM-17 bulgularının düzeltmesi. Tüm veri UYDURMA.

1  KRİTİK: para birimi / kur eşlenmeden birleştirme (ekle/güncelle) dövizli KALEMİ "TRY" + boş kurla ezmez (K1 × K7).
2  K4 SQL yolu: kapanmış kalem bekleyen değildir — risk (gecikmiş + yaşlandırma), sipariş süzgeci, tedarikçi gecikmesi.
3  Talep sayacı tekil talep (sipariş sayacıyla aynı sınıf): boş DB'de "güncellendi" 0; kalem ayrı.
4  Analiz ısıtması: sunucu açılışında ve içe aktarma uygulamasından sonra arka planda; kullanıcı isteğiyle yarışmaz.
"""
import sqlite3

import pytest

from tests.test_tur17b_metrik_tanimlari import tohum  # noqa: F401  (K4 fixture'ı: 102 kısmi teslimle kapandı)

# ── 1: kalem para birimi / kuru korunur ─────────────────────────────────────────────────────────────

BASLIK = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Kodu", "Malzeme Adı", "Onay Tarihi", "Miktar",
          "Birim Fiyat", "Tutar", "Para Birimi", "Kur"]
TAM = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_code": 3, "product_name": 4,
       "approval_date": 5, "quantity": 6, "unit_price": 7, "amount_excl_tax": 8, "currency": 9, "exchange_rate": 10}
KURSUZ = {k: v for k, v in TAM.items() if k not in ("currency", "exchange_rate")}      # demo 12kur'un kopyası
SATIRLAR = [
    ["UYD-1", "01", "Uyd Ted 1", "UK-1", "Uyd Urun 1", "05.01.2026", "2", "10", "20", "USD", "30"],
    ["UYD-1", "01", "Uyd Ted 1", "UK-2", "Uyd Urun 2", "05.01.2026", "1", "5", "5", "USD", "30"],
    ["UYD-2", "01", "Uyd Ted 2", "UK-3", "Uyd Urun 3", "06.01.2026", "4", "25", "100", "TRY", ""],
    ["UYD-3", "02", "Uyd Ted 3", "UK-4", "Uyd Urun 4", "07.01.2026", "3", "2", "6", "EUR", "35"],
]
# Beklenen TL harcama (elle): UYD-1 (20+5)×30 = 750 · UYD-2 100 · UYD-3 6×35 = 210 → 1.060


def _yapistir(c, satirlar, esleme, data_type="orders", baslik=None):
    r = c.post("/api/import/paste/apply", json={
        "metin": "".join("\t".join(x) + "\r\n" for x in [baslik or BASLIK] + satirlar), "ilk_satir_baslik": True,
        "data_type": data_type, "mapping": esleme, "mode": "merge", "match_key": "order_no", "dry_run": False,
        "binlik_nokta": False, "gerekce": "", "replace_onay": False})
    assert r.status_code == 200, r.text[:600]
    return r.json()


def _kalemler(db_path):
    c = sqlite3.connect(db_path)
    try:
        return [tuple(r) for r in c.execute(
            "SELECT po.order_no, p.code, oi.currency, oi.exchange_rate, oi.amount_excl_tax FROM order_items oi "
            "JOIN purchase_orders po ON po.id = oi.order_id JOIN products p ON p.id = oi.product_id "
            "ORDER BY po.order_no, p.code")]
    finally:
        c.close()


def _harcama(c):
    r = c.get("/api/analytics/kpis")
    assert r.status_code == 200, r.text
    j = r.json()
    return j["total_spend"], j["basis"]["total_spend"]["non_try_items"], j["basis"]["total_spend"]["missing_rate"]


def test_1_kur_eslenmeden_guncelleme_dovizli_kalemi_korur(admin_client, db_path):
    _yapistir(admin_client, SATIRLAR, TAM)
    once, h0 = _kalemler(db_path), _harcama(admin_client)
    assert h0 == (pytest.approx(1060), 3, 0)
    j = _yapistir(admin_client, [r[:9] + ["", ""] for r in SATIRLAR], KURSUZ, baslik=BASLIK[:9] + ["x", "y"])
    assert j["items_alan_korunamadi"] == 0
    assert _kalemler(db_path) == once                  # eski hata: USD/EUR kalem 'TRY' + kur None
    assert _harcama(admin_client) == h0                # eski hata: 750 + 210 TL yerine 25 + 6 → harcama sessizce düştü


def test_1_para_birimi_eslenmis_kur_eslenmemis_kur_bugunku_kuralla(admin_client, db_path):
    """Kaynak kuralı başlıktakiyle aynı: para birimi eşlenmişse kur KORUNMAZ, T17C kuralıyla hesaplanır (boş)."""
    _yapistir(admin_client, SATIRLAR, TAM)
    esl = {k: v for k, v in TAM.items() if k != "exchange_rate"}
    _yapistir(admin_client, SATIRLAR, esl)
    k = {(r[0], r[1]): r for r in _kalemler(db_path)}
    assert k[("UYD-1", "UK-1")][2:4] == ("USD", None)


def test_1_yeni_kalem_eski_eslesmesi_yoksa_varsayilan_ve_sayilir(admin_client, db_path):
    """Eski kalemle eşleşmeyen YENİ kalem bugünkü varsayılanı alır (TRY) — sessiz değil: items_alan_korunamadi."""
    _yapistir(admin_client, SATIRLAR[:2], TAM)
    yeni = [["UYD-1", "01", "Uyd Ted 1", "UK-9", "Uyd Urun 9", "05.01.2026", "1", "7", "7"],
            ["UYD-1", "01", "Uyd Ted 1", "UK-8", "Uyd Urun 8", "05.01.2026", "1", "8", "8"]]
    j = _yapistir(admin_client, yeni, KURSUZ, baslik=BASLIK[:9])
    assert j["items_alan_korunamadi"] == 2
    assert [r[2:4] for r in _kalemler(db_path)] == [("TRY", None), ("TRY", None)]


def test_1_kalem_kaynak_tablosu_yazilan_her_kalem_sutununu_kapsar():
    """Aynı sınıfın detektörü: kalem satırına dosyadan yazılan HER sütunun KALEM_KAYNAK'ta kaynağı olmalı; yoksa K1
    koruması o sütunda çalışmaz (17I: currency/exchange_rate eksikti). Kimlik (order_id) ve extra (ayrıca birleşir) hariç."""
    import inspect
    import re
    from app.services import importer
    kaynak = inspect.getsource(importer._import_order_row)
    govde = kaynak[kaynak.index("item_data = {"):kaynak.index("keys = list(item_data.keys())")]
    yazilan = set(re.findall(r'^\s*"(\w+)":', govde, re.M)) | set(re.findall(r'item_data\["(\w+)"\]\s*=', govde))
    eksik = yazilan - set(importer.KALEM_KAYNAK) - {"order_id", "extra"}
    assert not eksik, eksik


# ── 2: K4 SQL yolu — kapanmış kalem bekleyen değil ──────────────────────────────────────────────────
# tohum: veri tarihi 2026-06-30. Bekleyen adayları: 102 (Kısmen, KAPANDI) · 103 (Hiç, açık, U-2) · 106 (Hiç, açık, U-5)
# · 105/107 iptal. Doğru: bekleyen kalem 103 + 106 = 2; 102 sayılırsa 3.

def _get(c, yol, **q):
    r = c.get(yol, params=q)
    assert r.status_code == 200, r.text
    return r.json()


def test_2_risk_gecikmis_ve_yaslandirma_kapanmisi_saymaz(tohum, admin_client):  # noqa: F811
    eski = _get(admin_client, "/api/analytics/risk")["basis"]["old_pending_orders"]
    assert (eski["item_count"], eski["order_count"]) == (2, 2)          # 102 kapandi → sayılmaz
    firmalar = _get(admin_client, "/api/analytics/firm-discipline")     # yaşlandırma kovaları (BEKLEYEN_KALEM)
    assert sum(f["pending_count"] for f in firmalar) == 2


def test_2_siparis_gecikmis_suzgeci_kapanmis_kalemli_siparisi_almaz(tohum, admin_client, db_path):  # noqa: F811
    c = sqlite3.connect(db_path)          # U-2'nin açık kalemini kapat: U-2'de yalnız kapanmış eksik kalem kalır
    c.execute("UPDATE order_items SET line_status='kapandi', delivery_status='Kısmen' WHERE id=103")
    c.commit()
    c.close()
    d = _get(admin_client, "/api/orders/", gecikmis="true")
    nolar = sorted(x["order_no"] for x in d["data"])
    assert nolar == ["U-5"]                                             # U-2 (yalnız kapanmış kalem) değil
    ted = _get(admin_client, "/api/suppliers/", page=1, page_size=50, ozet="true")
    gec = {x["name"]: x["risk"]["delayed_orders"] for x in ted["data"]}
    assert gec == {"Uyd Tedarik A": 1, "Uyd Tedarik B": 0}              # B'nin tek siparişi U-2 (kapanmış) → 0


def test_2_hepsi_kapaninca_gecikmis_ve_tedarikci_bekleyen_yok(tohum, admin_client, db_path):  # noqa: F811
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET line_status='kapandi', delivery_status='Kısmen' WHERE id IN (103, 106)")
    c.commit()
    c.close()
    eski = _get(admin_client, "/api/analytics/risk")["basis"]["old_pending_orders"]
    assert (eski["item_count"], eski["order_count"]) == (0, 0)          # hepsi kapandı → gecikmiş yok


# ── 3: talep sayacı tekil talep ─────────────────────────────────────────────────────────────────────

T_BASLIK = ["Talep No", "Firma Kodu", "Malzeme Kodu", "Malzeme Adı", "Miktar"]
T_ESL = {"req_no": 0, "company_code": 1, "product_code": 2, "product_name": 3, "quantity": 4}
T_SATIR = [["UT-1", "01", "UK-1", "Uyd Urun 1", "2"], ["UT-1", "01", "UK-2", "Uyd Urun 2", "3"],
           ["UT-1", "01", "UK-3", "Uyd Urun 3", "1"], ["UT-2", "01", "UK-1", "Uyd Urun 1", "4"]]


def test_3_talep_sayaci_bos_db_guncellendi_sifir(admin_client):
    j = _yapistir(admin_client, T_SATIR, T_ESL, data_type="requisitions", baslik=T_BASLIK)
    assert (j["inserted"], j["updated"], j["sayac_birimi"]) == (2, 0, "talep")      # eski hata: (2, 2) satır başı
    assert (j["req_items_inserted"], j["req_items_deleted"]) == (4, 0)
    j2 = _yapistir(admin_client, T_SATIR, T_ESL, data_type="requisitions", baslik=T_BASLIK)
    assert (j2["inserted"], j2["updated"], j2["req_items_inserted"], j2["req_items_deleted"]) == (0, 2, 4, 4)


# ── 4: analiz ısıtması (sunucu açılışı + uygulama sonrası), kullanıcı isteğiyle yarışmaz ──────────────

def _sayac(monkeypatch, modul, ad, sayac):
    gercek = getattr(modul, ad)

    def sar(*a, **k):
        sayac[ad] = sayac.get(ad, 0) + 1
        return gercek(*a, **k)
    monkeypatch.setattr(modul, ad, sar)


def test_4_uygulama_sonrasi_isitilir_ve_ilk_istek_hesaplamaz(admin_client, db_path, monkeypatch):
    import app.routers.import_ as imp
    from app.routers import analiz_ekranlari as ae, analytics as an
    from app.services import bulgular as bul
    monkeypatch.setattr(imp, "ANALIZ_ISITMA", True)
    basla = []
    gercek = imp.analiz_isit_baslat
    monkeypatch.setattr(imp, "analiz_isit_baslat", lambda gecikme=0.2: basla.append(gercek(gecikme)) or basla[-1])
    _yapistir(admin_client, SATIRLAR, TAM)
    assert len(basla) == 1 and basla[0] is not None          # gerçek uygulama ısıtmayı tetikledi
    basla[0].join(60)
    assert not basla[0].is_alive()
    sayac = {}
    for m, ad in ((an, "_risk_hesapla"), (ae, "_ozet_ek_hesapla"), (bul, "_hesapla")):
        _sayac(monkeypatch, m, ad, sayac)
    for yol in ("/api/analytics/risk", "/api/analiz/ozet-ek", "/api/bulgular/"):
        assert admin_client.get(yol).status_code == 200
    assert sayac == {}          # anahtar kullanıcının ilk isteğiyle aynı → hesap ısıtmadan geldi (yeniden kurulmadı)


def test_4_kuru_calistirma_isitmaz(admin_client, monkeypatch):
    import app.routers.import_ as imp
    basla = []
    monkeypatch.setattr(imp, "analiz_isit_baslat", lambda *a, **k: basla.append(1))
    r = admin_client.post("/api/import/paste/apply", json={
        "metin": "".join("\t".join(x) + "\r\n" for x in [BASLIK] + SATIRLAR), "ilk_satir_baslik": True,
        "data_type": "orders", "mapping": TAM, "mode": "merge", "match_key": "order_no", "dry_run": True,
        "binlik_nokta": False, "gerekce": "", "replace_onay": False})
    assert r.status_code == 200 and basla == []


def test_4_sunucu_acilisinda_isitma_baslar(db_path, monkeypatch):
    from fastapi.testclient import TestClient
    import app.routers.import_ as imp
    from app.main import app
    basla = []
    monkeypatch.setattr(imp, "analiz_isit_baslat", lambda *a, **k: basla.append(1))
    with TestClient(app):
        assert basla == [1]


def test_4_uygulama_baslarsa_isitma_durur(admin_client, db_path, monkeypatch):
    """17G iptal deseni: aşamalar arasında uygulama başladıysa kalan aşamalar ÇALIŞMAZ; yeni ısıtma eskisini durdurur."""
    import app.routers.import_ as imp
    monkeypatch.setattr(imp, "ANALIZ_ISITMA", True)
    kosan = []

    def uygulama_basladi():
        kosan.append("1")
        with imp._UYGULAMA_KILIT:
            imp._UYGULAMA["nesil"] += 1            # /apply bağımlılığı _uygulama_izi'nin yaptığı
    monkeypatch.setattr(imp, "_analiz_isitma_adimlari", lambda: (uygulama_basladi, lambda: kosan.append("2")))
    t = imp.analiz_isit_baslat(0.0)
    t.join(30)
    assert kosan == ["1"]
    # uygulama sürerken ısıtma başlamaz; yeni ısıtma istenince eskisi bekleme sırasında vazgeçer
    kosan.clear()
    monkeypatch.setattr(imp, "_analiz_isitma_adimlari", lambda: (lambda: kosan.append("x"),))
    with imp._UYGULAMA_KILIT:
        imp._UYGULAMA["etkin"] += 1
    try:
        eski = imp.analiz_isit_baslat(0.0)
        yeni = imp.analiz_isit_baslat(0.0)
        eski.join(30)
        assert not eski.is_alive() and kosan == []
    finally:
        with imp._UYGULAMA_KILIT:
            imp._UYGULAMA["etkin"] -= 1
    yeni.join(30)
    assert kosan == ["x"]                              # uygulama bitince yalnız EN YENİ ısıtma bir kez koştu
