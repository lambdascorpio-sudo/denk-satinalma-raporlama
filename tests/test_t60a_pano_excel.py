"""Tur 60-A — pano Excel'leri: Nakliye · Veri kapsamı · Yönetici Göstergeleri (Mesaj 40: "Pano Excel = her kart ayrı
sayfa"). Sözleşme: sayfa = ekrandaki kart/tablo · satırlar ekranın ucuyla AYNI fonksiyondan · boş = hücre boş, sayısı Dayanak'ta (0 değil)
· YETKİ: ekran VE `export.excel` (ESLEME); Yönetici gizli ekranı kapalı profilde 403 · izleyici başka firmanın verisini
görmez (B işaretleri dosyada yok, company_id=B → 403) · satınalmacı adı gizli rolde Alıcı sütunu ve ad yok.
Tohum: test_firma_yetki_detektor (uydurma)."""
import io
from datetime import date

import openpyxl
import pytest
from fastapi.testclient import TestClient

from tests import excel_yardim as EY
from tests.test_firma_yetki_detektor import A, B, ISARETLER, _giris, _gizli_ekranlari_ac, _izleyici_ac, _seed

T60A_UCLARI = {"/api/export/nakliye.xlsx", "/api/export/veri-kapsami.xlsx", "/api/export/yonetici.xlsx"}
NAKLIYE_SAYFALAR = ["Nakliye özeti", "Tedarikçi başına", "Ayrı kalem yok", "Aylık nakliye", "Firma", "Kategori",
                    "Tekliflerde yükleme tipi", "Siparişlerde yükleme tipi", "Dayanak", "Açıklamalar"]   # Tur 65-A
KAPSAM_SAYFALAR = ["Özet", "Sıradaki adımlar", "Alanlar ve kapsamı", "Açılmayı bekleyen",
                   "Veri yetkinizin dışında", "Kısmi", "Açık", "Dayanak", "Açıklamalar"]   # Tur 65-A: kısa başlık sözlüğü
YONETICI_SAYFALAR = ["Göstergeler", "Sipariş birleştirme", "Kural dışı özet", "Kural dışı harcama", "Seri onay", "Dayanak"]
SAYFALAR = {"/api/export/nakliye.xlsx": NAKLIYE_SAYFALAR, "/api/export/veri-kapsami.xlsx": KAPSAM_SAYFALAR,
            "/api/export/yonetici.xlsx": YONETICI_SAYFALAR}
EKRAN = {"/api/export/nakliye.xlsx": ("analizler",), "/api/export/veri-kapsami.xlsx": ("analizler",),
         "/api/export/yonetici.xlsx": ("yonetici",)}
NAKLIYE_KURALI = {"kurallar": [{"tur": "kod", "deger": "OU-1"}]}     # tohumun "Ortak Urun"u nakliye kalemi sayılır


def _nakliye_kurali(admin):
    r = admin.put("/api/settings/nakliye/kural", json=NAKLIYE_KURALI)
    assert r.status_code == 200, r.text


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    uid = _izleyici_ac(admin_client, "izle_a", [A])
    _gizli_ekranlari_ac(admin_client, uid)       # Yönetici Göstergeleri (gizli) açık: izinli yol sınanır
    from app.main import app
    iz = TestClient(app)
    _giris(iz, "izle_a", "Gecici-1234", "Izleyici-A-2026")
    return admin_client, iz


def _wb(r):
    assert r.status_code == 200, r.text[:300]
    return openpyxl.load_workbook(io.BytesIO(r.content))


def _veri(wb, sayfa):
    ws = wb[sayfa]
    return list(EY.basliklar(ws)), EY.veri_satirlari(ws)


def _metin(wb):
    return " ".join(str(v) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for v in row if v is not None)


def _bos_hucre_sayili(wb):
    """Her veri sayfasında boş hücre yalnız Dayanak'ta sayılıysa (Açıklamalar veri değildir, META'da)."""
    for ad in EY.veri_sayfa_adlari(wb):
        EY.bos_hucre_denetle(wb, wb[ad])


# ── Kayıt + yetki eşlemesi ────────────────────────────────────────────────────────────────────────────────────────
def test_kayitta_ve_esleme_ekran_ve_excel_izni():
    from app import yetki_profili as YP
    from app.routers.export import EKRAN_EXCEL_UCLARI
    assert T60A_UCLARI <= set(EKRAN_EXCEL_UCLARI)
    assert all(EKRAN_EXCEL_UCLARI[u] == () for u in T60A_UCLARI)
    for u, ekr in EKRAN.items():
        d = YP.ESLEME[f"GET {u}"]
        assert d == (ekr, ("export.excel",)), u
        assert YP.kosul_saglanir(d, set(ekr) | {"export.excel"}), u
        assert not YP.kosul_saglanir(d, set(ekr)), f"{u}: Excel izni kapalıyken açık"
        assert not YP.kosul_saglanir(d, {"export.excel", "ozet"}), f"{u}: ekran kapalıyken açık"


# ── İzinli 200 + sayfa adları + dosya adı + boş hücre Dayanak'ta sayılı ──────────────────────────────────────────────────────
@pytest.mark.parametrize("url", sorted(T60A_UCLARI))
@pytest.mark.parametrize("q", [{}, {"year": 2025}, {"company_id": A}])
def test_izinli_200_her_kart_ayri_sayfa(ortam, url, q):
    admin, iz = ortam
    _nakliye_kurali(admin)
    for c in (admin, iz):
        r = c.get(url, params=q)
        wb = _wb(r)
        assert wb.sheetnames == SAYFALAR[url], (url, wb.sheetnames)
        assert all(len(s) <= 31 for s in wb.sheetnames)
        _bos_hucre_sayili(wb)
    ad = url.rsplit("/", 1)[1].removesuffix(".xlsx")
    assert f"{ad}-{date.today().isoformat()}.xlsx" in r.headers["content-disposition"]


