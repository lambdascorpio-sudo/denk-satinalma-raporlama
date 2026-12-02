"""DETEKTÖR (Tur 53-P5 · Mesaj 38 §9): rolde "Satınalmacı adlarını görür" (`kisi.satinalmaci_adi`) KAPALIYSA sunucu
satınalmacı adını HİÇBİR yanıtta göndermez — alan "gizli" diye işaretlenmez, hiç yoktur.

Uç listesi SABİT DEĞİL (test_firma_yetki_detektor gezgini): uygulamanın kendi rotalarından (app.routes) her GET /api/**
ucu, yol parametreleri doldurularak ve bilinen sorgu varyantlarıyla gezilir. Yeni uç eklenince kendiliğinden kapsanır.
Ek olarak KAYNAK TARAMASI: `app/` altında satınalmacı alanına dokunan (buyer · satinalmaci · BUYER_SQL) her dosya
aşağıdaki İNCELENDİ listesinde olmalı — listede olmayan yeni dosya kırmızı (yüzeyi büyüten kişi gizlemeyi düşünmek
zorunda kalır).

Denetim (kapalı profil, `ekip.kisi` AÇIK — en geniş izinle bile sızmamalı):
  - değer: tohumdaki satınalmacı adlarından (standart `buyer` + eski serbest `extra.satinalmaci`) hiçbiri yanıtta yok
    (JSON metni · xlsx hücreleri · csv/metin · X-Basis);
  - alan: JSON'da `buyer` / `alici*` anahtarı, sütun/alan kataloğunda satınalmacı girdisi, xlsx'te "Satınalmacı"
    başlığı yok;
  - satınalmacıyla süzme/gruplama/kırılım isteği 403 (alanı "yok" saymak sessizce yanlış toplam verirdi).
Açık profil (anahtar satırı YOK = eski profil, ve anahtar açık): adlar görünür (detektör canlı) ve iki profil BİREBİR
aynı yanıtı alır (varsayılan açık = bugünkü davranış). Yönetici her zaman görür.
"""
import io
import json
import re
import sqlite3
from datetime import datetime
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

import test_firma_yetki_detektor as FD

ANAHTAR = "kisi.satinalmaci_adi"
ESKI_ALICI = "Eski Alici Isareti"          # eski içe aktarma: ad yalnız serbest alan `extra.satinalmaci`'da
ADLAR = (FD.ALICI_ORTAK, "Uyd Alici A", "GIZLI-B-ALICI", ESKI_ALICI)
ETIKET = "Satınalmacı"
# Satınalmacı alanının katalog/sütun/boyut adları (tablo kataloğu, süzgeç alanı, rapor motoru boyutu, serbest sütun)
SUTUN_ADLARI = frozenset({"buyer", "alan:buyer", "alan:satinalmaci", "f:satinalmaci", "f:buyer", "f:alan:satinalmaci",
                          "f:alan:buyer"})
ALAN_ANAHTARLARI = ("key", "field", "dim", "alan", "sutun", "kolon")
YASAK_JSON_ANAHTARLARI = frozenset({"buyer", "alici", "alicilar", "alici_kisi_id"})

