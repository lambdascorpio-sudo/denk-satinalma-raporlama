"""Tur 47-L detektörü — HER SAYFA KENDİ EKRAN ANAHTARIYLA yetkilendirilir (karar 2026-10-12: "tüm sayfaları kullanıcı
bazlı yetkilendirebiliyor olmamız gerekiyordu"; Açık siparişler Siparişler'in anahtarını paylaştığı için bu kuralın dışında
kalmıştı ve profil düzenleyicisinde kapatılamıyordu).

(a) web menüsündeki (nav.ts NAV · GIZLI_NAV · YONETIM_NAV) ve App.tsx rotalarındaki her sayfa YOL_EKRAN'da bir ekran
    anahtarına bağlı (ortak yol / gerekçeli rota istisnası hariç — tests/test_t35a_yetki_kucukleri.py ISTISNA); rotanın
    kapısı (K('…') · RequireAdmin ekran="…" · GizliEkran ekran="…") aynı anahtar.
(b) o anahtar sunucu ekran kataloğunda (yetki_profili.EKRANLAR) ve Ayarlar › yetki profili ekran listesinde
    (GET /api/auth/ekranlar, Yönetici) görünür.
(c) anahtarın SAHİBİ adı aynı sayfadır (siparisler ↔ /siparisler, iceri_aktar ↔ /iceri-aktar). Başka sayfanın anahtarını
    paylaşan sayfa yalnız PAYLASIM_ISTISNA'da gerekçesiyle durur; listede olmayan paylaşım = kırmızı.
Sunucu tarafı: anahtarsız /api ucu tests/test_t32a_yetki_profilleri.py::test_detektor_her_api_ucu_bir_ekran_anahtarina_bagli
ile kırmızı (çalışma anında da fail-closed 403: test_eslemesiz_uc_calisma_aninda_kapali); GET uç kümesi t32c BEKLENEN'le eşit.
"""
import re

from app import yetki_profili as YP
from tests.test_t35a_yetki_kucukleri import ISTISNA as ROTA_ISTISNA, _oku, _yetki_tablolari

# Başka sayfanın ekran anahtarını paylaşan sayfalar — gerekçeli. Yeni sayfa buraya DEĞİL, kendi anahtarıyla katalogya girer.
PAYLASIM_ISTISNA = {
    "toplanti": "Özet'in tablet toplantı (sunum) görünümü — aynı içerik, kabuksuz; menüde yok",
    "toplu-analiz": "Analizler'in seçim/listeden açılan çoklu kayıt analizi — menüde yok, listelerden açılır",
}


def _nav_yollari():
    m = _oku("nav.ts")
    out = set()
    for ad in ("NAV", "GIZLI_NAV", "YONETIM_NAV"):
        blok = re.search(rf"export const {ad}: readonly NavItem\[\] = \[(.*?)\n?\]", m, re.S)
        assert blok, f"{ad} bulunamadı"
        out |= set(re.findall(r"path:\s*'([a-z-]+)'", blok.group(1)))
    return out


def _rota_kapilari():
    """App.tsx: (yol, kapı anahtarı | None). Kapı: K('x', …) · RequireAdmin ekran="x" · GizliEkran ekran="x"."""
    app = _oku("App.tsx")
    parcalar = re.split(r"<Route\b", app)[1:]
    out = []
    for p in parcalar:
        y = re.match(r'\s+path="([^"]+)"', p)
        if not y:
            continue                    # index / düzen rotası / {s.eski} yönlendirmeleri
        govde = p.split("/>")[0] if "element=" in p else p
        k = (re.search(r"K\('([a-z_]+)'", govde) or re.search(r'(?:RequireAdmin|GizliEkran)\s+ekran="([a-z_]+)"', govde))
        out.append((y.group(1), k.group(1) if k else None))
    return out


def sahip_yolu(anahtar: str) -> str:
    return anahtar.replace("_", "-")


def paylasim_hatalari(yol_ekran: dict, istisna: dict = PAYLASIM_ISTISNA) -> list:
    hatalar = []
    for yol, anahtar in sorted(yol_ekran.items()):
        if yol != sahip_yolu(anahtar) and yol not in istisna:
            hatalar.append(f"/{yol}: '{anahtar}' anahtarını paylaşıyor (sahibi /{sahip_yolu(anahtar)}) — kendi "
                           f"ekran anahtarı ver ya da PAYLASIM_ISTISNA'ya gerekçe yaz")
    for anahtar in sorted(set(yol_ekran.values())):
        if yol_ekran.get(sahip_yolu(anahtar)) != anahtar:
            hatalar.append(f"'{anahtar}': sahip sayfa /{sahip_yolu(anahtar)} tabloda yok")
    for yol in sorted(istisna):
        if yol not in yol_ekran or yol == sahip_yolu(yol_ekran[yol]):
            hatalar.append(f"/{yol}: bayat istisna (artık paylaşım yok) — listeden çıkar")
        elif not istisna[yol].strip():
            hatalar.append(f"/{yol}: istisna gerekçesiz")
    return hatalar


