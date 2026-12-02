"""Tur 53-P7 — DOGRULAMA-53-YETKI düzeltmeleri (KAPI hükümleri T2 · Ş1 · Ş2 · Ş4; T1 test_t53_yetki_devri'de).

T2: devir izinli (iceri_aktar + tanimlar) kullanıcı için ROTA İÇGÖZLEMİNDEN türeyen detektör — devredilebilir küme
    dışındaki HER uç (GET/POST/PUT/DELETE) 2xx DÖNMEZ (403; gövde doğrulaması önce gelirse 422). Küme elle yazılmaz:
    uç ESLEME'de yoksa / YONETICI ise / koşulu kullanıcının açık anahtarlarıyla sağlanmıyorsa / bağımlılık zincirinde
    require_admin varsa YASAK. Ek: izinli uçların tehlikeli gövde varyantları (veri/sayim·uygula islem≠geri_al,
    içe aktarma replace) da yasak.
Ş1: son-yükleme kapısı bakım kilidinin İÇİNDE değerlendirilir (yapısal: kapı çağrıldığı anda kilit tutuluyor).
Ş2: devredilen kullanıcı 'tümünü değiştir' (replace) kipini kullanamaz (dosya, yapıştırma, paket) — 403; merge serbest.
Ş4: gelen rapor kaydı okunurken rol satınalmacı adını gizliyorsa satınalmacı sütunları/değerleri ayıklanır.
"""
import json
import sqlite3
from datetime import datetime

import pytest
from fastapi.routing import APIRoute

import test_firma_yetki_detektor as FD
from tests.test_t14f_veri_yonetimi import SH, SM, _uygula, _xlsx, _yukle, XLSX
from tests.test_t53_yetki_devri import _kullanici

DEVIR = {"iceri_aktar", "tanimlar"}
PAROLA = "Gecici-1234"


def _yol_doldur(path: str) -> str:
    out = path
    for parca in path.split("{")[1:]:
        ad = parca.split("}", 1)[0]
        out = out.replace("{" + ad + "}", "x.db" if ad.endswith(":path") else "1")
    return out


def _yasak_rotalar(acik):
    """(yöntem, yol) — devirli kullanıcıya AÇILMAMASI gereken her uç; rota tablosu + ESLEME + bağımlılık zincirinden."""
    from app import yetki_profili as YP
    from app.auth import require_admin
    from app.main import app
    yasak, izinli = [], []
    for r in app.routes:
        if not isinstance(r, APIRoute) or not r.path.startswith("/api/") or r.path in FD.KAPISIZ_SERBEST:
            continue
        admin_zinciri = require_admin in FD._bagimliliklar(r.dependant)
        for m in sorted(r.methods - {"HEAD", "OPTIONS"}):
            deger = YP.ESLEME.get(f"{m} {r.path}")
            if deger is None or deger == YP.YONETICI or admin_zinciri or not YP.kosul_saglanir(deger, acik):
                yasak.append((m, r.path))
            else:
                izinli.append((m, r.path))
    return yasak, izinli


@pytest.fixture
def devirli(admin_client, db_path):
    FD._seed(db_path)
    c, uid, pid = _kullanici(admin_client, "devirli", ek=DEVIR)
    return admin_client, c, uid, pid