# ── Kaynak taraması: satınalmacı alanına dokunan dosyalar + nasıl ele alındığı (yeni dosya = kırmızı) ───────────────
INCELENDI = {
    "app/database.py": "gölge purchase_orders görünümü: buyer NULL, extra satınalmacı anahtarları çıkar; field_registry",
    "app/auth.py": "firma_kapsami bağlama ad-gizli bayrağını koyar",
    "app/yetki_profili.py": "anahtar tanımı (varsayılan AÇIK)",
    "app/filters.py": "kişi alanı izni ad anahtarına bağlı; satınalmacı süzgeci 403; kendi adı yok",
    "app/main.py": "yalnız yorum",
    "app/routers/auth.py": "/me kendi adları boş; kullanıcı yönetimi yalnız Yönetici",
    "app/routers/orders.py": "liste/kalem/çekmece: buyer anahtarı çıkar",
    "app/routers/acik_siparisler.py": "kırılım 403; tablo/Excel sütunu çıkar",
    "app/routers/views.py": "benim görünümü süzgeci yok; görünüm durumundan satınalmacı sütunu/süzgeci çıkar",
    "app/routers/yonetici.py": "alici / alicilar anahtarları çıkar",
    "app/routers/ekip.py": "P1 dosyası (dokunulmadı): Ekip satınalmacı rolü adları gölge görünümden NULL okur",
    "app/routers/import_.py": "yalnız Yönetici (içe aktarma şablonu)",
    "app/routers/settings_.py": "yalnız Yönetici",
    "app/services/analytics/acik_siparis.py": "satır buyer anahtarı çıkar; kırılım 403 (router)",
    "app/services/analytics/donem_ozeti.py": "kişi kırılımı ad anahtarı kapalıyken yok (quotes ucu)",
    "app/services/arama.py": "dizin gölge görünümden (ad NULL) + önbellek anahtarı ad-gizli bayrağını taşır",
    "app/services/ekip/hesap.py": "BUYER_SQL gölge görünümden NULL okur",
    "app/services/hazir_raporlar.py": "satınalmacı sütunlu hazır raporlar katalogda yok / 403",
    "app/services/importer.py": "yalnız içe aktarma (Yönetici)",
    "app/services/ornek_veri.py": ("Tur 94-C: uydurma örnek satırlara buyer yazar, normal içe aktarma hattından yükler "
                                   "(require_admin / yerel kurulum); yanıt yalnız sayım, alanı göndermez"),
    "app/services/rapor_motoru.py": "satınalmacı boyutu katalogda yok, gruplama 403",
    "app/services/tablo_filtre.py": "tablo kataloğundan buyer sütunu çıkar",
    "app/services/tanima/atama.py": "yalnız içe aktarma eşlemesi (Yönetici)",
    "app/services/tanima/ogrenme.py": "yalnız içe aktarma eşlemesi (Yönetici)",
    "app/services/zenginlestirme.py": "yalnız içe aktarma (Yönetici)",
    "app/services/analytics/icgoru.py": "önbellek anahtarı ad-gizli bayrağını taşır",
    "app/routers/analytics.py": "Keşfet satınalmacı boyutu 403 (rapor motoruyla aynı kural)",
    "app/routers/quotes.py": "dönem özeti kişi (satınalmacı) kırılımı ad anahtarı kapalıyken null",
    "app/routers/raporlar.py": "Tur 53-P7 Ş4: gelen rapor özeti okunurken ad kapalıysa satınalmacı sütunu ayıklanır, "
                               "dosya 403 (test_t53_p7_denetim)",
    "app/services/rapor_paylasim.py": "alıcı / 'onun gözüyle' kapsamı alıcının ad anahtarını taşır",
    "app/routers/export.py": ("Tur 60-A: Yönetici Excel'i ad kapalıyken Alıcı sütununu hiç yazmaz (yonetici._kart "
                              "ayıklar) · Tur 60-A2: Pazarlık / Kategori Excel'inde alıcı alanı yok"),
}
_KAYNAK_DESENI = re.compile(r"buyer|satinalmaci", re.IGNORECASE | re.ASCII)
_KOK = Path(__file__).resolve().parent.parent


def test_kaynak_taramasi_satinalmaci_dosyalari_incelendi():
    bulunan = sorted(str(p.relative_to(_KOK)).replace("\\", "/") for p in (_KOK / "app").rglob("*.py")
                     if _KAYNAK_DESENI.search(p.read_text(encoding="utf-8")))
    yeni = [f for f in bulunan if f not in INCELENDI]
    assert not yeni, ("satınalmacı alanına dokunan YENİ dosya — ad anahtarı kapalıyken alanı göndermediğini sağla ve "
                      f"INCELENDI listesine yaz: {yeni}")
    assert len(bulunan) >= 20, bulunan          # tarama gerçekten koşuyor


# ── Ortam ────────────────────────────────────────────────────────────────────────────────────────────────────────────