# ── (a) ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_her_menu_ogesi_ve_rota_bir_ekran_anahtarina_bagli():
    yol_ekran, ortak = _yetki_tablolari()
    hatalar = [f"menü /{y}: YOL_EKRAN'da yok" for y in sorted(_nav_yollari())
               if y not in yol_ekran and y not in ortak]
    for yol, kapi in _rota_kapilari():
        ilk = yol.split("/")[0]
        if ilk in ortak or ilk in ROTA_ISTISNA or yol in ROTA_ISTISNA:
            continue
        if ilk not in yol_ekran:
            hatalar.append(f"rota /{yol}: YOL_EKRAN'da yok")
        elif kapi != yol_ekran[ilk]:
            hatalar.append(f"rota /{yol}: kapı {kapi!r} ≠ YOL_EKRAN[{ilk!r}]={yol_ekran[ilk]!r}")
    assert hatalar == []


# ── (b) ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_b_anahtar_katalogda_ve_profil_duzenleyicisinde(admin_client):
    yol_ekran, _o = _yetki_tablolari()
    kat = {e["anahtar"] for e in admin_client.get("/api/auth/ekranlar").json()["ekranlar"]}
    assert set(yol_ekran.values()) <= set(YP.EKRAN_ANAHTARLARI)
    assert set(yol_ekran.values()) - kat == set(), "profil düzenleyicisinde görünmeyen ekran anahtarı"


# ── (c) ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_c_baska_sayfanin_anahtarini_paylasan_sayfa_yalniz_gerekceli_istisnada():
    yol_ekran, _o = _yetki_tablolari()
    assert paylasim_hatalari(yol_ekran) == []


def test_c_detektor_acik_siparisler_anahtari_kalkinca_kirmizi():
    """Tur 47-F durumu: /acik-siparisler → 'siparisler' (kendi anahtarı yok) → detektör yakalar."""
    yol_ekran, _o = _yetki_tablolari()
    assert yol_ekran["acik-siparisler"] == "acik_siparisler"
    eski = {**yol_ekran, "acik-siparisler": "siparisler"}
    assert any(h.startswith("/acik-siparisler:") for h in paylasim_hatalari(eski))


def test_c_detektor_talepler_anahtari_kalkinca_kirmizi():
    """Tur 47-O: /talepler kendi anahtarıyla; Mesaj 30 durumu (/talepler → 'siparisler', istisnasız) detektörde kırmızı."""
    yol_ekran, _o = _yetki_tablolari()
    assert yol_ekran["talepler"] == "talepler" and "talepler" not in PAYLASIM_ISTISNA
    eski = {**yol_ekran, "talepler": "siparisler"}
    assert any(h.startswith("/talepler:") for h in paylasim_hatalari(eski))