def test_devirli_kullanici_devredilebilir_kume_disinda_hicbir_uc_2xx_donmez(devirli):
    from app import yetki_profili as YP
    from app.database import get_db
    admin, c, uid, _ = devirli
    conn = get_db()
    try:
        acik = YP.kullanici_etkin(conn, uid).acik
    finally:
        conn.close()
    assert DEVIR <= acik                               # devir gerçekten etkin (tam kapsam)
    yasak, izinli = _yasak_rotalar(acik)
    # türetme canlı: devredilen uçlar izinli, yönetim uçları yasak tarafta
    assert ("POST", "/api/import/apply") in izinli and ("GET", "/api/categories/") in izinli
    assert ("GET", "/api/ekip/kisi-esleme") in izinli and ("POST", "/api/settings/veri/uygula") in izinli
    for beklenen in (("PUT", "/api/settings/yayin"), ("PUT", "/api/settings/nakliye/kural"),
                     ("POST", "/api/auth/users"), ("PUT", "/api/auth/profiller/{pid}"),
                     ("POST", "/api/settings/backups/{name:path}/restore"), ("GET", "/api/ayarlar/bekleyen")):
        assert beklenen in yasak, beklenen
    assert len(yasak) >= 40, len(yasak)
    kotu, durumlar = [], {}
    for m, path in yasak:
        url = _yol_doldur(path)
        r = c.request(m, url, json={}) if m in ("POST", "PUT", "DELETE", "PATCH") else c.request(m, url)
        durumlar[r.status_code] = durumlar.get(r.status_code, 0) + 1
        if r.status_code not in (403, 422):
            kotu.append(f"{m} {url} -> {r.status_code}: {r.text[:120]}")
    # izinli uçların tehlikeli gövde varyantları — yönetici işi
    for islem in ("sil", "yetim", "sifirla", "fabrika", None, "bilinmeyen"):
        for yol in ("/api/settings/veri/sayim", "/api/settings/veri/uygula"):
            r = c.post(yol, json={"islem": islem, "firmalar": [FD.A], "onay": "x", "beklenen_toplam": 0})
            durumlar[r.status_code] = durumlar.get(r.status_code, 0) + 1
            if r.status_code != 403:
                kotu.append(f"POST {yol} islem={islem} -> {r.status_code}: {r.text[:120]}")
    assert kotu == [], "devirli kullanıcıya açılmamalıydı:\n" + "\n".join(kotu)
    assert durumlar.get(403, 0) >= len(yasak) * 0.9, durumlar        # ret YETKİDEN geliyor (doğrulamadan değil)