def test_nakliye_kural_tanimsiz_hesaplanmadi_sifir_degil(ortam):
    admin, _ = ortam
    a = admin.get("/api/analytics/nakliye").json()
    assert a.get("kural_tanimli") is False, "tohumda nakliye kuralı tanımsız olmalı"
    wb = _wb(admin.get("/api/export/nakliye.xlsx"))
    assert wb.sheetnames == ["Nakliye özeti", "Dayanak"]
    assert _veri(wb, "Nakliye özeti")[1] == [("Hesaplanmadı", a.get("neden"), "kural tanımlı değil")]


# ── Satırlar ekran ucuyla aynı ───────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("q", [{}, {"year": 2025}, {"company_id": A}])
def test_nakliye_satirlari_ekran_ucuyla_ayni(ortam, q):
    admin, iz = ortam
    _nakliye_kurali(admin)
    for c in (admin, iz):
        a = c.get("/api/analytics/nakliye", params=q).json()
        assert a.get("kural_tanimli") is True
        wb = _wb(c.get("/api/export/nakliye.xlsx", params=q))
        oz = {s[0]: s[1] for s in _veri(wb, "Nakliye özeti")[1]}
        t = a.get("toplam") or {}
        assert oz["Nakliye"] == t.get("nakliye_try")
        assert oz["Harcamanın payı"] == t.get("harcama_payi_pct")
        assert oz["Malın yüzdesi"] == (a.get("malin_yuzdesi") or {}).get("oran_pct")
        assert ("2024 nakliye" in oz) == ("year" in q)
        ted = [s[0] for s in _veri(wb, "Tedarikçi başına")[1]]
        assert ted[:len(a["tedarikci"])] == [x["tedarikci"] for x in a["tedarikci"]]
        assert [s[0] for s in _veri(wb, "Aylık nakliye")[1]] == [x["ay"] for x in a["egilim"]]
        assert [s[0] for s in _veri(wb, "Kategori")[1]] == [x["kategori"] for x in a["kategori"]]
        assert [s[0] for s in _veri(wb, "Firma")[1]] == [x["firma"] for x in a["firma"] if x.get("nakliye_kalem")]


def test_nakliye_bos_deger_veri_yok_sifir_degil(ortam, monkeypatch):
    """Boş toplam/oran hücresi boş kalır, sayısı Dayanak'ta; `or 0` mutasyonu burada KIRMIZI olur."""
    from app.routers import analytics as AN
    admin, _ = ortam
    asil = AN.nakliye

    def sahte(year=None, company_id=None, ayrisan=False):
        a = dict(asil(year, company_id))
        a.update(kural_tanimli=True, toplam={"nakliye_try": None, "harcama_payi_pct": None, "siparis_nakliyeli": 0,
                                             "kur_yok": 3},
                 malin_yuzdesi={"tedarikci": 0, "nakliye_try": None, "mal_try": None, "oran_pct": None})
        return a
    monkeypatch.setattr(AN, "nakliye", sahte)
    wb = _wb(admin.get("/api/export/nakliye.xlsx", params={"year": 2025}))
    oz = {s[0]: s[1] for s in _veri(wb, "Nakliye özeti")[1]}
    assert oz["Nakliye"] is None and oz["Harcamanın payı"] is None and oz["Malın yüzdesi"] is None
    assert oz["2024’e göre"] is None
    assert EY.bos_hucre_sayisi(wb, "Nakliye özeti", "Değer") >= 4
    assert oz["Nakliyeli sipariş"] == 0, "gerçek sıfır sayı kalır"


@pytest.mark.parametrize("q", [{}, {"company_id": A}])
def test_veri_kapsami_satirlari_ekran_ucuyla_ayni(ortam, q):
    admin, iz = ortam
    for c in (admin, iz):
        cap = c.get("/api/capabilities", params=q).json()
        wb = _wb(c.get("/api/export/veri-kapsami.xlsx", params=q))
        oz = {s[0]: s[1] for s in _veri(wb, "Özet")[1]}
        assert oz["Analiz"] == len(cap["analyses"])
        for k, ad in (("acik", "Açık (tam)"), ("kismi", "Kısmi"), ("kapali", "Kapalı")):
            assert oz[ad] == cap["summary"].get(k)
        for ad, st in (("Açılmayı bekleyen", "kapali"), ("Kısmi", "kismi"), ("Açık", "acik"),
                       ("Veri yetkinizin dışında", "kapsam_disi")):
            assert [s[0] for s in _veri(wb, ad)[1]] == [a["title"] for a in cap["analyses"] if a["status"] == st]
        alan = _veri(wb, "Alanlar ve kapsamı")[1]
        assert len(alan) == len(cap["basis"]["standard_fields"]) + len(cap["fields"])
        yuzde = {f["label"]: f["pct"] for f in cap["basis"]["standard_fields"] + cap["fields"]}
        assert all(s[4] == yuzde[s[0]] for s in alan)


def test_veri_kapsami_bos_yuzde_veri_yok_sifir_degil(ortam, monkeypatch):
    """Doluluk yüzdesi bilinmeyen alanın hücresi boş, sayısı Dayanak'ta; `or 0` mutasyonu burada KIRMIZI olur."""
    from app.routers import capabilities as CAP
    admin, _ = ortam
    asil = CAP.get_capabilities

    def sahte(year=None, company_id=None):
        c = dict(asil(year, company_id))
        c["basis"] = {**c["basis"], "standard_fields": [{"field": "x", "label": "Uyd Alan", "source": "standart",
                                                         "filled": None, "total": None, "pct": None, "status": "kapali"}]}
        c["summary"] = {**c["summary"], "kapali": None}
        return c
    monkeypatch.setattr(CAP, "get_capabilities", sahte)
    wb = _wb(admin.get("/api/export/veri-kapsami.xlsx"))
    alan = {s[0]: s for s in _veri(wb, "Alanlar ve kapsamı")[1]}
    assert alan["Uyd Alan"][2:5] == (None, None, None)
    EY.bos_hucre_denetle(wb, wb["Alanlar ve kapsamı"])
    assert {s[0]: s[1] for s in _veri(wb, "Özet")[1]}["Kapalı"] is None
    assert EY.bos_hucre_sayisi(wb, "Özet", "Değer") >= 1