# ── (d) Tur 49-Y: sayfanın AÇILIŞ uçları sayfanın KENDİ ekran anahtarıyla açılır ────────────────────────────────────
# karar 2026-10-13 ("Teklifler ekranına yetki verdiğim kullanıcı teklifleri yine de göremiyor"): menü/rota anahtarı
# doğru olsa bile sayfanın çağırdığı uç BAŞKA ekrana bağlıysa sayfa yalnız o ekranla açık profilde boş/403 kalır.
# (d1) her sayfa dosyasındaki her '/api/…' sabiti (Excel bağlantıları hariç) ya ACILIS'tadır ya da IKINCIL'de gerekçeyle
#      (POST, çekmece, koşullu çağrı); sınıflanmamış yeni çağrı = kırmızı.
# (d2) yalnız sayfanın ekranı açık profil → ACILIS uçlarının hepsi 200 (403/404 = sayfa kendi anahtarıyla açılmıyor).
# (d3) sütun kuralı (sipariş tipi kapsamı) altında verisi BÜTÜNÜYLE gizlenen sayfa yalnız KURAL_KAPSAM_DISI'nda
#      gerekçeyle durur. Tur 49-Y2 (karar 2026-10-13, karar C): sipariş tipi teklif/talebe girmez → liste BOŞ. Kuralın
#      tabloyu kapattığı durumda (conftest.kapali_tablolar) gizlenen sayfalar KAPALI_KAPSAM_DISI'dır ve "veri yetkiniz
#      kapsamıyor" demek zorundadır (sessiz boş liste yasak). Listede olmayan sayfa kapsam dışı dönerse ya da listedeki
#      artık dönmezse kırmızı — açık bilinçli tutulur, sessizce büyümez.
_Q = "?page=1&page_size=50"
ACILIS = {   # yol → (sayfa dosyası, ekran, açılış uçları)
    "teklifler": ("pages/TekliflerPage.tsx", "teklifler", [
        "/api/quotes/summary?tasarruf=true", f"/api/quotes/comparisons{_Q}&sort_by=fark&sort_dir=desc",
        "/api/quotes/savings?limit=50&offset=0", "/api/tablolar/teklifler/sutunlar", "/api/tablolar/tasarruf/sutunlar",
        "/api/tablolar/teklifler/varsayilan-gorunum", "/api/tablolar/tasarruf/varsayilan-gorunum"]),
    "talepler": ("pages/TaleplerPage.tsx", "talepler", [
        f"/api/talepler/{_Q}", "/api/tablolar/talepler/sutunlar", "/api/tablolar/talepler/varsayilan-gorunum"]),
    "urunler": ("pages/UrunlerPage.tsx", "urunler", [
        f"/api/products/{_Q}", "/api/analiz/fiyat", "/api/tablolar/urunler/sutunlar",
        "/api/tablolar/urunler/varsayilan-gorunum"]),
    "tedarikciler": ("pages/TedarikcilerPage.tsx", "tedarikciler", [
        f"/api/suppliers/{_Q}", "/api/tablolar/tedarikciler/sutunlar", "/api/tablolar/tedarikciler/varsayilan-gorunum"]),
    "acik-siparisler": ("pages/AcikSiparislerPage.tsx", "acik_siparisler", [
        "/api/acik-siparisler/", "/api/acik-siparisler/liste", "/api/acik-siparisler/tablo/sutunlar"]),
    "siparisler": ("pages/SiparislerPage.tsx", "siparisler", [
        f"/api/orders/{_Q}", "/api/orders/items?limit=50&offset=0", "/api/tablolar/siparisler/sutunlar",
        "/api/tablolar/kalemler/sutunlar", "/api/tablolar/siparisler/varsayilan-gorunum"]),
    "bulgular": ("pages/BulgularPage.tsx", "bulgular", ["/api/bulgular/"]),
    "risk": ("pages/RiskPage.tsx", "risk", [
        "/api/analytics/risk", "/api/analytics/uyum", "/api/analiz/risk-turleri", "/api/analiz/gecikmis-kalem"]),
    "ozet": ("pages/OzetPage.tsx", "ozet", [
        "/api/analytics/kpis", "/api/analytics/monthly-trend", "/api/analytics/sankey", "/api/analytics/risk",
        "/api/analytics/companies", "/api/settings/veri/sifirlama"]),
}
IKINCIL = {   # açılışta çağrılmayan sabitler — gerekçeli
    "/api/settings/tesisler": "Tur 78: Ayarlar › Tanımlar › Tesisler bölümü; uç Tanımlar iznine bağlı",
    "/api/settings/grup-vkn": "Tur 80-A: Ayarlar › Tanımlar › Grup VKN bölümü; uç yöneticiye bağlı",
    "/api/quotes/comparisons/{key}": "grup çekmecesi (?grup=); uç Teklifler ekranına bağlı",
    "/api/orders/{order_id}/teklif-karsilastirma": ("Tur 75-T grup çekmecesi › 'Karşılaştırmayı göster' (bağlı sipariş "
                                                    "varsa, çekmece açılınca); uç çekmece ekranlarına bağlı (_C)"),
    "/api/analiz/ozet-ek": ("Tur 94-C A5: Siparişler › Zamanında ve tam kartı; yalnız Özet ya da Analizler açık profilde "
                            "çağrılır (enabled), kapalıysa kart nedenini söyler; uç ozet/analizler ekranına bağlı"),
    "/api/bulgular/gecmis": "bulgu çekmecesi › Geçmiş",
    "/api/bulgular/kanit": "bulgu çekmecesi › Kayıtlar (sayfalı kanıt)",
    "/api/bulgular/eylem": "POST — bulgu eylemi",
    "/api/auth/users": "yalnız yazabilen (Yönetici) 'ata' penceresi açınca (enabled: v.yazabilir)",
    "/api/acik-siparisler/tablo/degerler": "sütun değer listesi — kullanıcı süzgeç açınca",
    "/api/orders/": "Risk: gecikmiş satırdan sipariş çekmecesi araması (tıklayınca); uç risk'e de bağlı",
    "/api/suppliers/": "Risk: tedarikçi satırından çekmece araması (tıklayınca); uç risk'e de bağlı",
}
# sayfa → (kayıt türü, gerekçe): sipariş tipi kuralında verisi bütünüyle gizli. Tur 49-Y2 (karar C): BOŞ — teklif ve
# talep tablosunda sipariş tipi alanı yok, kural onlara girmez (Teklifler/Talepler artık gizlenmiyor).
KURAL_KAPSAM_DISI: dict = {}
# Kuralın teklif/talep tablosunu KAPATTIĞI durumda (kapali_tablolar) gizlenen sayfalar — ikisi de kapsam dışı kartı çizer
KAPALI_KAPSAM_DISI = {
    "teklifler": ("teklif", "kural teklif tablosunu kapatıyor (göç kalıntısı doğrulanamayan alan) — kart TekliflerPage"),
    "talepler": ("talep", "kural talep tablosunu kapatıyor — kart TaleplerPage (Tur 49-Y2, eski sessiz boşluk giderildi)"),
}
# Gizlenen sayfa "veri yetkiniz … kapsamıyor" demeli (useKapsamDisi), boş listeyi "kayıt yok" gibi göstermemeli.
# Tur 49-Y2: Talepler düzeltildi (useKapsamDisi + liste ucu kapsam_disi) → istisna kalmadı.
SESSIZ_ISTISNA: dict = {}


