"""Tur 53-P6 — yetki çekirdeği (Mesaj 38 §6: S1=B sınırlı devir, S2=B "Siparişler: tümü / yalnız kendi").

S1 (yetki devri): rolde `iceri_aktar` açık olan yönetici-dışı kullanıcı içe aktarma uçlarını, Veri düzeltme'yi, Öğrenilen
başlıkları, Yüklemeler listesini ve YALNIZ son yüklemenin geri alınmasını kullanır; `tanimlar` Kod sözlüğü · Birim eşleme ·
Kişi eşleme · Kategoriler'i açar. Silme / komple silme / fabrika ayarı / yedek / kullanıcı / rol / hesap kuralı / sistem
uçları yöneticide kalır. Devir yalnız TAM veri kapsamlı rolde etkindir. Eski profil (satır yok) bugünkü gibi kapalı.

S2 ("kendi"): kullanıcıya bağlı ERP satınalmacı adlarının siparişleri dışında HİÇBİR uçta sipariş yok (gezgin: her
GET /api/** ucu — test_firma_yetki_detektor deseni). Bağlı ad yoksa sessiz boş değil 409 + neden. Tümü = bugünkü.
"""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

import test_firma_yetki_detektor as FD
from tests.test_t14f_veri_yonetimi import SH, SM, _uygula, _yukle

KENDI_ADI = "Uyd Alici A"                  # FD tohumu: yalnız A-SIPARIS-2 (PO_A2) bu satınalmacının
# Başka satınalmacıların siparişlerine ait, yalnız sipariş/kalem kaydında geçen işaretler (teklif/talep/cari'de yok)
BASKA_SIPARIS_ISARETLERI = ("A-SIPARIS-1", "B-SIPARIS-9999", "B-SIPARIS-9998", "IRS-A1", "GIZLI-B-IRSALIYE",
                            "GIZLI-B-IRS2", FD.ALICI_ORTAK, "GIZLI-B-ALICI")
PAROLA = "Gecici-1234"


# ── Ortam ────────────────────────────────────────────────────────────────────────────────────────────────────────────

def _kullanici(admin, ad, *, ek=(), cikar=(), kendi=None, sat_adi=None, tum=True, firmalar=None, giris=True,
               beklenen=200):
    """Özel profilli izleyici: veri ekranları + tüm özel anahtarlar (+ek −cikar); `kendi` → siparis_kapsami."""
    from app import yetki_profili as YP
    uid = FD._izleyici_ac(admin, ad, firmalar=firmalar, tum=tum)
    pid = next(x for x in admin.get("/api/auth/users").json() if x["id"] == uid)["profil"]["id"]
    p = admin.get(f"/api/auth/profiller/{pid}").json()
    ekranlar = (set(YP.VERI_EKRANLARI) | set(YP.OZEL_ANAHTAR_KUMESI) | set(ek)) - set(cikar)
    govde = {"ad": p["ad"], "aciklama": p.get("aciklama"), "tum_firmalar": tum, "firmalar": firmalar or [],
             "kurallar": [], "ekranlar": sorted(ekranlar)}
    if kendi is not None:
        govde["siparis_kapsami"] = "kendi" if kendi else "tumu"
    r = admin.put(f"/api/auth/profiller/{pid}", json=govde)
    assert r.status_code == beklenen, r.text
    if sat_adi:
        r = admin.put(f"/api/auth/users/{uid}", json={"satinalmaci_adlari": [sat_adi]})
        assert r.status_code == 200, r.text
    c = None
    if giris:
        from app.main import app
        c = TestClient(app)
        FD._giris(c, ad, PAROLA, f"{ad.capitalize()}-Sifre-2026")
    return c, uid, pid