def test_veri_kapsami_siradaki_adimlar_ekran_kurali():
    """VeriKapsamiPage `nextSteps` ile aynı: kapalı → açar, kısmi → iyileştirir; kapsam dışı ve açık girmez; açılan
    analiz sayısına göre sıralı."""
    from app.routers.export import _siradaki_adimlar
    adim = _siradaki_adimlar([
        {"title": "K1", "status": "kapali", "requires": [{"status": "kapali", "label": "Termin", "action": "Termin yükle"}]},
        {"title": "S1", "status": "kismi", "requires": [{"status": "kismi", "pct": 40, "label": "Onay", "action": "Onay yükle"},
                                                        {"status": "kismi", "pct": 10, "label": "Termin", "action": "Termin yükle"}]},
        {"title": "D1", "status": "kapsam_disi", "requires": [{"status": "kapali", "label": "X", "action": "X yükle"}]},
        {"title": "A1", "status": "acik", "requires": []},
        {"title": "K2", "status": "kapali", "requires": [{"status": "kapali", "label": "Onay", "action": "Onay yükle"}]},
        {"title": "K3", "status": "kapali", "requires": [{"status": "kapali", "label": "Termin", "action": "Termin yükle"}]}])
    assert [(a["eylem"], a["acar"], a["iyilestirir"]) for a in adim] == [
        ("Termin yükle", ["K1", "K3"], ["S1"]), ("Onay yükle", ["K2"], [])]


@pytest.mark.parametrize("q", [{}, {"year": 2025}, {"company_id": A}])
def test_yonetici_satirlari_kart_uclariyla_ayni(ortam, q):
    admin, iz = ortam
    for c in (admin, iz):
        wb = _wb(c.get("/api/export/yonetici.xlsx", params=q))
        bl = c.get("/api/yonetici/birlestirme", params=q).json()
        kd = c.get("/api/yonetici/kural-disi", params=q).json()
        so = c.get("/api/yonetici/seri-onay", params=q).json()
        g = {s[0]: s for s in _veri(wb, "Göstergeler")[1]}
        assert g["Sipariş birleştirme fırsatı"][2] == bl["grup"]
        assert g["Kural dışı harcama"][2] == kd["pay_pct"]
        assert g["Seri onay"][2] == so["seri"]
        assert len(_veri(wb, "Sipariş birleştirme")[1]) == len(bl["rows"])
        assert [s[0] for s in _veri(wb, "Kural dışı harcama")[1]] == [r["order_no"] for r in kd["rows"]]
        assert len(_veri(wb, "Seri onay")[1]) == len(so["rows"])


def test_yonetici_bos_deger_veri_yok_sifir_degil(ortam, monkeypatch):
    """Kart hesaplanamadığında gösterge hücresi boş, sayısı Dayanak'ta; `or 0` mutasyonu burada KIRMIZI olur."""
    from app.routers import yonetici as Y
    admin, _ = ortam
    for ad in ("birlestirme_hesapla", "seri_onay_hesapla"):
        monkeypatch.setattr(Y, ad, lambda conn, year, company_id, kisi_izni=False: {
            "status": "veri_yok", "reason": "bu seçimde sipariş yok", "grup": None, "seri": None, "rows": [],
            "basis": {"kural": "k", "siparis_toplam": 0}})
    wb = _wb(admin.get("/api/export/yonetici.xlsx"))
    g = {s[0]: s for s in _veri(wb, "Göstergeler")[1]}
    assert g["Sipariş birleştirme fırsatı"][1:4] == ("veri yok", None, "grup")
    assert g["Seri onay"][2] is None and g["Seri onay"][6] == "bu seçimde sipariş yok"
    EY.bos_hucre_denetle(wb, wb["Göstergeler"])


# ── İzinsiz 403 ──────────────────────────────────────────────────────────────────────────────────────────────────
def _profil_ekranlari(admin, uid, cikar):
    u = next(x for x in admin.get("/api/auth/users").json() if x["id"] == uid)
    p = admin.get(f"/api/auth/profiller/{u['profil']['id']}").json()
    ekr = (set(p["ekranlar"]) | set(p["ozel_anahtarlar"])) - set(cikar)
    r = admin.put(f"/api/auth/profiller/{p['id']}", json={
        "ad": p["ad"], "aciklama": p.get("aciklama"), "tum_firmalar": p["tum_firmalar"],
        "firmalar": [f["id"] for f in p["firmalar"]],
        "kurallar": [{"field": k["field"], "values": [v["value"] for v in k["values"]]} for k in p["kurallar"]],
        "ekranlar": sorted(ekr)})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("cikar", ["export.excel", "analizler", "yonetici"])
def test_izinsiz_403(admin_client, db_path, cikar):
    _seed(db_path)
    uid = _izleyici_ac(admin_client, "izle_k", [A])
    _gizli_ekranlari_ac(admin_client, uid)
    _profil_ekranlari(admin_client, uid, [cikar])
    from app.main import app
    c = TestClient(app)
    _giris(c, "izle_k", "Gecici-1234", "Izleyici-K-2026")
    for u, ekr in EKRAN.items():
        kapali = cikar == "export.excel" or cikar in ekr
        r = c.get(u)
        assert (r.status_code == 403) == kapali, (u, cikar, r.status_code)
        if kapali:
            assert r.json().get("ekran_kapali") is True, (u, r.text)