def _tohum(db_path):
    FD._seed(db_path)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET buyer = NULL, extra = ? WHERE id = ?",
              (json.dumps({"satinalmaci": ESKI_ALICI}), FD.PO_B_ORTAK))
    c.execute("INSERT INTO field_registry(key, label, entity, source) VALUES ('satinalmaci', 'Satinalmaci eski', "
              "'purchase_orders', 'serbest')")
    c.commit()
    c.close()


def _profil_kur(admin, uid, anahtar_acik: bool):
    """Kullanıcının özel profili: tüm firmalar, tüm veri ekranları + Yönetici Göstergeleri + tüm özel anahtarlar
    (ekip.kisi dahil); satınalmacı adı anahtarı `anahtar_acik`."""
    from app import yetki_profili as YP
    u = next(x for x in admin.get("/api/auth/users").json() if x["id"] == uid)
    pid = u["profil"]["id"]
    p = admin.get(f"/api/auth/profiller/{pid}").json()
    ekranlar = set(YP.VERI_EKRANLARI) | YP.GIZLI_EKRANLAR | set(YP.OZEL_ANAHTAR_KUMESI)
    if not anahtar_acik:
        ekranlar.discard(ANAHTAR)
    r = admin.put(f"/api/auth/profiller/{pid}", json={
        "ad": p["ad"], "aciklama": p.get("aciklama"), "tum_firmalar": True, "firmalar": [], "kurallar": [],
        "ekranlar": sorted(ekranlar)})
    assert r.status_code == 200, r.text
    return pid


def _kullanici(admin, ad, anahtar_acik, kendi_adi=None):
    uid = FD._izleyici_ac(admin, ad, tum=True)
    pid = _profil_kur(admin, uid, anahtar_acik)
    if kendi_adi:
        r = admin.put(f"/api/auth/users/{uid}", json={"satinalmaci_adlari": [kendi_adi]})
        assert r.status_code == 200, r.text
    from app.main import app
    c = TestClient(app)
    FD._giris(c, ad, "Gecici-1234", f"{ad.capitalize()}-Sifre-2026")
    return c, pid


def _gorunumler(admin, db_path, uid):
    """Görünüm sütunları yüzeyi: yöneticinin PAYLAŞILAN görünümleri (satınalmacı süzgeci + Benim verilerim; tablo
    görünümü satınalmacı sütunu/koşulu/sıralaması) ve kapalı kullanıcının KENDİ eski görünümü (anahtar kapanmadan önce
    kaydedilmiş: aynı durum doğrudan tabloya)."""
    for govde in ({"name": "Alici suzgeci", "screen": "siparisler", "shared": True,
                   "state": {"f": ["satinalmaci:Uyd Alici A"], "benim": True}},
                  {"name": "Alici tablosu", "screen": "tablo-siparisler", "shared": True,
                   "state": {"tablo": "siparisler", "tf": ["buyer:icerir:Uyd Alici A"], "siralama": "buyer:asc",
                             "sutunlar": ["order_no", "buyer", "alan:satinalmaci"]}}):
        r = admin.post("/api/views", json=govde)
        assert r.status_code == 200, r.text
    c = sqlite3.connect(db_path)
    for ekran, durum in (("siparisler", {"f": ["satinalmaci:Uyd Alici A"], "benim": True}),
                         ("tablo-siparisler", {"tablo": "siparisler", "tf": ["buyer:icerir:Uyd Alici A"],
                                               "siralama": "buyer:desc", "sutunlar": ["order_no", "buyer"]})):
        c.execute("INSERT INTO saved_views(user_id, name, screen, state, shared) VALUES (?,?,?,?,0)",
                  (uid, "Kendi " + ekran, ekran, json.dumps(durum)))
    c.commit()
    c.close()


@pytest.fixture
def ortam(admin_client, db_path):
    _tohum(db_path)
    gizli, gizli_pid = _kullanici(admin_client, "satgizli", False, kendi_adi="Uyd Alici A")
    uid = next(u["id"] for u in admin_client.get("/api/auth/users").json() if u["username"] == "satgizli")
    _gorunumler(admin_client, db_path, uid)
    return admin_client, gizli, gizli_pid, db_path