# Yönetici dışına AÇILMAYAN uçlar (yöntem, yol, gövde) — devir izni olan kullanıcıya da 403
YONETICIDE_KALAN = [
    ("GET", "/api/auth/users", None), ("GET", "/api/auth/profiller", None),
    ("POST", "/api/auth/profiller", {"ad": "x"}), ("GET", "/api/users/satinalmaci-adlari", None),
    ("GET", "/api/settings/", None), ("PUT", "/api/settings/teslim_esik", {"value": 1}),
    ("POST", "/api/ekip/ayar", {}), ("GET", "/api/ayarlar/kurallar", None), ("GET", "/api/ayarlar/bekleyen", None),
    ("GET", "/api/settings/yayin", None), ("GET", "/api/settings/denetim", None),
    ("GET", "/api/settings/backups", None), ("POST", "/api/settings/backups", None),
    ("DELETE", "/api/settings/backups", {"adlar": []}), ("POST", "/api/settings/backups/x.db/restore", None),
    ("GET", "/api/settings/veri/durum", None),
    ("POST", "/api/settings/veri/sayim", {"islem": "sil", "firmalar": [FD.A]}),
    ("POST", "/api/settings/veri/uygula", {"islem": "sil", "firmalar": [FD.A]}),
    ("POST", "/api/settings/veri/sayim", {"islem": "sifirla"}),
    ("POST", "/api/settings/veri/uygula", {"islem": "fabrika"}),
    ("POST", "/api/settings/veri/sayim", {"islem": "yetim"}),
    ("GET", "/api/settings/nakliye/oneri", None),
]
# İçeri aktar izniyle açılan uçlar (okuma) — izin yoksa 403
ICERI_AKTAR_OKUMA = ["/api/import/runs", "/api/import/data-types", "/api/import/ogrenilen", "/api/settings/templates",
                     "/api/settings/anahtar-cakisma", "/api/veri-duzeltme/ozet", "/api/veri-duzeltme/benzer?varlik=urun",
                     "/api/veri-duzeltme/kayit", "/api/settings/veri/ilerleme"]
# Tanımlar izniyle açılan uçlar (okuma) — izin yoksa 403
TANIMLAR_OKUMA = ["/api/categories/", "/api/categories/kategorisiz", "/api/settings/birim-esleme",
                  "/api/ekip/kisi-esleme"]


def _istek(c, yontem, yol, govde):
    return c.request(yontem, yol, json=govde) if govde is not None else c.request(yontem, yol)


def _hepsi_403(c, uclar):
    kotu = []
    for yontem, yol, govde in uclar:
        r = _istek(c, yontem, yol, govde)
        if r.status_code != 403:
            kotu.append(f"{yontem} {yol} -> {r.status_code}: {r.text[:120]}")
    assert kotu == [], "yönetici dışına açılmamalıydı:\n" + "\n".join(kotu)


# ── S1: içe aktarma devri ────────────────────────────────────────────────────────────────────────────────────────────