def test_yonetici_gizli_ekran_varsayilan_kapali_403(admin_client, db_path):
    _seed(db_path)
    _izleyici_ac(admin_client, "izle_v", [A])          # gizli ekran AÇILMADI (varsayılan)
    from app.main import app
    c = TestClient(app)
    _giris(c, "izle_v", "Gecici-1234", "Izleyici-V-2026")
    r = c.get("/api/export/yonetici.xlsx")
    assert r.status_code == 403 and r.json().get("ekran_kapali") is True


# ── Firma kapsamı ────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("url", sorted(T60A_UCLARI))
def test_firma_kapsami_disi_veri_yok(ortam, url):
    admin, iz = ortam
    _nakliye_kurali(admin)
    for q in ({}, {"year": 2025}, {"company_id": A}):
        metin = _metin(_wb(iz.get(url, params=q)))
        assert not [i for i in ISARETLER if i in metin], f"{url} {q}: B verisi Excel'e sızdı"
    assert iz.get(url, params={"company_id": B}).status_code == 403
    assert admin.get(url, params={"company_id": B}).status_code == 200


# ── Satınalmacı adı gizli rol: Alıcı sütunu ve ad YOK (Tur 53-P5 kuralı); açık rolde (Yönetici) görünür ──────────────
def test_yonetici_ad_gizli_rolde_alici_yok(admin_client, db_path):
    from tests.test_t53_satinalmaci_gizli import ADLAR, _kullanici, _tohum
    _tohum(db_path)
    gizli, _ = _kullanici(admin_client, "satgizli", False)
    acik, _ = _kullanici(admin_client, "satacik", True)
    satirli = 0
    for q in ({}, {"year": 2025}):
        wa = _wb(acik.get("/api/export/yonetici.xlsx", params=q))
        wg = _wb(gizli.get("/api/export/yonetici.xlsx", params=q))
        for sayfa in ("Sipariş birleştirme", "Kural dışı harcama"):
            assert "Alıcı" in _veri(wa, sayfa)[0], sayfa
            assert "Alıcı" not in _veri(wg, sayfa)[0], sayfa
        satirli += sum(len(_veri(wa, s)[1]) for s in ("Sipariş birleştirme", "Kural dışı harcama"))
        metin_a, metin_g = _metin(wa), _metin(wg)
        assert not [a for a in ADLAR if a in metin_g], "gizli rolde satınalmacı adı Excel'e girdi"
    assert satirli > 0, "tohumda kart satırı yok — gizleme denetimi kör"
    assert any(a in metin_a for a in ADLAR), "açık rolde ad görünmüyor — detektör kör"


# ══ Tur 60-A2: Yönetici › Pazarlık hazırlık kartı · Kategori yöneticisi paneli (varlık seçimli; her kart ayrı sayfa) ══
from tests.test_firma_yetki_detektor import SUP_A, SUP_B, SUP_ORTAK  # noqa: E402

T60A2_UCLARI = {"/api/export/yonetici/pazarlik/{supplier_id}.xlsx", "/api/export/yonetici/kategori/{category_id}.xlsx"}
PAZARLIK_SAYFALAR = ["Pazarlık özeti", "Fiyat endeksi", "Hacim", "Teslim", "Cüzdan payı",
                     "Kardeş firma fiyatları", "Dayanak", "Açıklamalar"]   # Tur 65-A: kısa başlık sözlüğü
KATEGORI_SAYFALAR = ["Kategori özeti", "Tedarikçi payı", "Fiyat endeksi", "Tasarruf", "Aylık harcama",
                     "Tedarikçiler", "Dayanak"]
# (Excel ucu, ekran ucu, A varlığı, B varlığı (izleyiciye görünmez → 404), sayfalar)
T60A2 = {"pazarlik": ("/api/export/yonetici/pazarlik/{}.xlsx", "/api/yonetici/pazarlik/{}", SUP_A, SUP_B,
                      PAZARLIK_SAYFALAR),
         "kategori": ("/api/export/yonetici/kategori/{}.xlsx", "/api/yonetici/kategori/{}", 1, 2, KATEGORI_SAYFALAR)}


def test_t60a2_kayitta_ve_esleme_yonetici_ve_excel_izni():
    from app import yetki_profili as YP
    from app.routers.export import EKRAN_EXCEL_UCLARI
    assert T60A2_UCLARI <= set(EKRAN_EXCEL_UCLARI)
    assert all(EKRAN_EXCEL_UCLARI[u] == () for u in T60A2_UCLARI)
    for u in T60A2_UCLARI:
        d = YP.ESLEME[f"GET {u}"]
        assert d == (("yonetici",), ("export.excel",)), u
        assert YP.kosul_saglanir(d, {"yonetici", "export.excel"}), u
        assert not YP.kosul_saglanir(d, {"yonetici"}), f"{u}: Excel izni kapalıyken açık"
        assert not YP.kosul_saglanir(d, {"export.excel", "analizler", "ozet"}), f"{u}: gizli ekran kapalıyken açık"


@pytest.mark.parametrize("ad", sorted(T60A2))
@pytest.mark.parametrize("q", [{}, {"year": 2025}, {"company_id": A}])
def test_t60a2_izinli_200_her_kart_ayri_sayfa(ortam, ad, q):
    admin, iz = ortam
    x, _, va, _, sayfalar = T60A2[ad]
    for c in (admin, iz):
        r = c.get(x.format(va), params=q)
        wb = _wb(r)
        assert wb.sheetnames == sayfalar, (ad, wb.sheetnames)
        assert all(len(s) <= 31 for s in wb.sheetnames)
        _bos_hucre_sayili(wb)
    assert f"yonetici-{ad}-{date.today().isoformat()}.xlsx" in r.headers["content-disposition"]