# ── Denetim ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def _yanit_govdeleri(resp):
    """(metin, json gövdeleri, xlsx hücre metinleri)."""
    metin, _ = FD._metin_ve_sayilar(resp)
    govdeler, hucreler = [], []
    basis = resp.headers.get("X-Basis")
    if basis:
        govdeler.append(json.loads(basis))
    ct = resp.headers.get("content-type", "")
    if "spreadsheetml" in ct:
        wb = openpyxl.load_workbook(io.BytesIO(resp.content))
        hucreler = [str(v) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for v in row
                    if v is not None]
    elif "json" in ct:
        govdeler.append(resp.json())
    return metin, govdeler, hucreler


# Ekip ekranının ROL etiketi ("Satınalmacı" rolü: rol_etiket / bos_durum / kapsam.alan) alan değil roldür; ad taşımaz
# (Ekip satınalmacı rolünün adları gölge görünümden NULL gelir — kişi listesi boş). Ekip uçları P1 dosyası (ekip.py),
# bu pakette değişmedi: rolün 403'e çevrilmesi KAPI kararı (RAPOR-53-P5). Ad ve alan anahtarı denetimi burada da tam.
ETIKET_ISTISNA_ONEK = ("/api/ekip/",)


def _alan_bulgulari(x, yol="$", etiket=True):
    out = []
    if isinstance(x, dict):
        for k, v in x.items():
            if k in YASAK_JSON_ANAHTARLARI:
                out.append(f"{yol}.{k} anahtarı")
            if k in ALAN_ANAHTARLARI and isinstance(v, str) and (v in SUTUN_ADLARI or v == "satinalmaci"):
                out.append(f"{yol}.{k}={v}")
            out += _alan_bulgulari(v, f"{yol}.{k}", etiket)
    elif isinstance(x, list):
        for i, v in enumerate(x):
            if isinstance(v, str) and v in SUTUN_ADLARI:
                out.append(f"{yol}[{i}]={v}")
            out += _alan_bulgulari(v, f"{yol}[{i}]", etiket)
    elif etiket and isinstance(x, str) and x == ETIKET:
        out.append(f"{yol}='{ETIKET}'")
    return out


def _bulgular(resp, path=""):
    metin, govdeler, hucreler = _yanit_govdeleri(resp)
    kucuk = metin.casefold()
    out = [f"ad '{a}'" for a in ADLAR if a.casefold() in kucuk]
    for g in govdeler:
        out += _alan_bulgulari(g, etiket=not path.startswith(ETIKET_ISTISNA_ONEK))
    out += [f"xlsx hücresi '{h}'" for h in hucreler if h.strip() == ETIKET]
    return out


def _gez(istemci):
    """Her GET /api/** (gezgin) → (url, sorgu, yanıt)."""
    for path, _yol_adlari, url, q, r, _b_mi, _val in FD._gez(istemci):
        if path == "/api/ara" and r.status_code == 200:
            r = FD._AraSonucu(r)          # aranan metin yanıtta geri söylenir — veri değil
        yield path, url, q, r


def test_kapali_profilde_hicbir_get_ucu_satinalmaci_gondermez(ortam):
    _, gizli, _, _ = ortam
    sizinti, cagri, ok = [], 0, 0
    uclar = {}
    for path, url, q, r in _gez(gizli):
        cagri += 1
        if r.status_code == 200:
            ok += 1
        b = _bulgular(r, path)
        if b:
            sizinti.append(f"{url} {q} -> {r.status_code}: {b[:4]}")
            uclar.setdefault(path, sizinti[-1])          # uç başına ilk bulgu (okunur kalsın)
    assert cagri >= 300 and ok >= 200, (cagri, ok)
    assert sizinti == [], (f"SATINALMACI SIZDI ({len(sizinti)} çağrı, {len(uclar)} uç):\n"
                           + "\n".join(uclar.values()))