def test_iceri_aktar_izni_yukleme_veri_bakimi_ve_son_yuklemeyi_geri_alma(admin_client, db_path):
    ice, _, _ = _kullanici(admin_client, "aktaran", ek={"iceri_aktar"})
    me = ice.get("/api/auth/me").json()
    assert "iceri_aktar" in me["ekranlar"] and "tanimlar" not in me["ekranlar"]
    assert me["yetki_devri"] == {"iceri_aktar": True, "tanimlar": False}
    # yükleme (dosya) — yönetici dışı kullanıcı
    r1 = _yukle(ice, SH, [["S-1", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Vida", 100, "10.03.2024"]], SM,
                "orders")["import_run_id"]
    r2 = _yukle(ice, SH, [["S-2", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Pul", 50, "11.03.2024"]], SM,
                "orders")["import_run_id"]
    for yol in ICERI_AKTAR_OKUMA:
        r = ice.get(yol)
        assert r.status_code == 200, (yol, r.status_code, r.text[:200])
    assert ice.get(f"/api/import/runs/{r2}").status_code == 200
    # yalnız SON yükleme geri alınır (P3 kapısı aynen): eski yükleme 409, son yükleme geri alınır
    s = ice.post("/api/settings/veri/sayim", json={"islem": "geri_al", "run_id": r1})
    assert s.status_code == 409 and "Yalnız son yükleme geri alınır" in s.json()["detail"]
    _sj, u = _uygula(ice, {"islem": "geri_al", "run_id": r2})
    assert u.status_code == 200, u.text
    c = sqlite3.connect(db_path)
    try:
        assert [r[0] for r in c.execute("SELECT order_no FROM purchase_orders ORDER BY order_no")] == ["S-1"]
    finally:
        c.close()
    # silme / komple silme / fabrika / yedek / kullanıcı / rol / kural / sistem: yönetici
    _hepsi_403(ice, YONETICIDE_KALAN)
    # Tanımlar izni yok
    _hepsi_403(ice, [("GET", y, None) for y in TANIMLAR_OKUMA]
               + [("POST", "/api/settings/sozluk", {"field": "firma_kodu", "code": "A1", "label": "x"})])


def test_tanimlar_izni_kod_sozlugu_birim_kisi_kategori(admin_client, db_path):
    FD._seed(db_path)
    tan, _, _ = _kullanici(admin_client, "tanimci", ek={"tanimlar"})
    assert tan.get("/api/auth/me").json()["yetki_devri"] == {"iceri_aktar": False, "tanimlar": True}
    for yol in TANIMLAR_OKUMA:
        r = tan.get(yol)
        assert r.status_code == 200, (yol, r.status_code, r.text[:200])
    r = tan.post("/api/settings/sozluk", json={"field": "firma_kodu", "code": "A01", "label": "Uyd Firma Adi"})
    assert r.status_code == 200, r.text
    r = tan.post("/api/categories/", json={"name": "Uyd Yeni Kategori"})
    assert r.status_code in (200, 201), r.text
    # sözlük düzenleyici görünümü (yönetici gibi tam liste) — hazır alanlar gelir
    assert "firma_kodu" in json.dumps(tan.get("/api/settings/sozluk").json())
    _hepsi_403(tan, YONETICIDE_KALAN)
    _hepsi_403(tan, [("GET", y, None) for y in ICERI_AKTAR_OKUMA])


def test_izinsiz_ve_eski_profil_bugunku_gibi_403(admin_client, db_path):
    """Satırı OLMAYAN eski profil: yeni izinler KAPALI (VARSAYILAN_ACIK_OZEL'de değil). İzleyici yerleşiği de almaz."""
    from app import yetki_profili as YP
    izs, _, pid = _kullanici(admin_client, "izinsiz")
    c = sqlite3.connect(db_path)
    try:
        c.execute("DELETE FROM access_profile_screens WHERE profile_id=? AND screen_key IN ('iceri_aktar','tanimlar')",
                  (pid,))
        c.commit()
    finally:
        c.close()
    me = izs.get("/api/auth/me").json()
    assert me["yetki_devri"] == {"iceri_aktar": False, "tanimlar": False}
    assert me["siparis_kapsami"] == {"secim": "tumu", "durum": "tumu", "neden": None}
    _hepsi_403(izs, [("GET", y, None) for y in ICERI_AKTAR_OKUMA + TANIMLAR_OKUMA] + YONETICIDE_KALAN
               + [("POST", "/api/settings/veri/sayim", {"islem": "geri_al", "run_id": 1})])
    assert not (YP.YONETIM_DEVREDILIR & YP.IZLEYICI_EKRANLARI)
    assert not (YP.YONETIM_DEVREDILIR & YP.VARSAYILAN_ACIK_OZEL)
    izleyici = next(p for p in admin_client.get("/api/auth/profiller").json()["profiller"] if p["yerlesik"] == "izleyici")
    assert not ({"iceri_aktar", "tanimlar"} & set(izleyici["ekranlar"]))


def test_devir_yalniz_tam_kapsamli_rolde(admin_client, db_path):
    """Firma kısıtlı / "kendi" / satınalmacı adını görmeyen rolde devir açılamaz (400); veritabanına zorla yazılsa da
    okumada düşer (403)."""
    FD._seed(db_path)
    _kullanici(admin_client, "dar1", ek={"iceri_aktar"}, tum=False, firmalar=[FD.A], giris=False, beklenen=400)
    _kullanici(admin_client, "dar2", ek={"tanimlar"}, kendi=True, giris=False, beklenen=400)
    _kullanici(admin_client, "dar3", ek={"iceri_aktar"}, cikar={"kisi.satinalmaci_adi"}, giris=False, beklenen=400)
    dar, _, pid = _kullanici(admin_client, "dar4", tum=False, firmalar=[FD.A])
    c = sqlite3.connect(db_path)
    try:
        c.execute("UPDATE access_profile_screens SET enabled=1 WHERE profile_id=? AND screen_key IN "
                  "('iceri_aktar','tanimlar')", (pid,))
        c.commit()
    finally:
        c.close()
    assert dar.get("/api/auth/me").json()["yetki_devri"] == {"iceri_aktar": False, "tanimlar": False}
    _hepsi_403(dar, [("GET", y, None) for y in ICERI_AKTAR_OKUMA + TANIMLAR_OKUMA])


def test_kopya_profil_devri_tasir_yonetici_kopyasi_tasimaz(admin_client, db_path):
    _, _, pid = _kullanici(admin_client, "kaynak", ek={"iceri_aktar", "tanimlar"}, giris=False)
    k = admin_client.post(f"/api/auth/profiller/{pid}/kopyala", json={"ad": "Kaynak kopya"}).json()
    assert {"iceri_aktar", "tanimlar"} <= set(k["ekranlar"])
    yon = next(p for p in admin_client.get("/api/auth/profiller").json()["profiller"] if p["yerlesik"] == "yonetici")
    ky = admin_client.post(f"/api/auth/profiller/{yon['id']}/kopyala", json={"ad": "Yonetici kopya"}).json()
    assert not ({"iceri_aktar", "tanimlar", "ayarlar"} & set(ky["ekranlar"]))


# ── F: satınalmacı adı kapalıyken Ekip ───────────────────────────────────────────────────────────────────────────────

def test_ad_kapali_rolde_ekip_satinalmaci_403_kisi_icermeyen_calisir(admin_client, db_path):
    FD._seed(db_path)
    g, _, _ = _kullanici(admin_client, "adkapali", cikar={"kisi.satinalmaci_adi"})
    for yol, q in (("/api/ekip/ozet", {}), ("/api/ekip/ozet", {"rol": "satinalmaci"}),
                   ("/api/ekip/kisi/x", {"rol": "satinalmaci"})):
        r = g.get(yol, params=q)
        assert r.status_code == 403 and r.json()["detail"] == "Bu rol satınalmacı adlarını görmez", (yol, q, r.text)
    for yol, q in (("/api/ekip/ozet", {"rol": "talepci"}), ("/api/ekip/ozet", {"rol": "onayci"}),
                   ("/api/ekip/onay-zinciri", {})):
        assert g.get(yol, params=q).status_code == 200, (yol, q)


# ── S2: "Siparişler: yalnız kendi" ───────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def kendi_ortam(admin_client, db_path):
    FD._seed(db_path)
    _ayirt_edici_tutarlar(db_path)
    k, uid, pid = _kullanici(admin_client, "kendici", kendi=True, sat_adi=KENDI_ADI)
    return admin_client, k, uid, pid, db_path


# Tur 53-P7 (KAPI T1): başka satınalmacıların siparişlerine AYIRT EDİCİ tutarlar — tohumdaki her başka veri (teklif, cari,
# kendi siparişi) 1e8'in altında; bu tutarlar ve onları içeren HER toplam/ortalama 1e9'un üstünde kalır. "Kendi"
# kullanıcısının yanıtında (JSON sayıları, X-Basis, xlsx hücreleri, metin) 1e9 üstü sayı = başkasının siparişi sızdı.
BASKA_TUTARLAR = {FD.PO_A1: 3_000_000_011.11, FD.PO_B: 3_000_000_022.22, FD.PO_B_ORTAK: 3_000_000_033.33}
SAYI_ESIGI = 1_000_000_000


def _ayirt_edici_tutarlar(db_path):
    c = sqlite3.connect(db_path)
    try:
        for po, t in BASKA_TUTARLAR.items():
            c.execute("UPDATE order_items SET quantity = 1, received_qty = MIN(COALESCE(received_qty, 0), 1), "
                      "unit_price = ?, amount_excl_tax = ?, amount_incl_tax = ? WHERE order_id = ?",
                      (t, t, round(t * 1.18, 2), po))
        c.commit()
    finally:
        c.close()


def _isaretler(r):
    metin, sayilar = FD._metin_ve_sayilar(r)
    out = [m for m in BASKA_SIPARIS_ISARETLERI if m in metin]
    buyuk = [x for x in sayilar if abs(x) >= SAYI_ESIGI]
    if buyuk:
        out.append(f"başka satınalmacının tutarı/toplamı: {buyuk[:3]}")
    return out


def test_kendi_kapsaminda_baska_satinalmacinin_siparisi_hicbir_ucta_yok(kendi_ortam):
    _, k, _, _, _ = kendi_ortam
    me = k.get("/api/auth/me").json()
    assert me["siparis_kapsami"] == {"secim": "kendi", "durum": "kendi", "neden": None}
    assert me["kapsam_kisitli"] is True
    liste = k.get("/api/orders/").json()
    assert [o["order_no"] for o in liste["data"]] == ["A-SIPARIS-2"], liste
    assert k.get(f"/api/orders/{FD.PO_A1}").status_code == 404
    # detektör canlı: yönetici aynı tohumda ayırt edici tutarları görür (sayı denetimi gerçekten bir şey arıyor)
    assert _isaretler(kendi_ortam[0].get("/api/suppliers/")), "detektör ölü: yönetici tedarikçi listesinde tutar yok"
    sizinti, cagri, ok, uclar = [], 0, 0, {}
    for path, _ya, url, q, r, _b, _v in FD._gez(k):
        if path == "/api/ara" and r.status_code == 200:
            r = FD._AraSonucu(r)               # aranan metin yanıtta geri söylenir — veri değil
        cagri += 1
        ok += r.status_code == 200
        b = _isaretler(r)
        if b:
            sizinti.append(f"{url} {q} -> {r.status_code}: {b[:4]}")
            uclar.setdefault(path, sizinti[-1])
    assert cagri >= 300 and ok >= 200, (cagri, ok)
    assert sizinti == [], (f"BAŞKA SATINALMACININ SİPARİŞİ GÖRÜNDÜ ({len(sizinti)} çağrı, {len(uclar)} uç):\n"
                           + "\n".join(uclar.values()))


def test_kendi_kapsami_onun_gozuyle_ve_paylasimda_da_gecerli(kendi_ortam):
    from app.services.hazir_raporlar import RAPOR
    admin, _, uid, pid, _ = kendi_ortam
    gorulen = []
    for q in [{"hazir_id": h} for h in RAPOR]:
        gorulen += _isaretler(admin.get(f"/api/raporlar/hazir/{q['hazir_id']}"))
        r = admin.get("/api/raporlar/alici-gorunumu", params={"hedef_tur": "kullanici", "hedef_id": uid, "tam": True,
                                                             **q})
        assert r.status_code in (200, 403, 404), (q, r.status_code, r.text[:200])
        assert not _isaretler(r), (q, _isaretler(r))
    assert gorulen, "detektör ölü: yöneticinin hazır raporlarında başka satınalmacının siparişi hiç geçmiyor"


def test_kendi_bagli_ad_yoksa_409_acik_neden(admin_client, db_path):
    from app import yetki_profili as YP
    FD._seed(db_path)
    k, _, _ = _kullanici(admin_client, "adsiz", kendi=True)
    me = k.get("/api/auth/me").json()
    assert me["siparis_kapsami"] == {"secim": "kendi", "durum": "ad_bagli_degil", "neden": YP.ERP_ADI_BAGLI_DEGIL}
    for yol in ("/api/orders/", "/api/orders/items", "/api/acik-siparisler/liste", "/api/talepler/",
                "/api/export/orders.xlsx", "/api/raporlar/hazir/tedarikci-harcama", "/api/ara?q=SIPARIS",
                "/api/analytics/kpis", "/api/suppliers/"):
        r = k.get(yol)
        assert r.status_code == 409, (yol, r.status_code, r.text[:200])
        assert r.json()["detail"] == YP.ERP_ADI_BAGLI_DEGIL
        assert r.headers.get("X-Siparis-Kapsami") == "ad-bagli-degil"


def test_kendi_ve_ad_gizli_celismez(admin_client, db_path):
    """kendi=açık + ad=kapalı: kapsam ham sütunda uygulanır (yalnız kendi siparişi), ad yanıtta yok (P5)."""
    FD._seed(db_path)
    k, _, _ = _kullanici(admin_client, "kendigizli", kendi=True, sat_adi=KENDI_ADI, cikar={"kisi.satinalmaci_adi"})
    d = k.get("/api/orders/").json()["data"]
    assert [o["order_no"] for o in d] == ["A-SIPARIS-2"] and all("buyer" not in o for o in d)
    assert KENDI_ADI not in k.get("/api/orders/").text
    assert k.get("/api/auth/me").json()["satinalmaci_adlari"] == []


def test_kendi_secimi_profilde_kalir_kopyalanir_eski_istemci_genisletmez(admin_client, db_path):
    from app import yetki_profili as YP
    _, uid, pid = _kullanici(admin_client, "kalici", kendi=True, sat_adi=KENDI_ADI, giris=False)
    p = admin_client.get(f"/api/auth/profiller/{pid}").json()
    assert p["siparis_kapsami"] == "kendi"
    # siparis_kapsami göndermeyen (eski) istemci düzenlemesi kapsamı korur
    r = admin_client.put(f"/api/auth/profiller/{pid}", json={
        "ad": p["ad"], "aciklama": p.get("aciklama"), "tum_firmalar": True, "firmalar": [], "kurallar": [],
        "ekranlar": sorted(set(p["ekranlar"]) | set(p["ozel_anahtarlar"]))})
    assert r.status_code == 200 and r.json()["siparis_kapsami"] == "kendi", r.text
    assert admin_client.post(f"/api/auth/profiller/{pid}/kopyala", json={"ad": "Kalici kopya"}).json()[
        "siparis_kapsami"] == "kendi"
    bozuk = {"ad": p["ad"], "aciklama": p.get("aciklama"), "tum_firmalar": True, "firmalar": [], "kurallar": [],
             "ekranlar": sorted(set(p["ekranlar"]) | set(p["ozel_anahtarlar"])), "siparis_kapsami": "x"}
    assert admin_client.put(f"/api/auth/profiller/{pid}", json=bozuk).status_code == 400
    kat = admin_client.get("/api/auth/ekranlar").json()
    assert [s["deger"] for s in kat["siparis_kapsamlari"]] == list(YP.SIPARIS_KAPSAMLARI)
    assert kat["yetki_devri"]["anahtarlar"] == ["iceri_aktar", "tanimlar"]
    assert "tanimlar" in [e["anahtar"] for e in kat["ekranlar"]]


def test_tumu_bugunku_yanit_birebir(admin_client, db_path):
    """Hiç dokunulmamış profil (satır yok = tümü) ile kendi→tümü'ye döndürülmüş profil gezinin TAMAMINDA aynı yanıtı alır;
    tümü kapsamında tüm siparişler görünür (detektör canlı)."""
    import test_t53_satinalmaci_gizli as P5
    FD._seed(db_path)
    eski, _, _ = _kullanici(admin_client, "tumueski")
    don, _, pid = _kullanici(admin_client, "tumudon", kendi=True, sat_adi=KENDI_ADI)
    p = admin_client.get(f"/api/auth/profiller/{pid}").json()
    r = admin_client.put(f"/api/auth/profiller/{pid}", json={
        "ad": p["ad"], "aciklama": p.get("aciklama"), "tum_firmalar": True, "firmalar": [], "kurallar": [],
        "ekranlar": sorted(set(p["ekranlar"]) | set(p["ozel_anahtarlar"])), "siparis_kapsami": "tumu"})
    assert r.status_code == 200 and r.json()["siparis_kapsami"] == "tumu"
    c = sqlite3.connect(db_path)
    try:
        assert c.execute("SELECT COUNT(*) FROM access_profile_screens WHERE profile_id=? AND screen_key=?",
                         (pid, "kapsam.siparis_kendi")).fetchone()[0] == 0          # tümü = satır yok (eski biçim)
    finally:
        c.close()
    h_eski = P5._gezi_haritasi(eski, "tumueski")
    h_don = P5._gezi_haritasi(don, "tumudon")
    fark = [k for k in h_eski if h_eski[k] != h_don.get(k)]
    # oturum / ekran kataloğu / alıcı listesi / kendi gönderdikleri (kullanici_id = kendi kimliği) / "Benim verilerim"
    # (kendi adı bağlı olan kullanıcıda dolu) kullanıcıya özgü
    fark = [k for k in fark if not k[0].startswith(("/api/auth/me", "/api/auth/ekranlar", "/api/raporlar/alicilar",
                                                    "/api/raporlar/gonderilenler"))]
    assert fark == [], f"tümü profili farklı yanıt aldı: {fark[:10]}"
    nolar = [o["order_no"] for o in don.get("/api/orders/").json()["data"]]
    assert sorted(nolar) == ["A-SIPARIS-1", "A-SIPARIS-2", "B-SIPARIS-9998", "B-SIPARIS-9999"], nolar