# ── Ş1 ───────────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_son_yukleme_kapisi_bakim_kilidi_icinde_degerlendirilir(admin_client, db_path, monkeypatch):
    from app.routers import settings_
    from app.services import backup
    r1 = _yukle(admin_client, SH, [["S-1", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Vida", 100, "10.03.2024"]], SM,
                "orders")["import_run_id"]
    gercek, kilitte = settings_.son_yukleme_kapisi, []

    def izle(run_id):
        kilitte.append(backup._restoring)
        return gercek(run_id)
    monkeypatch.setattr(settings_, "son_yukleme_kapisi", izle)
    _sj, u = _uygula(admin_client, {"islem": "geri_al", "run_id": r1})
    assert u.status_code == 200, u.text
    # sayım (kilitsiz, salt okur) + uygulama erken ret (kilitsiz) + uygulama KİLİT İÇİNDE (son değerlendirme)
    assert kilitte and kilitte[-1] is True, kilitte
    assert backup._restoring is False


def test_kilit_icindeki_kapi_yeni_yuklemeyi_gorur(admin_client, db_path, monkeypatch):
    """TOCTOU: erken kontrolden SONRA, kilit alınmadan önce yeni yükleme biterse kilit içindeki kapı 409 verir."""
    from app.routers import settings_
    from app.services import backup
    r1 = _yukle(admin_client, SH, [["S-1", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Vida", 100, "10.03.2024"]], SM,
                "orders")["import_run_id"]
    s = admin_client.post("/api/settings/veri/sayim", json={"islem": "geri_al", "run_id": r1}).json()
    gercek_kilit = backup.bakim_kilidi

    def araya_yukleme():
        _yukle(admin_client, SH, [["S-2", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Pul", 50, "11.03.2024"]], SM, "orders")
        return gercek_kilit()
    monkeypatch.setattr(backup, "bakim_kilidi", araya_yukleme)
    u = admin_client.post("/api/settings/veri/uygula", json={
        "islem": "geri_al", "run_id": r1, "onay": s["onay_metni"], "beklenen_toplam": s["toplam"],
        "beklenen_geri_donen": s["toplam_geri_donen"]})
    assert u.status_code == 409 and "Yalnız son yükleme geri alınır" in u.json()["detail"], u.text
    c = sqlite3.connect(db_path)
    try:
        assert [r[0] for r in c.execute("SELECT order_no FROM purchase_orders ORDER BY order_no")] == ["S-1", "S-2"]
    finally:
        c.close()


# ── Ş2 ───────────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_devirli_kullanici_tumunu_degistir_kullanamaz_merge_serbest(devirli, db_path):
    admin, c, _, _ = devirli
    assert c.get("/api/auth/me").json()["tumunu_degistir_izni"] is False
    assert admin.get("/api/auth/me").json()["tumunu_degistir_izni"] is True
    for dry in ("true", "false"):
        r = c.post("/api/import/apply", files={"file": ("u.xlsx", _xlsx(SH, [["S-9", "A1", "F", "T", "U", 1, "10.03.2024"]]),
                                                        XLSX)},
                   data={"mapping_json": json.dumps(SM), "data_type": "orders", "mode": "replace",
                         "replace_onay": "true", "dry_run": dry})
        assert r.status_code == 403 and r.json()["detail"] == "Tümünü değiştir yalnız yöneticide", r.text
    r = c.post("/api/import/paste/apply", json={
        "metin": "Sipariş No\tFirma Kodu\r\nS-9\tA1\r\n", "ilk_satir_baslik": True, "data_type": "orders",
        "mapping": {"order_no": 0, "company_code": 1}, "mode": "replace", "replace_onay": True, "dry_run": False})
    assert r.status_code == 403 and r.json()["detail"] == "Tümünü değiştir yalnız yöneticide", r.text
    # KAPI taze göz B1: büyük/küçük harf ya da tanımsız kip ne 403 ne 400 alıp merge korumalarını kapatıyordu → her yolda 400
    for mod in ("Replace", "REPLACE", "x"):
        r = c.post("/api/import/apply", files={"file": ("u.xlsx", _xlsx(SH, [["S-9", "A1", "F", "T", "U", 1, "10.03.2024"]]),
                                                        XLSX)},
                   data={"mapping_json": json.dumps(SM), "data_type": "orders", "mode": mod, "dry_run": "false"})
        assert r.status_code == 400 and r.json()["detail"]["alan"] == "mode", (mod, r.text)
        r = c.post("/api/import/paste/apply", json={
            "metin": "Sipariş No\tFirma Kodu\r\nS-9\tA1\r\n", "ilk_satir_baslik": True, "data_type": "orders",
            "mapping": {"order_no": 0, "company_code": 1}, "mode": mod, "dry_run": False})
        assert r.status_code == 400 and r.json()["detail"]["alan"] == "mode", (mod, r.text)
    # merge serbest
    j = _yukle(c, SH, [["S-1", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Vida", 100, "10.03.2024"]], SM, "orders")
    assert j["import_run_id"]


def test_paket_replace_kaynagi_devirli_kullaniciya_403_merge_kabul(devirli):
    """Paketteki GERÇEK kaynakla (dosya + tür kararı): replace 403 (kaynak/tür doğrulamasından sonra, kip kapısı);
    aynı kaynak merge ile kabul edilir."""
    _, c, _, _ = devirli
    v = _xlsx(SH, [["S-7", "A1", "Uyd Firma A", "Uyd Ted", "Uyd Vida", 10, "10.03.2024"]])
    p = c.post("/api/import/paket", files=[("files", ("s.xlsx", v, XLSX))])
    assert p.status_code == 200, p.text
    pj = p.json()
    k = pj["kaynaklar"][0]["kaynak"]
    for govde in ({"kaynaklar": [{"kaynak": k, "veri_turu": "orders", "mapping": SM, "mode": "replace",
                                  "replace_onay": True}]},
                  {"turler": [{"veri_turu": "orders", "mapping": SM, "kaynaklar": [k], "mode": "replace",
                               "replace_onay": True}]}):
        for dry in (True, False):
            r = c.post(f"/api/import/paket/{pj['paket']}/uygula", json={**govde, "dry_run": dry})
            assert r.status_code == 403 and r.json()["detail"] == "Tümünü değiştir yalnız yöneticide", r.text
    r = c.post(f"/api/import/paket/{pj['paket']}/uygula", json={"kaynaklar": [
        {"kaynak": k, "veri_turu": "orders", "mapping": SM, "mode": "merge", "gerekce": "deneme"}], "dry_run": True})
    assert r.status_code == 200, r.text


# ── Ş4 ───────────────────────────────────────────────────────────────────────────────────────────────────────────────

AD = "Uyd Gizli Alici"


def _gelen_yaz(db_path, uid, ozet, dosya=None, kapsam=None):
    c = sqlite3.connect(db_path)
    try:
        cur = c.execute("INSERT INTO gelen_raporlar(kullanici_id, hazir_id, olusma, kapsam, baslik, ozet_json, dosya_yolu) "
                        "VALUES (?,?,?,?,?,?,?)", (uid, None, datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                                    json.dumps(kapsam, ensure_ascii=False) if kapsam else None,
                                                    "Elle rapor", json.dumps(ozet, ensure_ascii=False), dosya))
        c.commit()
        return cur.lastrowid
    finally:
        c.close()


def test_gelen_rapor_ad_gizli_rolde_satinalmaci_sutunu_ayiklanir(admin_client, db_path):
    FD._seed(db_path)
    gizli, guid, _ = _kullanici(admin_client, "gelengizli", cikar={"kisi.satinalmaci_adi"})
    acik, auid, _ = _kullanici(admin_client, "gelenacik")
    ozet = {"tur": "kayitli", "soru": "S", "cevap": "c", "sayilar": [],
            "sutunlar": [{"anahtar": "_etiket", "baslik": "Tedarikçi"}, {"anahtar": "buyer", "baslik": "Alıcı"},
                         {"anahtar": "f:satinalmaci", "baslik": "Satınalmacı"},
                         {"anahtar": "k1", "baslik": "Satınalmacı"}, {"anahtar": "tutar", "baslik": "Tutar"}],
            "satirlar": [{"_etiket": "Ted A", "buyer": AD, "f:satinalmaci": AD, "k1": AD, "tutar": 5,
                          "ic": {"alici": AD, "alicilar": [AD]}}],
            "satir_sayisi": 1, "dayanak": None, "veri_yok": False}
    g_gizli = _gelen_yaz(db_path, guid, ozet, dosya="1-x.xlsx")
    g_acik = _gelen_yaz(db_path, auid, ozet, dosya="2-x.xlsx")
    r = gizli.get(f"/api/raporlar/gelen/{g_gizli}")
    assert r.status_code == 200, r.text
    assert AD not in r.text, r.text
    oz = r.json()["ozet"]
    assert [s["anahtar"] for s in oz["sutunlar"]] == ["_etiket", "tutar"]
    assert oz["satirlar"] == [{"_etiket": "Ted A", "tutar": 5, "ic": {}}]
    assert r.json()["dosya"] is False
    assert AD not in gizli.get("/api/raporlar/gelen").text
    d = gizli.get(f"/api/raporlar/gelen/{g_gizli}/dosya")
    assert d.status_code == 403 and "satınalmacı" in d.json()["detail"]
    # ad görünen rol: özet birebir (ayıklama yok)
    ra = acik.get(f"/api/raporlar/gelen/{g_acik}").json()
    assert ra["ozet"]["satirlar"][0]["buyer"] == AD and len(ra["ozet"]["sutunlar"]) == 5


def test_gelen_rapor_kapsam_suzgecindeki_satinalmaci_adi_ad_gizli_rolde_cikarilir(admin_client, db_path):
    """KAPI taze göz B2: zamanlamanın süzgeç listesi (`kapsam.f`) `satinalmaci:<ad>` taşır; ad gizli rolde liste ve
    dosya kapanır, diğer süzgeçler kalır. Ad görünen rolde aynen."""
    FD._seed(db_path)
    gizli, guid, _ = _kullanici(admin_client, "kapsamgizli", cikar={"kisi.satinalmaci_adi"})
    acik, auid, _ = _kullanici(admin_client, "kapsamacik")
    ozet = {"tur": "hazir", "soru": "S", "cevap": "c", "sayilar": [], "sutunlar": [{"anahtar": "tutar", "baslik": "Tutar"}],
            "satirlar": [{"tutar": 5}], "satir_sayisi": 1, "dayanak": None, "veri_yok": False}
    kapsam = {"f": [f"satinalmaci:{AD}", "firma:A1"], "firmalar": None}
    g_gizli = _gelen_yaz(db_path, guid, ozet, dosya="3-x.xlsx", kapsam=kapsam)
    g_acik = _gelen_yaz(db_path, auid, ozet, dosya="4-x.xlsx", kapsam=kapsam)
    r = gizli.get(f"/api/raporlar/gelen/{g_gizli}")
    assert r.status_code == 200, r.text
    assert AD not in r.text and r.json()["kapsam"]["f"] == ["firma:A1"], r.text
    assert r.json()["dosya"] is False
    assert AD not in gizli.get("/api/raporlar/gelen").text
    assert gizli.get(f"/api/raporlar/gelen/{g_gizli}/dosya").status_code == 403
    assert acik.get(f"/api/raporlar/gelen/{g_acik}").json()["kapsam"]["f"] == kapsam["f"]