def test_kapali_profilde_satinalmaci_suzgec_gruplama_kirilim_403(ortam):
    _, gizli, _, _ = ortam
    istekler = [
        ("/api/orders/", {"f": "satinalmaci:Uyd Alici A"}),             # kendi adıyla bile (Benim verilerim yok)
        ("/api/orders/", {"f": "satinalmaci~icerir:Alici"}),
        ("/api/orders/", {"f": "alan:satinalmaci:" + ESKI_ALICI}),
        ("/api/filters/values", {"field": "satinalmaci"}),
        ("/api/acik-siparisler/kirilim", {"kirilim": "satinalmaci"}),
        ("/api/raporlar/calistir", {"tanim": json.dumps({"taban": "siparis", "gruplar": ["alan:satinalmaci"],
                                                          "olculer": ["siparis_sayisi"]})}),
        ("/api/raporlar/excel", {"tanim": json.dumps({"taban": "siparis", "gruplar": ["alan:satinalmaci"],
                                                      "olculer": ["siparis_sayisi"]})}),
        ("/api/analytics/breakdown", {"dim": "alan:satinalmaci"}),
        ("/api/analytics/breakdown", {"dim": "alan:buyer"}),
        ("/api/raporlar/hazir/satinalmaci", {}),
        ("/api/raporlar/hazir/acik-satinalmaci", {}),
    ]
    for url, q in istekler:
        r = gizli.get(url, params=q)
        assert r.status_code in (403, 404), f"{url} {q} -> {r.status_code}: {r.text[:300]}"
        assert not _bulgular(r), (url, q, _bulgular(r))


def test_kapali_profilde_satinalmaci_sutunu_istegi_gecersiz(ortam):
    """Tablo kataloğunda olmayan sütun (buyer) değer listesi / tablo filtresi / Excel sütunu / sıralama olarak istenirse
    katalog dışı sütun muamelesi (400/403/404) — hiçbir yolda ad dönmez."""
    _, gizli, _, _ = ortam
    for url, q in (("/api/tablolar/siparisler/degerler", {"sutun": "buyer"}),
                   ("/api/tablolar/kalemler/degerler", {"sutun": "buyer"}),
                   ("/api/acik-siparisler/tablo/degerler", {"sutun": "buyer"}),
                   ("/api/orders/", {"tf": "buyer:icerir:Alici"}),
                   ("/api/orders/items", {"tf": "buyer:esit:Uyd Alici A"}),
                   ("/api/export/orders.xlsx", {"sutunlar": "order_no,buyer"}),
                   ("/api/orders/", {"siralama": "buyer:asc"})):
        r = gizli.get(url, params=q)
        assert r.status_code in (200, 400, 403, 404), (url, q, r.status_code, r.text[:200])
        assert not _bulgular(r), (url, q, _bulgular(r))


def test_kapali_profilde_me_kendi_adlari_bos_ve_profil_anahtari_kapali(ortam):
    admin, gizli, pid, _ = ortam
    me = gizli.get("/api/auth/me").json()
    assert me["satinalmaci_adlari"] == []
    p = admin.get(f"/api/auth/profiller/{pid}").json()
    assert ANAHTAR not in p["ozel_anahtarlar"]
    katalog = admin.get("/api/auth/ekranlar").json()
    assert ANAHTAR in json.dumps(katalog, ensure_ascii=False)        # düzenleyici anahtarı listeler


def test_kapali_profilde_gorunumlerde_satinalmaci_yok(ortam):
    _, gizli, _, _ = ortam
    for q in ({}, {"screen": "siparisler"}, {"screen": "tablo-siparisler"}, {"sistem": True},
              {"screen": "siparisler", "sistem": True}):
        r = gizli.get("/api/views", params=q)
        assert r.status_code == 200, r.text
        assert len(r.json()) >= 1 or q.get("screen") is None, (q, r.json())
        assert not _bulgular(r), (q, _bulgular(r))
        assert "buyer" not in r.text and "satinalmaci" not in r.text, (q, r.text[:400])
    r = gizli.get("/api/tablolar/siparisler/varsayilan-gorunum")
    assert r.status_code == 200 and not _bulgular(r), r.text