@pytest.mark.parametrize("q", [{}, {"year": 2025}, {"company_id": A}])
def test_t60a2_pazarlik_satirlari_ekran_ucuyla_ayni(ortam, q):
    admin, iz = ortam
    for c in (admin, iz):
        p = c.get(f"/api/yonetici/pazarlik/{SUP_A}", params=q).json()
        wb = _wb(c.get(f"/api/export/yonetici/pazarlik/{SUP_A}.xlsx", params=q))
        oz = {s[0]: s for s in _veri(wb, "Pazarlık özeti")[1]}
        e = p["ekler"]
        assert oz["Tedarikçi"][1] == p["tedarikci"]["ad"]
        assert oz["Harcama"][1] == p["hacim"]["toplam_try"]
        assert oz["OTIF"][1] == p["teslim"]["scores"].get("delivery")
        assert oz["Teslim süresi"][1] == e["teslim_suresi_gun"]
        assert oz["Açık gecikmiş"][1] == e["acik_gecikmis_siparis"]
        assert oz["Son sipariş"][1] == (e["son_siparis"] or {}).get("tarih")
        assert ("Vade" in oz) == bool(e["vade"]), "Vade yalnız veri varsa (ekran şeridi gibi)"
        fe = p["fiyat_endeksi"]
        assert [s[0] for s in _veri(wb, "Fiyat endeksi")[1]] == fe["aylar"]
        if fe["tedarikci"]["durum"] == "hesaplandi":
            assert [s[1] for s in _veri(wb, "Fiyat endeksi")[1]] == [v for v in fe["tedarikci"]["degerler"]]
        assert [s[0] for s in _veri(wb, "Hacim")[1]] == [m["month"] for m in p["hacim"]["aylik"]]
        assert [s[1] for s in _veri(wb, "Hacim")[1]] == [m["total_spend"] for m in p["hacim"]["aylik"]]
        kd = e["kardes"]["rows"]
        assert [s[0] for s in _veri(wb, "Kardeş firma fiyatları")[1]] == [r["product_name"] for r in kd]
        cz = p["cuzdan_payi"] or {}
        if cz.get("durum") == "hesaplandi":
            assert [s[0] for s in _veri(wb, "Cüzdan payı")[1]] == [r["grup"] for r in cz["satirlar"]]
        else:
            assert _veri(wb, "Cüzdan payı")[1] == [("Hesaplanmadı", None, "veri yok")]


@pytest.mark.parametrize("q", [{}, {"year": 2025}, {"company_id": A}])
def test_t60a2_kategori_satirlari_ekran_ucuyla_ayni(ortam, q):
    admin, iz = ortam
    for c in (admin, iz):
        k = c.get("/api/yonetici/kategori/1", params=q).json()
        wb = _wb(c.get("/api/export/yonetici/kategori/1.xlsx", params=q))
        oz = {s[0]: s for s in _veri(wb, "Kategori özeti")[1]}
        assert oz["Kategori"][1] == k["kategori"]["ad"]
        assert oz["Harcama"][1] == k["harcama"]["tutar_try"]
        assert oz["Tedarikçi"][1] == k["tedarikci"]["sayi"]
        assert oz["Yoğunlaşma (HHI)"][1] == k["hhi"]["deger"]
        assert oz["Tasarruf"][1] == (k["tasarruf"].get("try") or {}).get("tutar")
        liste = k["tedarikci"]["liste"]
        ted = _veri(wb, "Tedarikçiler")[1]
        assert [s[0] for s in ted] == [r["supplier_name"] for r in liste]
        assert [s[1:] for s in ted] == [tuple(r[a] for a in ("tutar_try", "pay_pct", "tek_kaynak_urun", "otif_pct",
                                                                   "otif_kalem")) for r in liste]
        assert [s[0] for s in _veri(wb, "Tedarikçi payı")[1]] == [r["supplier_name"] for r in liste[:6]]
        ay = k["aylik_24"]["aylar"]
        assert [(s[0], s[1]) for s in _veri(wb, "Aylık harcama")[1]] == [(a["ay"], a["tutar_try"]) for a in ay]
        assert [s[0] for s in _veri(wb, "Fiyat endeksi")[1]] == k["fiyat_egilimi"]["aylar"]