def _oku_sayfa(dosya: str) -> str:
    import os
    kok = os.path.join(os.path.dirname(__file__), "..", "web", "src")
    with open(os.path.join(kok, *dosya.split("/")), encoding="utf-8") as f:
        return f.read()


def _sayfa_sabitleri(dosya: str) -> set:
    return {s for s in re.findall(r"'(/api/[^']*)'", _oku_sayfa(dosya))
            if not s.startswith("/api/export/") and not s.endswith(("/excel", ".xlsx"))}


def siniflanmamis(acilis: dict = ACILIS, ikincil: dict = IKINCIL) -> list:
    hatalar = []
    for yol, (dosya, _ekran, uclar) in sorted(acilis.items()):
        yollar = {u.split("?")[0] for u in uclar}
        for s in sorted(_sayfa_sabitleri(dosya)):
            if s not in yollar and s not in ikincil:
                hatalar.append(f"/{yol}: {s} sınıflanmamış — ACILIS'a (sayfanın ekranıyla 200) ya da IKINCIL'e gerekçeyle")
    return hatalar


def test_d1_sayfa_sabitleri_siniflanmis():
    assert siniflanmamis() == []
    assert all(g.strip() for g in IKINCIL.values()) and all(g.strip() for _t, g in KURAL_KAPSAM_DISI.values())
    assert all(g.strip() for _t, g in KAPALI_KAPSAM_DISI.values())
    assert all(g.strip() for g in SESSIZ_ISTISNA.values()) and set(SESSIZ_ISTISNA) <= set(KAPALI_KAPSAM_DISI)


def test_d1_detektor_siniflanmamis_cagri_kirmizi():
    """Kasten kırmızı: Teklifler'in grup çekmecesi sabiti sınıflamadan düşerse yakalanır."""
    ikincil = {k: v for k, v in IKINCIL.items() if k != "/api/quotes/comparisons/{key}"}
    assert siniflanmamis(ikincil=ikincil) == [
        "/teklifler: /api/quotes/comparisons/{key} sınıflanmamış — ACILIS'a (sayfanın ekranıyla 200) ya da IKINCIL'e gerekçeyle"]


def _tek_ekranli(admin_client, ekran: str):
    from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil
    ad = f"t49y-{ekran}"
    pid = _profil(admin_client, ad, ekranlar=[ekran])
    _kullanici(admin_client, ad, pid)
    return _istemci(ad)


def acilis_hatalari(admin_client, acilis: dict = ACILIS) -> list:
    hatalar = []
    for yol, (_dosya, ekran, uclar) in sorted(acilis.items()):
        c = _tek_ekranli(admin_client, ekran)
        for u in uclar:
            r = c.get(u)
            if r.status_code != 200:
                hatalar.append(f"/{yol} (yalnız '{ekran}'): {u} → {r.status_code}")
    return hatalar


def test_d2_her_sayfa_acilis_uclari_kendi_ekraniyla_200(admin_client, db_path):
    from tests import test_firma_yetki_detektor as D
    D._seed(db_path)
    assert acilis_hatalari(admin_client) == []