def test_onun_gozuyle_ve_paylasimda_alicinin_ad_anahtari_uygulanir(ortam):
    """Yönetici (ad görür) raporu kapalı profilli kullanıcının gözüyle açınca ad yok: hesap kesişim kapsamında
    (rapor_paylasim → gecici_kapsam satinalmaci_gizli). Kayıtlı rapor (rapor motoru, satınalmacı grubu) da."""
    from app.services.hazir_raporlar import RAPOR
    admin, _, pid, _ = ortam
    uid = next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == "satgizli")
    r = admin.post("/api/raporlar", json={"name": "Alici raporu", "tanim": {
        "taban": "siparis", "gruplar": ["alan:satinalmaci"], "olculer": ["siparis_sayisi"]}})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert FD.ALICI_ORTAK in admin.get("/api/raporlar/calistir", params={"rapor_id": rid}).text   # yönetici görür
    istekler = [{"rapor_id": rid}] + [{"hazir_id": h} for h in RAPOR]
    for hedef_tur, hedef_id in (("kullanici", uid), ("profil", pid)):
        for q in istekler:
            r = admin.get("/api/raporlar/alici-gorunumu",
                          params={"hedef_tur": hedef_tur, "hedef_id": hedef_id, "tam": True, **q})
            assert r.status_code in (200, 403, 404), (q, r.status_code, r.text[:200])
            assert not _bulgular(r), (hedef_tur, q, _bulgular(r))


def test_kapali_profilde_excel_dosyalarinda_satinalmaci_sutunu_yok(ortam):
    admin, gizli, pid, _ = ortam
    # DOGRULAMA-60A Ş4: Yönetici Excel'leri ölçüm yapsın — profilde ekran + Excel AÇIK olmalı ve yanıt 200 olmalı
    # (403 "geçer" sayılırsa ad denetimi kör kalır)
    p = admin.get(f"/api/auth/profiller/{pid}").json()
    assert {"yonetici", "export.excel"} <= set(p["ekranlar"]) | set(p["ozel_anahtarlar"]), p
    for url, q in (("/api/export/orders.xlsx", {}), ("/api/export/order-items.xlsx", {}),
                   ("/api/export/orders.xlsx", {"kolonlar": "order_no,buyer"}),
                   ("/api/acik-siparisler/excel", {}), ("/api/acik-siparisler/excel", {"kuyruk": "baglanti"}),
                   ("/api/acik-siparisler/excel", {"kuyruk": "fatura", "alt": "faturasiz"}),
                   ("/api/export/yonetici.xlsx", {}), ("/api/export/yonetici.xlsx", {"year": 2025}),   # Tur 60-A
                   # Tur 60-A2: Pazarlık kartı / Kategori paneli Excel'i (kartlarda alıcı sütunu yok)
                   (f"/api/export/yonetici/pazarlik/{FD.SUP_A}.xlsx", {}),
                   (f"/api/export/yonetici/pazarlik/{FD.SUP_ORTAK}.xlsx", {"year": 2025}),
                   ("/api/export/yonetici/kategori/1.xlsx", {}), ("/api/export/yonetici/kategori/1.xlsx", {"year": 2025})):
        r = gizli.get(url, params=q)
        if url.startswith("/api/export/yonetici"):
            assert r.status_code == 200, (url, q, r.status_code, r.text[:200])
        assert r.status_code in (200, 400, 403), (url, q, r.status_code, r.text[:200])
        assert not _bulgular(r), (url, q, _bulgular(r))