def test_t60a2_bos_deger_veri_yok_sifir_degil(ortam, monkeypatch):
    """Kart verisi yoksa hücre boş, sayısı Dayanak'ta (0 değil); `or 0` mutasyonu burada KIRMIZI olur."""
    from app.routers import yonetici as Y
    admin, _ = ortam
    monkeypatch.setattr(Y, "pazarlik_karti", lambda sid, year, company_id: {
        "tedarikci": {"id": sid, "ad": "Uyd"}, "hacim": {"toplam_try": None, "aylik": [{"month": "2025-01",
                                                                                       "total_spend": None}]},
        "fiyat_endeksi": {"aylar": ["2025-01"], "tedarikci": {"durum": "yetersiz"}, "grup": {"durum": "yetersiz"}},
        "teslim": {"scores": {"delivery": None}}, "cuzdan_payi": {"durum": "hesaplanamaz", "neden": "sipariş yok"},
        "ekler": {"teslim_suresi_gun": None, "acik_gecikmis_siparis": None, "segment": None, "son_siparis": None,
                  "vade": None, "kardes": {"rows": [], "neden": "kardeş yok", "daha_ucuz_urun": None}}})
    wb = _wb(admin.get(f"/api/export/yonetici/pazarlik/{SUP_A}.xlsx"))
    _bos_hucre_sayili(wb)
    oz = {s[0]: s[1] for s in _veri(wb, "Pazarlık özeti")[1]}
    for ad in ("Harcama", "Cüzdan payı", "Fiyat endeksi (son ay)", "Fiyat değişimi", "OTIF", "Teslim süresi",
               "Açık gecikmiş", "Son sipariş", "Segment", "Kardeşte daha ucuz ürün"):
        assert oz[ad] is None, (ad, oz[ad])
    assert EY.bos_hucre_sayisi(wb, "Pazarlık özeti", "Değer") >= 10
    assert "Vade" not in oz
    assert _veri(wb, "Fiyat endeksi")[1] == [("2025-01", None, None)]
    assert _veri(wb, "Hacim")[1] == [("2025-01", None)]

    def bos_kategori(conn, cid, year, company_id):
        return {"status": "veri_yok", "reason": "bu seçimde kategori ağacında kalem yok",
                "kategori": {"id": cid, "ad": "Uyd K", "alt_kategori_sayisi": None},
                "harcama": {"tutar_try": None, "kalem": None, "kur_yok_kalem": None},
                "tedarikci": {"sayi": None, "liste": [{"supplier_id": 1, "supplier_name": "T", "tutar_try": None,
                                                       "pay_pct": None, "tek_kaynak_urun": None, "otif_pct": None,
                                                       "otif_kalem": None}]},
                "hhi": {"deger": None, "esik": None, "yogun": None},
                "fiyat_egilimi": {"aylar": ["2025-01"], "endeks": [None]},
                "tasarruf": {"durum": "veri_yok", "try": None}, "kacan_tasarruf": {"durum": "veri_yok", "neden": "yok"},
                "aylik_24": {"aylar": [{"ay": "2024-12", "tutar_try": None, "kalem": None, "kur_yok_kalem": None}]}}
    monkeypatch.setattr(Y, "kategori_paneli", bos_kategori)
    wb = _wb(admin.get("/api/export/yonetici/kategori/1.xlsx"))
    _bos_hucre_sayili(wb)
    oz = {s[0]: s[1] for s in _veri(wb, "Kategori özeti")[1]}
    for ad in ("Harcama", "Kalem", "Tedarikçi", "İlk 3", "Yoğunlaşma (HHI)", "Fiyat endeksi (son ay)", "Tasarruf"):
        assert oz[ad] is None, (ad, oz[ad])
    assert EY.bos_hucre_sayisi(wb, "Kategori özeti", "Değer") >= 7
    assert _veri(wb, "Tedarikçiler")[1] == [("T",) + (None,) * 5]
    assert _veri(wb, "Aylık harcama")[1] == [("2024-12",) + (None,) * 3]
    assert {s[0]: s[1] for s in _veri(wb, "Tasarruf")[1]}["Kaçan · en düşük seçilmedi"] is None


@pytest.mark.parametrize("cikar", ["export.excel", "yonetici", "analizler"])
def test_t60a2_izinsiz_403(admin_client, db_path, cikar):
    _seed(db_path)
    uid = _izleyici_ac(admin_client, "izle_k2", [A])
    _gizli_ekranlari_ac(admin_client, uid)
    _profil_ekranlari(admin_client, uid, [cikar])
    from app.main import app
    c = TestClient(app)
    _giris(c, "izle_k2", "Gecici-1234", "Izleyici-K2-2026")
    kapali = cikar in ("export.excel", "yonetici")
    for x, _, va, _, _ in T60A2.values():
        r = c.get(x.format(va))
        assert (r.status_code == 403) == kapali, (x, cikar, r.status_code)
        if kapali:
            assert r.json().get("ekran_kapali") is True, (x, r.text)


def test_t60a2_gizli_ekran_varsayilan_kapali_403(admin_client, db_path):
    _seed(db_path)
    _izleyici_ac(admin_client, "izle_v2", [A])          # gizli ekran AÇILMADI (varsayılan)
    from app.main import app
    c = TestClient(app)
    _giris(c, "izle_v2", "Gecici-1234", "Izleyici-V2-2026")
    for x, _, va, _, _ in T60A2.values():
        r = c.get(x.format(va))
        assert r.status_code == 403 and r.json().get("ekran_kapali") is True, (x, r.status_code)


@pytest.mark.parametrize("ad", sorted(T60A2))
def test_t60a2_firma_kapsami(ortam, ad):
    """İzleyici (yalnız A): A varlığında B işareti yok · B'ye ait varlık ekran ucuyla AYNI 404 (varlık sızmaz) ·
    company_id=B 403; yönetici B'yi görür."""
    admin, iz = ortam
    x, ekran, va, vb, _ = T60A2[ad]
    for q in ({}, {"year": 2025}, {"company_id": A}):
        metin = _metin(_wb(iz.get(x.format(va), params=q)))
        assert not [i for i in ISARETLER if i in metin], f"{ad} {q}: B verisi Excel'e sızdı"
    r, s = iz.get(x.format(vb)), iz.get(ekran.format(vb))
    assert r.status_code == s.status_code == 404, (ad, r.status_code, s.status_code)
    assert iz.get(x.format(999999)).status_code == 404
    assert iz.get(x.format(va), params={"company_id": B}).status_code == 403
    assert admin.get(x.format(va), params={"company_id": B}).status_code == 200
    assert admin.get(x.format(vb)).status_code == 200


def test_t60a2_ad_gizli_rolde_satinalmaci_adi_yok(admin_client, db_path):
    """Pazarlık kartı ve Kategori panelinde satınalmacı (alıcı) sütunu yok (ekranda da yok): ad gizli rolde ad hiçbir
    sayfaya girmez; Alıcı başlığı hiçbir rolde yazılmaz."""
    from tests.test_t53_satinalmaci_gizli import ADLAR, _kullanici, _tohum
    _tohum(db_path)
    gizli, _ = _kullanici(admin_client, "satgizli2", False)
    acik, _ = _kullanici(admin_client, "satacik2", True)
    for x, _, va, _, _ in T60A2.values():
        for q in ({}, {"year": 2025}):
            wg, wa = _wb(gizli.get(x.format(va), params=q)), _wb(acik.get(x.format(va), params=q))
            for wb in (wg, wa):
                basliklar = {h for ad in EY.veri_sayfa_adlari(wb) for h in _veri(wb, ad)[0]}
                assert not {"Alıcı", "Satınalmacı"} & basliklar, (x, basliklar)
            metin_g = _metin(wg)
            assert not [a for a in ADLAR if a in metin_g], f"{x}: gizli rolde satınalmacı adı Excel'e girdi"