def test_d2_detektor_baska_ekrana_bagli_uc_kirmizi(admin_client, db_path):
    """Kasten kırmızı: Teklifler açılışına sipariş listesi ucu girmiş gibi → yalnız Teklifler açık profilde 403 yakalanır."""
    from tests import test_firma_yetki_detektor as D
    D._seed(db_path)
    sahte = {"teklifler": (ACILIS["teklifler"][0], "teklifler", ACILIS["teklifler"][2] + [f"/api/orders/{_Q}"])}
    assert acilis_hatalari(admin_client, sahte) == [f"/teklifler (yalnız 'teklifler'): /api/orders/{_Q} → 403"]


def _kural_altinda_gizlenen_sayfalar(admin_client, db_path, ad):
    from tests import test_firma_yetki_detektor as D
    from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil
    D._seed(db_path)
    pid = _profil(admin_client, ad, kurallar=[{"field": "evrak_tipi", "values": ["PO001"]}],
                  ekranlar=sorted({e for _d, e, _u in ACILIS.values()}))
    _kullanici(admin_client, ad, pid)
    c = _istemci(ad)

    def _bos(j):
        return isinstance(j, dict) and (j.get("total") in (0, None) and not j.get("data"))

    disi, bayrakli = set(), set()
    for yol, (_dosya, _ekran, uclar) in ACILIS.items():
        u = uclar[0] if yol != "teklifler" else uclar[1]          # sayfanın ana listesi
        r = c.get(u)
        assert r.status_code == 200, (yol, u, r.status_code)
        j = r.json()
        bayrak = isinstance(j, dict) and (j.get("kapsam_disi") or (j.get("basis") or {}).get("kapsam_disi"))
        # basis.kapsam_disi tek başına yetmez: Ürünler/Tedarikçiler listesi dolu döner, yalnız teklif/cari SÜTUNU kapsam dışı
        if _bos(j) and (bayrak or not _bos(admin_client.get(u).json())):
            disi.add(yol)
            if isinstance(j, dict) and j.get("kapsam_disi"):
                bayrakli.add(yol)
    return disi, bayrakli, set(c.get("/api/auth/me").json()["veri_yetkisi_kapsam_disi"])


def _sessiz(sayfalar):
    return {y for y, (tur, _g) in sayfalar.items() if f"useKapsamDisi('{tur}')" not in _oku_sayfa(ACILIS[y][0])}


def test_d3_sutun_kurali_altinda_kapsam_disi_sayfalar_yalniz_listede(admin_client, db_path):
    """Tur 49-Y2 (karar C): sipariş tipi kuralı teklif/talebi gizlemez — gizlenen sayfa kümesi KURAL_KAPSAM_DISI (boş),
    /me kapsam dışı yalnız cari."""
    disi, _b, me = _kural_altinda_gizlenen_sayfalar(admin_client, db_path, "t49y-kural")
    assert me == {"cari"} | {t for t, _g in KURAL_KAPSAM_DISI.values()}, me
    assert disi == set(KURAL_KAPSAM_DISI), "sütun kuralında verisi gizlenen sayfa kümesi değişti — KURAL_KAPSAM_DISI'nı gerekçeyle güncelle"
    assert _sessiz(KURAL_KAPSAM_DISI) == set(SESSIZ_ISTISNA) & set(KURAL_KAPSAM_DISI)


def test_d3_kural_tabloyu_kapatinca_sayfa_kapsam_disi_der(kapali_tablolar, admin_client, db_path):
    """Kural teklif/talep tablosunu kapatınca (eski fail-closed) gizlenen sayfalar KAPALI_KAPSAM_DISI'dır; liste ucu
    `kapsam_disi` bildirir ve sayfa useKapsamDisi kartını çizer (Talepler: Tur 49-Y2'de sessiz boşluk giderildi)."""
    disi, bayrakli, me = _kural_altinda_gizlenen_sayfalar(admin_client, db_path, "t49y-kapali")
    assert {t for t, _g in KAPALI_KAPSAM_DISI.values()} <= me
    assert disi == set(KAPALI_KAPSAM_DISI), disi
    assert bayrakli == set(KAPALI_KAPSAM_DISI), "gizlenen sayfanın liste ucu kapsam_disi bildirmiyor: " + str(disi - bayrakli)
    assert _sessiz(KAPALI_KAPSAM_DISI) == set(SESSIZ_ISTISNA), "gizlenen sayfa 'veri yetkiniz kapsamıyor' demiyor (sessiz boş liste)"