def _gezi_haritasi(istemci, kullanici):
    """(url, sorgu) → (durum, gövde). Kullanıcıya özgü kısım (hazır rapor xlsx'inde "Hazırlayan: <kullanıcı> · <an>")
    eşitlenir: iki profil ayrı kullanıcıdır, karşılaştırılan veridir."""
    out = {}
    for _path, url, q, r in _gez(istemci):
        anahtar = (url, json.dumps(q, sort_keys=True, default=str))
        if "spreadsheetml" in r.headers.get("content-type", ""):
            # xlsx: hücre değerleri; datetime hücreleri (dosyanın oluşturulma anı, export.py `datetime.now()`) karşılaştırma dışı
            wb = openpyxl.load_workbook(io.BytesIO(r.content))
            govde = [[v for v in row if not isinstance(v, datetime)] for ws in wb.worksheets
                     for row in ws.iter_rows(values_only=True)]
        else:
            try:
                govde = r.json()
            except ValueError:
                govde = r.content.decode("utf-8", errors="replace")
        metin = json.dumps(govde, default=str, ensure_ascii=False).replace(kullanici, "#KULLANICI")
        out[anahtar] = (r.status_code, re.sub(r"\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}", "#AN", metin))
    return out


def test_acik_profil_bugunku_yanit_ve_varsayilan_acik_birebir(admin_client, db_path):
    """Satırı OLMAYAN eski profil (varsayılan AÇIK) ile anahtarı açık profil BİREBİR aynı yanıtı alır; adlar görünür
    (detektör canlı: sipariş listesi, çekmece, kalem, Excel, tablo kataloğu)."""
    _tohum(db_path)
    eski, eski_pid = _kullanici(admin_client, "sateski", True)
    acik, _ = _kullanici(admin_client, "satacik", True)
    c = sqlite3.connect(db_path)
    c.execute("DELETE FROM access_profile_screens WHERE profile_id = ? AND screen_key = ?", (eski_pid, ANAHTAR))
    c.commit()
    c.close()
    assert ANAHTAR in admin_client.get(f"/api/auth/profiller/{eski_pid}").json()["ozel_anahtarlar"]
    h_eski = _gezi_haritasi(eski, "sateski")
    h_acik = _gezi_haritasi(acik, "satacik")
    fark = [k for k in h_eski if h_eski[k] != h_acik.get(k)]
    # Oturum / ekran kataloğu / paylaşım alıcı listesi (kendisi hariç kullanıcılar) / kendi gönderdikleri (kullanici_id =
    # kendi kimliği) kullanıcıya özgüdür — veri değil
    fark = [k for k in fark if not k[0].startswith(("/api/auth/me", "/api/auth/ekranlar", "/api/raporlar/alicilar",
                                                    "/api/raporlar/gonderilenler"))]
    assert fark == [], f"varsayılan açık profil ile açık profil farklı yanıt aldı: {fark[:10]}"
    tasiyan = sorted({k[0] for k, (s, g) in h_acik.items() if s == 200 and any(a.casefold() in g.casefold() for a in ADLAR)})
    for beklenen in ("/api/orders/", f"/api/orders/{FD.PO_A1}", "/api/orders/items", "/api/export/orders.xlsx"):
        assert beklenen in tasiyan, (beklenen, tasiyan)
    sutunlar = acik.get("/api/tablolar/siparisler/sutunlar").json()
    assert "buyer" in json.dumps(sutunlar)


def test_yonetici_her_zaman_gorur(ortam):
    admin, _, _, _ = ortam
    r = admin.get(f"/api/orders/{FD.PO_A1}")
    assert r.json()["order"]["buyer"] == FD.ALICI_ORTAK
    assert FD.ALICI_ORTAK in admin.get("/api/orders/").text
    r = admin.get("/api/acik-siparisler/kirilim", params={"kirilim": "satinalmaci"})
    assert r.status_code == 200, r.text


def test_onizleme_kapali_profil_gozuyle_ad_yok(ortam):
    """Yönetici kapalı profili 'gözüyle bak' ile açınca da ad gelmez (önizleme = profilin yetkisi)."""
    admin, _, pid, _ = ortam
    r = admin.post("/api/auth/profil-onizle", json={"profile_id": pid})
    assert r.status_code == 200, r.text
    try:
        for url in ("/api/orders/", f"/api/orders/{FD.PO_A1}", "/api/export/orders.xlsx"):
            r = admin.get(url)
            assert r.status_code == 200, (url, r.status_code)
            assert not _bulgular(r), (url, _bulgular(r))
    finally:
        admin.post("/api/auth/profil-onizle/cik")