# ── DOGRULAMA-60A Ş3: uygulanmaz hücre "—", gerçek eksik "veri yok" ───────────────────────────────────────────────────
def test_t60a3_nakliye_tedarikci_uygulanmaz_tire_eksik_veri_yok():
    """Diğer / Toplam / Olası / Bağlanamayan / Tüm satırlarında o satır türünde OLMAYAN ölçü "—"; tedarikçi satırının
    gerçek boş değeri None kalır (dosyada "veri yok")."""
    from app.routers.export import _YOK, _nakliye_tedarikci_satirlari
    a = {"pencere_gun": 3,
         "tedarikci": [{"tedarikci": "T1", "siparis_kesin": 2, "siparis_olasi": None, "siparis_baglanamayan": None,
                        "mal_try": 100.0, "nakliye_kesin_try": None, "nakliye_kalem": 1, "oran_pct": None}],
         "tedarikci_diger": {"tedarikci": 4, "mal_try": 50.0, "nakliye_try": 5.0, "oran_pct": 10.0},
         "malin_yuzdesi": {"tedarikci": 5, "mal_try": 150.0, "nakliye_try": 5.0, "oran_pct": 3.3},
         "baglanti": {"kesin": {"siparis": 2}, "olasi": {"siparis": 1, "nakliye_try": 7.0},
                      "baglanamayan": {"siparis": 1, "nakliye_try": 9.0}},
         "toplam": {"nakliye_try": 21.0, "siparis_nakliyeli": 4}}
    s = {r["ad"].split(" ")[0]: r for r in _nakliye_tedarikci_satirlari(a)}
    ted = s["T1"]
    assert ted["olasi"] is None and ted["nakliye"] is None and ted["oran"] is None, "gerçek eksik veri yok kalır"
    assert ted["not"] == "kesin yok"
    assert [s["Diğer"][k] for k in ("kesin", "olasi", "baglanamayan")] == [_YOK] * 3
    assert s["Diğer"]["mal"] == 50.0
    assert s["Toplam"]["kesin"] == 2 and [s["Toplam"][k] for k in ("olasi", "baglanamayan")] == [_YOK] * 2
    assert [s["Olası"][k] for k in ("kesin", "baglanamayan", "mal", "oran")] == [_YOK] * 4 and s["Olası"]["olasi"] == 1
    assert [s["Bağlanamayan"][k] for k in ("kesin", "olasi", "mal", "oran")] == [_YOK] * 4
    assert [s["Tüm"][k] for k in ("kesin", "olasi", "baglanamayan", "mal", "oran")] == [_YOK] * 5
    assert s["Tüm"]["nakliye"] == 21.0


@pytest.mark.parametrize("q", [{}, {"year": 2025}])
def test_t60a3_yonetici_onceki_yil_yilsiz_tire_yilli_deger(ortam, q):
    """Göstergeler: yıl seçili değilken Önceki yıl / Fark boş, nedeni Dayanak'ta "—" (karşılaştırma yok); yıl seçiliyken
    kart ucunun değeri (yoksa boş, nedeni "veri yok"): uygulanmaz ile gerçek eksik Dayanak'ta ayrı kalır."""
    admin, _ = ortam
    wb = _wb(admin.get("/api/export/yonetici.xlsx", params=q))
    g = {s[0]: s for s in _veri(wb, "Göstergeler")[1]}
    nedenler = EY.bos_hucre_nedenleri(wb, "Göstergeler", "Önceki yıl"), EY.bos_hucre_nedenleri(wb, "Göstergeler", "Fark")
    for ad, uc in (("Sipariş birleştirme fırsatı", "birlestirme"), ("Kural dışı harcama", "kural-disi"),
                   ("Seri onay", "seri-onay")):
        k = admin.get(f"/api/yonetici/{uc}", params=q).json()
        if "year" in q:
            assert g[ad][4:6] == ((k["onceki_yil"] or {}).get("deger"), (k["fark"] or {}).get("deger")), ad
            assert "—" not in g[ad][4:6] and not any("—" in n for n in nedenler), ad
        else:
            assert g[ad][4:6] == (None, None), ad
            assert all(n.get("—", 0) >= 3 for n in nedenler), (ad, nedenler)


