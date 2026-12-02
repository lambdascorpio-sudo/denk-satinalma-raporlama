"""Tur 37-G — kalem süzgeci her yerde aynı küme (fixture uydurma; gerçek ad yok).

Kalem düzeyi alan süzgeci (kategori, birim, teslim/fatura durumu, kalem/ürün serbest alanı) YALNIZ eşleşen kalemleri
sayar — Özet toplamı = Pareto = tedarikçi listesi = ürün listesi = kategori/tedarikçi harcaması = aylık trend.
Sipariş düzeyi süzgeçte (ve süzgeçsiz) tüm uçlar ESKİSİYLE birebir: eski davranış `po_filter`'ın `kalem` bağımsız
değişkeni yok sayılarak üretilir (önce/sonra karşılaştırması, uç listesi uygulamanın rotalarından taranır).
Detektör: `po_filter` çağıran ve kalem (`order_items`) toplayan her fonksiyon kalem kapsamını verir ya da gerekçeli
istisna listesindedir — yeni uç/yeni sorgu bu kuralı atlarsa test kırmızı.
"""
import ast
import json
import pathlib
import sqlite3
import sys

import pytest

A, B = 1, 2


def _seed(db_path):
    """Sipariş 2 KARMA: kalem 2 (kat 12, OK, AD) + kalem 3 (kat 20, EKSIK, KG). Kalem süzgecinin sipariş düzeyine
    çevrildiği hata (siparişin tüm kalemleri) her uçta görünür olur. Sipariş 4 KALEMSİZ başlık (evrak PO2)."""
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Firma A'), ({B}, 'B02', 'Firma B');
        INSERT INTO suppliers(id, name) VALUES (1, 'Ted Bir'), (2, 'Ted Iki'), (3, 'Ted Uc');
        INSERT INTO product_categories(id, name, parent_id) VALUES
            (10, 'Kok Grup', NULL), (11, 'Alt Bir', 10), (12, 'Alt Iki', 10), (20, 'Baska Kok', NULL);
        INSERT INTO products(id, code, name, category_id) VALUES
            (1, 'U1', 'Urun Bir', 11), (2, 'U2', 'Urun Iki', 12), (5, 'U5', 'Urun Bes', 20);
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_date, currency,
                                    exchange_rate, order_type, buyer) VALUES
            (1, 'S-1', {A}, 1, '2026-01-10', '2026-01-09', 'TRY', 1.0, 'PO1', 'Alici Bir'),
            (2, 'S-2', {A}, 2, '2026-02-10', '2026-02-09', 'TRY', 1.0, 'PO1', 'Alici Bir'),
            (3, 'S-3', {A}, 3, '2026-03-10', '2026-03-09', 'TRY', 1.0, 'PO2', 'Alici Iki'),
            (4, 'S-4', {A}, 3, '2026-03-12', '2026-03-11', 'TRY', 1.0, 'PO2', 'Alici Iki'),
            (7, 'S-7', {B}, 1, '2026-01-15', '2026-01-14', 'TRY', 1.0, 'PO1', 'Alici Iki');
        INSERT INTO order_items(id, order_id, product_id, amount_excl_tax, quantity, unit, delivery_status,
                                stock_entry_date) VALUES
            (1, 1, 1, 100, 1, 'AD', 'OK', '2026-01-20'), (2, 2, 2, 200, 2, 'AD', 'OK', '2026-02-20'),
            (3, 2, 5, 50, 5, 'KG', 'EKSIK', '2026-02-25'), (4, 3, 5, 300, 3, 'KG', 'OK', '2026-03-20'),
            (7, 7, 1, 700, 7, 'AD', 'OK', '2026-01-25');
    """)
    c.commit()
    c.close()


@pytest.fixture
def ac(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _get(c, yol, **p):
    from app.services.analytics import icgoru as I
    I.onbellek_temizle()
    r = c.get(yol, params=p)
    assert r.status_code == 200, (yol, r.text[:300])
    return r


def _bas(r):
    return json.loads(r.headers.get("X-Basis") or "{}")


def _top(xs):
    return sum(x for x in xs if x is not None)


# Uç → kur çevrimli toplam harcama (TL). Yeni toplam gösteren uç buraya eklenir.
TOPLAMLAR = {
    "ozet_kpis": lambda c, f: _get(c, "/api/analytics/kpis", f=f).json()["total_spend"],
    "aylik_trend": lambda c, f: _top(x["total_spend"] for x in _get(c, "/api/analytics/monthly-trend", f=f).json()),
    "pareto": lambda c, f: _bas(_get(c, "/api/analytics/pareto", f=f))["spend_total"],
    "pareto_liste": lambda c, f: _top(x["total_spend"] for x in _get(c, "/api/analytics/pareto", f=f).json()),
    "kategori_harcama": lambda c, f: _top(x["total_spend"] for x in
                                          _get(c, "/api/analytics/category-spend", f=f).json()),
    "tedarikci_harcama": lambda c, f: _top(x["total_spend"] for x in
                                           _get(c, "/api/analytics/supplier-spend", f=f, top=1000).json()),
    "tedarikci_listesi": lambda c, f: _top(x["total_spend"] for x in
                                           _get(c, "/api/suppliers/", f=f, page_size=1000).json()["data"]),
    "urun_listesi": lambda c, f: _get(c, "/api/products/", f=f, page_size=1000).json()["basis"]["spend_total_try"],
    "kirilim_firma": lambda c, f: _top(x["value"] for x in
                                       _get(c, "/api/analytics/breakdown", f=f, dim="firma").json()["rows"]),
    "kirilim_kategori": lambda c, f: _top(x["value"] for x in
                                          _get(c, "/api/analytics/breakdown", f=f, dim="kategori").json()["rows"]),
    "sankey": lambda c, f: _top(x["value"] for x in _get(c, "/api/analytics/sankey", f=f).json()),
    # Tur 37-H: 37-G KALAN modülleri (analiz ekranları, ürün karşılaştırma, rapor motoru, ekip)
    "analiz_portfoy": lambda c, f: _get(c, "/api/analiz/portfoy", f=f).json()["ozet"]["genel_toplam_try"],
    "analiz_nakit_doviz": lambda c, f: _top(x["tutar_try"] for x in
                                            _get(c, "/api/analiz/nakit", f=f).json()["doviz"]["satirlar"]),
    "analiz_ozet_ek_doviz": lambda c, f: _top(x["tutar_try"] for x in
                                              _get(c, "/api/analiz/ozet-ek", f=f).json()["doviz"]["satirlar"]),
    "karsilastir_urun": lambda c, f: _top(h["deger"] for s in _get(c, "/api/karsilastir/urun", f=f, id=[1, 2, 5])
                                          .json()["satirlar"] if s.get("anahtar") == "harcama_try"
                                          for h in s["degerler"]),
    "rapor_motoru": lambda c, f: _get(c, "/api/raporlar/calistir", tanim=json.dumps(
        {"taban": "firma", "olculer": ["harcama"], "suzgec": {"f": [f]}})).json()["toplam"]["degerler"]["harcama"],
    "ekip_hacim": lambda c, f: _get(c, "/api/ekip/ozet", f=f, rol="satinalmaci").json()["ekip"]["hacim_tutar_tl"],
    # Tur 37-K (KAPI karar 1): Süreç ve uyum bantları (uyum._kalemler) aynı kalem kümesini sayar
    "surec_uyum_bantlar": lambda c, f: _get(c, "/api/analytics/uyum", f=f).json()["bantlar"]["toplam"]["harcama_try"],
}


@pytest.mark.parametrize("f, beklenen", [
    ("kategori:20", 350.0),          # kalem 3 (50) + kalem 4 (300); sipariş 2'nin kat 12 kalemi (200) DIŞARIDA
    ("kategori:12", 200.0),          # kalem 2; aynı siparişin kat 20 kalemi (50) DIŞARIDA
    ("kategori_agaci:10", 1000.0),   # kalem 1 + 2 + 7
    ("birim:KG", 350.0),
    ("teslim_durumu:EKSIK", 50.0),
])
@pytest.mark.parametrize("uc", sorted(TOPLAMLAR))
def test_kalem_suzgeci_tum_uclarda_ayni_toplam(ac, uc, f, beklenen):
    assert TOPLAMLAR[uc](ac, f) == pytest.approx(beklenen), uc


@pytest.mark.parametrize("f, kalem, siparis", [
    ("kategori:20", 2, 2), ("kategori:12", 1, 1), ("kategori_agaci:10", 3, 3), ("birim:KG", 2, 2),
    ("teslim_durumu:EKSIK", 1, 1),
])
def test_surec_uyum_kalem_kapsamli(ac, f, kalem, siparis):
    """Tur 37-K (KAPI karar 1): Süreç ve uyum yalnız EŞLEŞEN kalemleri sayar — sipariş 2'nin süzgece uymayan kalemi
    kalem sayısına ve sipariş tutarına girmez (eski: siparişin tüm kalemleri)."""
    b = _get(ac, "/api/analytics/uyum", f=f).json()["basis"]
    assert (b["kalem"], b["siparis"]) == (kalem, siparis)


def test_icgoru_varlik_sayfalari_yalniz_f_ile_suzer(ac):
    """Tur 37-K (KAPI karar 4): içgörü varlık sayfaları kapsamı yalnız `?f=` verilince de açar (yıl/firma şartı yok;
    tedarikçi/ürün çekmecesiyle aynı kural). Süzgeçsiz yanıt eskisiyle aynı: kapsam alanı eklenmez."""
    assert _get(ac, "/api/icgoru/urun/5", f="kategori:12").json()["basis"]["order_items"] == 0
    u = _get(ac, "/api/icgoru/urun/5", f="kategori:20").json()
    assert u["basis"]["order_items"] == 2 and "kapsam" in u["basis"]
    assert _get(ac, "/api/icgoru/urun/5", f="evrak_tipi:PO2").json()["basis"]["order_items"] == 1
    assert "kapsam" not in _get(ac, "/api/icgoru/urun/5").json()["basis"]
    t = _get(ac, "/api/icgoru/tedarikci/2", f="kategori:20").json()
    h = next(x for x in t["items"] if x["key"] == "harcama")
    assert h["value"] == pytest.approx(50)
    t = _get(ac, "/api/icgoru/tedarikci/2", f="kategori:20", year=2026).json()
    assert next(x for x in t["items"] if x["key"] == "harcama")["value"] == pytest.approx(50)


@pytest.mark.parametrize("f", ["kategori:20", "kategori_agaci:10", "birim:", "evrak_tipi:PO1", None])
@pytest.mark.parametrize("ek", [{}, {"supplier_id": 2}, {"year": 2026, "company_id": A}, {"secim": "tedarikci:2"}])
def test_urun_listesi_tek_mekanizma_birebir(ac, monkeypatch, f, ek):
    """Tur 37-K (KAPI karar 5): products._kalem_kapsami tek mekanizma (po_filter(kalem="oi")) — sonuç eski iki parçalı
    kurulumla (po_filter + kalem_suzgec_sql) bayt bayt aynı."""
    from app.filters import kalem_suzgec_sql, po_filter
    from app.routers import products as P
    from app.services.analytics import icgoru as I

    def yanit():
        I.onbellek_temizle()
        r = ac.get("/api/products/", params={"page_size": 1000, **ek, **({"f": f} if f else {})})
        return r.status_code, r.content
    sonra = yanit()

    def eski(year, company_id, aralik=None):   # Tur 39 U2: tarih aralığı imzası (aralıksız istekte None)
        flt, fp = po_filter(year, company_id, aralik=aralik)
        kf, kp = kalem_suzgec_sql()
        return flt + kf, list(fp) + kp
    monkeypatch.setattr(P, "_kalem_kapsami", eski)
    assert yanit() == sonra


def test_urun_listesi_kalem_suzgec_sql_kopyasi_yok():
    """Tur 37-K: ürün listesi kalem kapsamını yalnız po_filter(kalem=) ile kurar (ikinci yol yok)."""
    assert "kalem_suzgec_sql" not in (KOK / "app/routers/products.py").read_text(encoding="utf-8")


def test_icgoru_dizini_kalem_kapsamli(ac):
    """Tur 37-H: içgörü kapsam dizini (_Veri) kalem süzgecinde yalnız EŞLEŞEN kalemi alır — ürün 5'in sipariş 2'deki
    kalemi (kat 20) kategori:12 süzgecinde DIŞARIDA (eski: siparişin tüm kalemleri)."""
    u = _get(ac, "/api/icgoru/urun/5", f="kategori:12", year=2026).json()
    assert u["basis"]["order_items"] == 0
    u = _get(ac, "/api/icgoru/urun/5", f="kategori:20", year=2026).json()
    assert u["basis"]["order_items"] == 2


def test_tedarikci_cekmecesi_yalniz_f_ile_suzer(ac):
    """Tur 37-H (37-G madde 4'ün ikizi): tedarikçi çekmecesi alan süzgecini yalnız `?f=` verilince de uygular."""
    d = _get(ac, "/api/suppliers/2", f="kategori:20").json()
    assert d["total_spend"] == pytest.approx(50)
    u = _get(ac, "/api/suppliers/2/urunler", f="kategori:20").json()
    assert [x["product_id"] for x in u["data"]] == [5]
    assert _get(ac, "/api/suppliers/2").json()["total_spend"] == pytest.approx(250)   # süzgeçsiz: tüm dönem


def test_ozet_siparis_sayisi_ve_otif_kalem_kapsamli(ac):
    k = _get(ac, "/api/analytics/kpis", f="kategori:12").json()
    assert k["order_count"] == 1                     # sipariş 2 (eşleşen kalemi olan sipariş)
    assert k["otif_pct"] == pytest.approx(100.0)     # yalnız kalem 2 (OK); kalem 3 (EKSIK) dışarıda
    assert k["basis"]["item_count"] == 1
    assert k["hhi"] == pytest.approx(10000.0)        # tek tedarikçi (Ted Iki) → tam yoğunlaşma
    k = _get(ac, "/api/analytics/kpis", f="kategori:20").json()
    assert k["order_count"] == 2 and k["basis"]["item_count"] == 2
    assert k["otif_pct"] == pytest.approx(50.0)
    assert k["hhi"] == pytest.approx((50 / 350 * 100) ** 2 + (300 / 350 * 100) ** 2, abs=0.1)


def test_tedarikci_cekmecesi_kalem_kapsamli(ac):
    # çekmece süzgeci yıl/firma verilince uygulanır (Tur 22-D kuralı); kalem süzgeci yalnız eşleşen kalem
    d = _get(ac, "/api/suppliers/2", f="kategori:20", year=2026).json()
    assert d["total_spend"] == pytest.approx(50)     # Ted Iki: yalnız kalem 3; kalem 2 (kat 12) DIŞARIDA
    assert _top(r["total_spend"] for r in d["company_breakdown"]) == pytest.approx(50)
    u = _get(ac, "/api/suppliers/2/urunler", f="kategori:20", year=2026).json()
    assert [x["product_id"] for x in u["data"]] == [5]


def test_urun_cekmecesi_yalniz_f_ile_suzer(ac):
    """Madde 4: ürün çekmecesi alan süzgecini yalnız `?f=` verilince de uygular (yıl/firma şartı yok)."""
    tum = _get(ac, "/api/analytics/product/5").json()
    suz = _get(ac, "/api/analytics/product/5", f="evrak_tipi:PO2").json()
    assert json.dumps(tum, sort_keys=True) != json.dumps(suz, sort_keys=True)
    sip = _get(ac, "/api/analytics/product/5/siparisler", f="evrak_tipi:PO2").json()
    assert {s["order_no"] for s in sip["data"]} == {"S-3"}


# ── Önce/sonra: sipariş düzeyi süzgeçte ve süzgeçsiz TÜM uçlar eskisiyle birebir ────────────────────────────────

def _uclar():
    from app.main import app
    ok = ("/api/analytics/", "/api/suppliers", "/api/products", "/api/icgoru", "/api/bulgular", "/api/analiz",
          "/api/ekip", "/api/raporlar")
    out = []
    for r in app.routes:
        yol = getattr(r, "path", "")
        if "GET" in getattr(r, "methods", set()) and "{" not in yol and yol.startswith(ok) \
                and "yonetici" not in yol and "activity-feed" not in yol and "excel" not in yol:
            out.append(yol)
    return sorted(set(out))


def _eski_po_filter(monkeypatch):
    """Eski davranış: `kalem` kapsamı yok sayılır (Tur 37-G öncesi)."""
    import app.filters as F
    asil = F.po_filter

    def eski(*a, kalem=None, **k):
        return asil(*a, **k)
    for ad, mod in list(sys.modules.items()):
        if ad.startswith("app") and getattr(mod, "po_filter", None) is asil:
            monkeypatch.setattr(mod, "po_filter", eski)


def _yanit(c, yol, f):
    from app.services.analytics import icgoru as I
    I.onbellek_temizle()
    r = c.get(yol, params={"f": f} if f else {})
    return r.status_code, r.content, r.headers.get("X-Basis")


@pytest.mark.parametrize("f", ["evrak_tipi:PO1", None])
def test_siparis_duzeyi_suzgecte_uclar_eskisiyle_birebir(ac, monkeypatch, f):
    uclar = _uclar()
    assert len(uclar) > 20, uclar                      # tarama gerçekten uç buldu
    sonra = {u: _yanit(ac, u, f) for u in uclar}
    _eski_po_filter(monkeypatch)
    farkli = [u for u in uclar if _yanit(ac, u, f) != sonra[u]]
    assert farkli == []


@pytest.mark.parametrize("f", ["kategori:20", "birim:", "kategori_agaci:10"])
def test_kalem_suzgecinde_tum_uclar_calisir(ac, f):
    """Kalem kapsamı her uçta geçerli SQL (takma ad yanlışı 500 verir); "(boş)" kovası dahil."""
    from app.services.analytics import icgoru as I
    bozuk = []
    for u in _uclar():
        I.onbellek_temizle()
        r = ac.get(u, params={"f": f})
        if r.status_code >= 500:
            bozuk.append((u, r.status_code))
    assert bozuk == []


def test_kalem_suzgecinde_uclar_degisir_kanit(ac, monkeypatch):
    """Karşı kanıt: kalem süzgecinde eski davranış Özet'i şişirir (testin kendisi kör değil)."""
    sonra = _yanit(ac, "/api/analytics/kpis", "kategori:12")
    _eski_po_filter(monkeypatch)
    assert _yanit(ac, "/api/analytics/kpis", "kategori:12") != sonra


# ── Detektör: po_filter + order_items toplayan fonksiyon kalem kapsamını vermeli ─────────────────────────────────

# Gerekçeli istisnalar (dosya:fonksiyon → neden). "37-G KALAN" Tur 37-H'de, "37-H AÇIK" Tur 37-K'da KAPI kararıyla
# kapandı (uyum._kalemler kalem kapsamlı; değer listesi ve doluluk ölçüleri KALICI İSTİSNA). Açık iş istisnası yok
# (test_istisnada_acik_is_yok). Yeni giriş KAPI kararı ister. Bilinçli sipariş düzeyi çağrı `kalem=None` yazar (karar görünür).
ISTISNA = {
    "app/routers/quotes.py:_suzgece_uyan_talepler": "talep seçimi (sipariş → talep bağı); kalem tutarı toplamaz",
    "app/routers/secim.py:toplu_analiz": "seçim kapsamı: seçimde alan süzgeci uygulanmaz (po_filter) → kalem koşulu boş",
    # KALICI İSTİSNA (Tur 37-K KAPI kararı): toplam değil — seçim/veri kalitesi ölçüsü; kalem kümesi daraltılmaz
    "app/routers/filters.py:list_values": "KALICI İSTİSNA — süzgeç değer listesi: seçim içindir, toplam değil; değer "
                                          "başına SİPARİŞ sayar (diğer süzgeçler sipariş düzeyinde daraltır)",
    "app/services/capabilities.py:_olc_ozel": "KALICI İSTİSNA — özel ölçü 'kalem_birim' doluluğu veri kalitesi "
                                              "ölçüsüdür, toplam değil (base_filter)",
}
KOK = pathlib.Path(__file__).resolve().parent.parent


SUZGEC_URETENLER = ("po_filter", "siparis_suzgeci")    # Tur 37-H: sarmalayıcı da süzgeç üretir (kalem= bağımsız değişkeni)
KALEM_ISARETI = ("kalem_suzgec_sql", "kalem_kapsami(")
_FONK = (ast.FunctionDef, ast.AsyncFunctionDef)


def _cagri_adi(dugum):
    return getattr(dugum.func, "id", getattr(dugum.func, "attr", None)) if isinstance(dugum, ast.Call) else None


def _kapsamsiz_cagri(dugum, ek=frozenset()) -> bool:
    """Süzgeç üreten çağrı (`po_filter` / `siparis_suzgeci` / kapsamsız süzgeç DÖNDÜREN yardımcı `ek`) kalem kapsamı
    vermiyor ve alan süzgecini kapatmıyor (`alanlar=()` değil) mu?"""
    ad = _cagri_adi(dugum)
    if ad not in SUZGEC_URETENLER and ad not in ek:
        return False
    kw = {k.arg: k.value for k in dugum.keywords}
    if "kalem" in kw:
        return False
    a = kw.get("alanlar")
    return not (isinstance(a, ast.Tuple) and not a.elts)


def _kendi(dugum):
    """Fonksiyonun KENDİ düğümleri (iç içe fonksiyonlar hariç — onlar ayrı fonksiyon olarak taranır)."""
    ic = {id(d) for f in ast.walk(dugum) if f is not dugum and isinstance(f, _FONK) for d in ast.walk(f)}
    return [d for d in ast.walk(dugum) if id(d) not in ic]


def _adlar(hedef):
    """Atama hedefinden adlar ve öznitelik adları: `flt, fp = …` → {flt, fp}; `self.po_flt = …` → öznitelik {po_flt}."""
    adlar, oz = set(), set()
    for d in ast.walk(hedef):
        if isinstance(d, ast.Name):
            adlar.add(d.id)
        elif isinstance(d, ast.Attribute):
            oz.add(d.attr)
    return adlar, oz


class _Dizin:
    """Uygulamanın tüm modülleri: tanım adı → düğümler. Kalem okuma = kaynakta `order_items` ya da kalem satırı içeren
    modül sabitine (`_KALEM_SQL`, `_BD_FROM`) başvuru."""

    def __init__(self, kaynaklar=None):
        """`kaynaklar`: [(göreli yol, kaynak)] — verilmezse uygulamanın tüm modülleri (testte uydurma modül verilir)."""
        if kaynaklar is None:
            kaynaklar = [(d.relative_to(KOK).as_posix(), d.read_text(encoding="utf-8"))
                         for d in sorted((KOK / "app").rglob("*.py"))]
        self.moduller = []
        sabit_kaynak = {}
        for goreli, kaynak in kaynaklar:
            agac = ast.parse(kaynak)
            self.moduller.append((goreli, kaynak, agac))
            for d in agac.body:
                if isinstance(d, (ast.Assign, ast.AnnAssign)):
                    for h in (d.targets if isinstance(d, ast.Assign) else [d.target]):
                        for a in _adlar(h)[0]:
                            sabit_kaynak[a] = ast.get_source_segment(kaynak, d) or ""
        self.kalem_sabiti = {a for a, g in sabit_kaynak.items() if "order_items" in g}
        self.tanim = {}
        self.kaynak = {}
        for _, kaynak, agac in self.moduller:
            for d in ast.walk(agac):
                if isinstance(d, _FONK + (ast.ClassDef,)):
                    self.tanim.setdefault(d.name, []).append(d)
                    self.kaynak[id(d)] = kaynak

    def kalem_okur(self, dugumler, metin) -> bool:
        """Kalem satırı okuyor ve kalem koşulunu kendisi eklemiyor mu?"""
        if any(i in metin for i in KALEM_ISARETI):
            return False
        return "order_items" in metin or any(
            (isinstance(x, ast.Name) and x.id in self.kalem_sabiti) or
            (isinstance(x, ast.Attribute) and x.attr in self.kalem_sabiti) for x in dugumler)

    def tanim_kalem_okur(self, ad, kaynak) -> bool:
        """Çağrılan tanım kalem okuyor mu? Aynı modülde bu adla tanım varsa yalnız o (yerel ad önceliklidir)."""
        adaylar = self.tanim.get(ad, [])
        yerel = [d for d in adaylar if self.kaynak[id(d)] is kaynak]
        return any(self.kalem_okur(list(ast.walk(d)), ast.get_source_segment(self.kaynak[id(d)], d) or "")
                   for d in (yerel or adaylar))


def _suzgec_ifadesi(x, kps, kirli) -> bool:
    """İfade süzgecin KENDİSİ mi (çağrı, ona atanan ad, `flt + ek`, `(flt, fp)`)? Süzgeçle hesaplanmış SONUÇ değil."""
    if x is None:
        return False
    if any(x is k for k in kps) or (isinstance(x, ast.Name) and x.id in kirli):
        return True
    if isinstance(x, ast.BinOp):
        return _suzgec_ifadesi(x.left, kps, kirli) or _suzgec_ifadesi(x.right, kps, kirli)
    if isinstance(x, (ast.Tuple, ast.List)):
        return any(_suzgec_ifadesi(e, kps, kirli) for e in x.elts)
    return False


def _ihlaller(kaynaklar=None):
    """Detektör (Tur 37-G; 37-H'de genişledi): kalem satırı okuyan yerde kalem kapsamsız süzgeç. Dört yol —
    1) kapsamsız süzgeç (po_filter / siparis_suzgeci) + aynı fonksiyonda kalem okuma;
    2) kapsamsız süzgeç (ya da ona atanan ad) bir fonksiyona/sınıfa (uygulamanın HERHANGİ modülünde) bağımsız değişken
       olarak geçer ve o tanım kalem okur (süzgeci parametre alıp kalemi BAŞKA fonksiyonda okuyan yardımcı);
    3) kapsamsız süzgeç bir özniteliğe yazılır (`self.po_flt`) ve modülde o özniteliği okuyan fonksiyon kalem okur;
    4) kapsamsız süzgeci DÖNDÜREN yardımcı süzgeç üreticisi sayılır (yollar 1–3 onun için de).
    Kalem koşulunu kalem_suzgec_sql / kalem_kapsami ile kendisi ekleyen tanım geçer; bilinçli sipariş düzeyi çağrı
    `kalem=None` yazar (karar görünür)."""
    dz = _Dizin(kaynaklar)
    fonks = [(g, k, d) for g, k, a in dz.moduller for d in ast.walk(a) if isinstance(d, _FONK)]
    ek: set = set()
    while True:                                   # süzgeç döndüren yardımcılar (sabit nokta: yardımcının yardımcısı)
        yeni = set(ek)
        for goreli, kaynak, d in fonks:
            kendi = _kendi(d)
            kps = [x for x in kendi if _kapsamsiz_cagri(x, ek)]
            if not kps or any(i in (ast.get_source_segment(kaynak, d) or "") for i in KALEM_ISARETI):
                continue
            kirli = {a for x in kendi if isinstance(x, ast.Assign) and any(x.value is k for k in kps)
                     for h in x.targets for a in _adlar(h)[0]}
            if any(isinstance(r, ast.Return) and _suzgec_ifadesi(r.value, kps, kirli) for r in kendi):
                yeni.add(d.name)
        if yeni == ek:
            break
        ek = yeni
    out, oz_kirli = [], set()
    for goreli, kaynak, d in fonks:
        kendi = _kendi(d)
        kps = [x for x in kendi if _kapsamsiz_cagri(x, ek)]
        if not kps:
            continue
        ad = f"{goreli}:{d.name}"
        if dz.kalem_okur(kendi, ast.get_source_segment(kaynak, d) or ""):
            out.append(ad)
            continue
        kirli = set()
        for x in kendi:
            if isinstance(x, (ast.Assign, ast.AnnAssign)) and any(x.value is k for k in kps):
                for h in (x.targets if isinstance(x, ast.Assign) else [x.target]):
                    a, o = _adlar(h)
                    kirli |= a
                    oz_kirli |= {(goreli, z) for z in o}
        for x in kendi:
            if not isinstance(x, ast.Call) or any(x is k for k in kps):
                continue
            argler = list(x.args) + [k.value for k in x.keywords]
            if any(any(y is k for k in kps) or (isinstance(y, ast.Name) and y.id in kirli) for y in argler) \
                    and dz.tanim_kalem_okur(_cagri_adi(x), kaynak):
                out.append(f"{ad}->{_cagri_adi(x)}")
    for goreli, kaynak, d in fonks:
        kendi = _kendi(d)
        oz = sorted({x.attr for x in kendi if isinstance(x, ast.Attribute) and (goreli, x.attr) in oz_kirli})
        if oz and dz.kalem_okur(kendi, ast.get_source_segment(kaynak, d) or ""):
            out.append(f"{goreli}:{d.name}<-{','.join(oz)}")
    return sorted({a for a in out if _fonksiyon(a) not in ISTISNA})


def _fonksiyon(ihlal: str) -> str:
    """'dosya:f->yardımcı' / 'dosya:f<-öznitelik' → 'dosya:f' (istisna anahtarı)."""
    return ihlal.split("->")[0].split("<-")[0]


def test_istisna_listesi_bayat_degil():
    """İstisnadaki fonksiyon artık kurala uyuyorsa satır silinmeli (liste kalan işi dürüst gösterir)."""
    gecerli = set(ISTISNA)
    ISTISNA_YEDEK = dict(ISTISNA)
    try:
        ISTISNA.clear()
        ihlal = {_fonksiyon(a) for a in _ihlaller()}
    finally:
        ISTISNA.update(ISTISNA_YEDEK)
    assert gecerli - ihlal == set()


def test_istisnada_acik_is_yok():
    """Tur 37-K: istisna listesi yalnız kalıcı gerekçe taşır — "AÇIK"/"KALAN" (karar bekleyen iş) satırı kalmadı."""
    assert [k for k, v in ISTISNA.items() if "AÇIK" in v or "KALAN" in v] == []


def test_detektor_kalem_kapsami_atlanmaz():
    assert _ihlaller() == []


# ── Tur 37-H: detektörün yeni yolları uydurma modülde (kör değil kanıtı) ─────────────────────────────────────────────

_UYDURMA = {
    "yardimci": ("""
from app.filters import po_filter
def _toplam(conn, flt, fp):
    return conn.execute(f"SELECT SUM(oi.amount_excl_tax) FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id WHERE 1=1 {flt}", fp)
def ekran(conn, year):
    flt, fp = po_filter(year, None)
    return _toplam(conn, flt, fp)
""", ["app/x.py:ekran->_toplam"]),
    "sarmalayici": ("""
def liste(conn):
    s = siparis_suzgeci(2026, None)
    return conn.execute(f"SELECT COUNT(oi.id) FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id WHERE 1=1 {s[0]}", s[1])
""", ["app/x.py:liste"]),
    "oznitelik": ("""
class Kapsam:
    def __init__(self, year):
        self.flt, self.par = po_filter(year, None)
def sorgu(conn, k):
    return conn.execute(f"SELECT 1 FROM purchase_orders po LEFT JOIN order_items oi ON oi.order_id = po.id WHERE 1=1 {k.flt}", k.par)
""", ["app/x.py:sorgu<-flt,par"]),
    "donduren": ("""
def _filtre(t):
    flt, prm = po_filter(t, None)
    return flt, prm
def rapor(conn, t):
    flt, prm = _filtre(t)
    return conn.execute(f"SELECT 1 {_FROM} WHERE 1=1 {flt}", prm)
_FROM = "FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id"
""", ["app/x.py:rapor"]),
    "parametre_nesne": ("""
class _Dizin:
    def __init__(self, conn, suzgec):
        self.k = conn.execute(_SQL.format(flt=suzgec[0]), suzgec[1])
_SQL = "SELECT oi.id FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id WHERE 1=1 {flt}"
def kur(conn):
    return _Dizin(conn, po_filter(2026, None))
""", ["app/x.py:kur->_Dizin"]),
    "kalem_kapsamli_gecer": ("""
def _toplam(conn, flt, fp):
    return conn.execute(f"SELECT SUM(oi.amount_excl_tax) FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id WHERE 1=1 {flt}", fp)
def ekran(conn, year):
    flt, fp = po_filter(year, None, kalem="oi")
    sflt, sfp = po_filter(year, None, kalem=None)
    conn.execute(f"SELECT COUNT(*) FROM purchase_orders po WHERE 1=1 {sflt}", sfp)
    return _toplam(conn, flt, fp)
""", []),
    "sonuc_dondurmek_uretici_degil": ("""
def anahtar(year):
    flt, fp = po_filter(year, None)
    return {"n": len(fp)}
def ekran(conn, year):
    k = anahtar(year)
    return conn.execute("SELECT oi.id FROM order_items oi", ()), k
""", []),
}


@pytest.mark.parametrize("ad", sorted(_UYDURMA))
def test_detektor_yeni_yollar(ad):
    kaynak, beklenen = _UYDURMA[ad]
    assert _ihlaller([("app/x.py", kaynak)]) == beklenen