# ══ Tur 60-A4 (DOGRULAMA-60A2): B1 hesaplanmamış endeks 100 yazılmaz · Ş1 fiyat endeksi + kardeş firma DOLU hâli ════
def _dolu_tohum(db_path):
    """A firmasında SUP_A’dan 3 ürün × 2 ay (Mart = endeksin referans ayı; Haziran’da 3 ürün çifti → hesaplanır), C firmasında aynı ürünün daha ucuzu
    (kardeş firma satırı yalnız C'yi gören yöneticide). Uydurma."""
    import sqlite3
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO products(id, code, name, category_id, unit) VALUES
            (901, 'E-1', 'Endeks Urun 1', 1, 'AD'), (902, 'E-2', 'Endeks Urun 2', 1, 'AD'),
            (903, 'E-3', 'Endeks Urun 3', 1, 'AD');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, order_type,
            currency, exchange_rate, source) VALUES
            (901, 'E-SIP-1', {A}, {SUP_A}, '2025-03-05', '2025-03-10', 'PO001', 'TRY', 1.0, 'SA'),
            (902, 'E-SIP-2', {A}, {SUP_A}, '2025-06-05', '2025-06-10', 'PO001', 'TRY', 1.0, 'SA'),
            (903, 'C-SIP-1', 3, {SUP_ORTAK}, '2025-06-12', '2025-06-15', 'PO001', 'TRY', 1.0, 'SA');
        INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax,
            delivery_status) VALUES
            (901, 901, 10, 'AD', 100, 1000, 1180, 'OK'), (901, 902, 10, 'AD', 200, 2000, 2360, 'OK'),
            (901, 903, 10, 'AD', 50, 500, 590, 'OK'),
            (902, 901, 10, 'AD', 110, 1100, 1298, 'OK'), (902, 902, 10, 'AD', 230, 2300, 2714, 'OK'),
            (902, 903, 10, 'AD', 55, 550, 649, 'OK'),
            (903, 901, 10, 'AD', 90, 900, 1062, 'OK');
    """)
    c.commit()
    c.close()


@pytest.fixture
def dolu(admin_client, db_path):
    _seed(db_path)
    _dolu_tohum(db_path)
    uid = _izleyici_ac(admin_client, "izle_d", [A])
    _gizli_ekranlari_ac(admin_client, uid)
    from app.main import app
    iz = TestClient(app)
    _giris(iz, "izle_d", "Gecici-1234", "Izleyici-D-2026")
    return admin_client, iz


@pytest.mark.parametrize("q", [{}, {"year": 2025}, {"company_id": A}])
def test_t60a4_pazarlik_endeks_ve_kardes_dolu_excel_ekran_ucuyla_ayni(dolu, q):
    """Ş1: hesaplanan fiyat endeksi (son ay = sunucunun `son`u; ilk değer DEĞİL) ve kardeş firma satırları (11 sütun)
    Excel'de ekran ucuyla birebir; izleyici (yalnız A) C firmasının satırını görmez."""
    admin, iz = dolu
    for c, kardes_var in ((admin, "company_id" not in q), (iz, False)):
        p = c.get(f"/api/yonetici/pazarlik/{SUP_A}", params=q).json()
        wb = _wb(c.get(f"/api/export/yonetici/pazarlik/{SUP_A}.xlsx", params=q))
        t = p["fiyat_endeksi"]["tedarikci"]
        assert t["durum"] == "hesaplandi" and t["son"] not in (None, 100, t["degerler"][0]), t   # tohum dolu
        oz = {s[0]: s[1] for s in _veri(wb, "Pazarlık özeti")[1]}
        assert oz["Fiyat endeksi (son ay)"] == t["son"]
        assert oz["Fiyat değişimi"] == t["degisim_pct"]
        assert [s[1] for s in _veri(wb, "Fiyat endeksi")[1]] == [v for v in t["degerler"]]
        rows = p["ekler"]["kardes"]["rows"]
        assert bool(rows) == kardes_var, (q, rows)
        x = _veri(wb, "Kardeş firma fiyatları")[1]
        anahtar = ("product_name", "firma", "son_fiyat", "currency", "son_tarih", "kardes_firma", "kardes_tedarikci",
                   "kardes_birim_fiyat", "kardes_tarih", "fark_pct")
        tarih = lambda v: v.date().isoformat() if hasattr(v, "date") else v        # noqa: E731 — Excel tarih hücresi
        assert [tuple(tarih(v) for v in s[:10]) for s in x] == [tuple(r[k] for k in anahtar) for r in rows]
        assert [s[10] for s in x] == ["evet" if r["daha_ucuz"] else "hayır" for r in rows]
        assert oz["Kardeşte daha ucuz ürün"] == p["ekler"]["kardes"]["daha_ucuz_urun"]
        if not kardes_var:
            assert "Firma C" not in _metin(wb)


@pytest.mark.parametrize("q", [{}, {"year": 2025}])
def test_t60a4_kategori_endeks_dolu_excel_ekran_ucuyla_ayni(dolu, q):
    admin, iz = dolu
    for c in (admin, iz):
        k = c.get("/api/yonetici/kategori/1", params=q).json()
        en = k["fiyat_egilimi"]["endeks"]
        assert en["durum"] == "hesaplandi" and en["son"] not in (None, en["degerler"][0]), en
        wb = _wb(c.get("/api/export/yonetici/kategori/1.xlsx", params=q))
        assert {s[0]: s[1] for s in _veri(wb, "Kategori özeti")[1]}["Fiyat endeksi (son ay)"] == en["son"]
        assert [s[1] for s in _veri(wb, "Fiyat endeksi")[1]] == [v for v in en["degerler"]]
        assert "hesaplanmadı" not in _metin(wb)


def test_t60a4_hesaplanmamis_endeks_100_yazilmaz(ortam):
    """B1: tohumda endeks "yetersiz" (ilk ay 100, sonrası boş) — Pazarlık ve Kategori Excel'i son ayı boş,
    endeks sayfasını boş yazar ve Dayanak'a "hesaplanmadı: yetersiz veri" notu düşer; 100 yazılmaz."""
    admin, iz = ortam
    for c in (admin, iz):
        p = c.get(f"/api/yonetici/pazarlik/{SUP_A}").json()["fiyat_endeksi"]["tedarikci"]
        k = c.get("/api/yonetici/kategori/1").json()["fiyat_egilimi"]["endeks"]
        assert p["durum"] == k["durum"] == "yetersiz" and 100 in (p["degerler"] + k["degerler"]), (p, k)
        for url, oz_ad, ad in ((f"/api/export/yonetici/pazarlik/{SUP_A}.xlsx", "Pazarlık özeti", "Tedarikçi"),
                               ("/api/export/yonetici/kategori/1.xlsx", "Kategori özeti", "Kategori")):
            wb = _wb(c.get(url))
            assert {s[0]: s[1] for s in _veri(wb, oz_ad)[1]}["Fiyat endeksi (son ay)"] is None, url
            assert all(v is None for s in _veri(wb, "Fiyat endeksi")[1] for v in s[1:]), url
            EY.bos_hucre_denetle(wb, wb["Fiyat endeksi"])
            assert f"{ad} endeksi hesaplanmadı: yetersiz veri" in _metin(wb), url
