"""Tur 35-A — yetki küçükleri (madde 3–5). Veriler uydurma.

3) `/ara` ekran kataloğunda DEĞİL ve her profilde açık (33-A kararı) — ama bu bir "listede yok → açık" kazası olmasın:
   arayüz rota tablosunda (web/src/auth/yetki.tsx) AÇIKÇA ortak yol olarak tanımlı, sunucu eşlemesinde ucu ORTAK.
   Detektör: App.tsx'teki her üst rota ya ekran tablosunda (YOL_EKRAN → katalog anahtarı), ya ortak yollarda, ya da
   bilinçli istisna listesinde; K('ekran', …) sarmalayıcısı tablodaki anahtarla aynı.
4) Eski `PUT /api/auth/users/{uid}/veri-yetkisi` kaldırıldı (arayüzde çağıran yok; bilinmeyen kurallı özel profili
   kaydedemiyordu) — kural yazımı profil düzenlemesinden (`PUT /api/auth/profiller/{id}`).
5) `VeriYetkisi.tsx` ölü bölümü (eski tek-kullanıcı ekranı) yok · Ekip ayar yanıtında anlamsız `roller` alanı yok.
"""
import os
import re

from fastapi.routing import APIRoute

from app import yetki_profili as YP
from tests import test_firma_yetki_detektor as D
from tests.test_firma_yetki_detektor import _kural_ver

KOK = os.path.join(os.path.dirname(__file__), "..")
WEB = os.path.join(KOK, "web", "src")


def _oku(*parca):
    with open(os.path.join(WEB, *parca), encoding="utf-8") as f:
        return f.read()


# ── 3) /ara rota kataloğunda tutarlı ────────────────────────────────────────────────────────────────────────────────

# Ekran tablosunda olmayan üst rotalar — bilinçli istisnalar (gerekçeli). Yeni rota buraya değil tabloya girer.
ISTISNA = {
    "*": "bulunamadı sayfası",
    "ds": "tasarım sistemi örneği — RequireAdmin (yalnız Yönetici), gezinmede yok",
}


def _yetki_tablolari():
    m = _oku("auth", "yetki.tsx")
    blok = re.search(r"export const YOL_EKRAN[^=]*= \{(.*?)\n\}", m, re.S)
    assert blok, "YOL_EKRAN bulunamadı"
    yol_ekran = dict(re.findall(r"'?([a-z-]+)'?:\s*'([a-z_]+)'", blok.group(1)))
    ortak = re.search(r"export const ORTAK_YOLLAR[^=]*= new Set\(\[(.*?)\]\)", m, re.S)
    assert ortak, "ORTAK_YOLLAR (her profilde açık yollar) yetki.tsx'te açıkça tanımlı olmalı"
    return yol_ekran, set(re.findall(r"'([a-z-]+)'", ortak.group(1)))


def test_ara_yolu_ortak_olarak_acikca_tanimli_ve_ucu_ortak():
    yol_ekran, ortak = _yetki_tablolari()
    assert "ara" in ortak and "ara" not in yol_ekran
    assert YP.ESLEME["GET /api/ara"] == YP.ORTAK                      # sunucu: uç her profilde, sonuç tür bazında
    assert "ara" not in YP.EKRAN_ANAHTARLARI                          # katalogda değil (açılıp kapanmaz)
    assert not (ortak & set(yol_ekran)), "bir yol hem ortak hem ekranlı olamaz"


def test_her_ust_rota_ekran_tablosunda_ya_da_ortak_ya_da_istisna():
    yol_ekran, ortak = _yetki_tablolari()
    assert set(yol_ekran.values()) <= set(YP.EKRAN_ANAHTARLARI), "tablo katalog dışı anahtar taşıyor"
    app = _oku("App.tsx")
    yollar = re.findall(r'<Route\s+path="([^"]+)"', app)
    assert yollar, "App.tsx rotaları okunamadı"
    hatalar = []
    for y in yollar:
        ilk = y.split("/")[0]
        if ilk not in yol_ekran and ilk not in ortak and ilk not in ISTISNA:
            hatalar.append(f"{y}: ekran tablosunda / ortak yollarda yok")
    # K('ekran', …) sarmalayıcısı tablodaki anahtarla aynı (kapı ile menü/yolAcik aynı ekrana bakar)
    for y, k in re.findall(r'<Route\s+path="([^"]+)"\s+element=\{K\(\'([a-z_]+)\'', app):
        if yol_ekran.get(y.split("/")[0]) != k:
            hatalar.append(f"{y}: K('{k}') ≠ YOL_EKRAN[{y.split('/')[0]!r}]={yol_ekran.get(y.split('/')[0])!r}")
    # ortak yollar ekran kapısına (K) sarılmaz
    for y in ortak:
        if re.search(rf'<Route\s+path="{re.escape(y)}"\s+element=\{{K\(', app):
            hatalar.append(f"{y}: ortak yol ekran kapısına sarılmış")
    assert hatalar == []


def test_ara_her_tek_ekranli_profilde_acik_sonuc_ture_gore(admin_client, db_path):
    """Matris: yalnız Raporlar açık profil (çekmece açan ekranı yok) de /api/ara'yı çağırır (ekran_kapali değil);
    çekmece türü sonuçları (sipariş/tedarikçi/ürün) gelmez — süzme services/arama.py'de, burada yalnız gözlenir."""
    from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil
    D._seed(db_path)
    pid = _profil(admin_client, "Yalniz raporlar 35a", None, ekranlar=["raporlar"])
    _kullanici(admin_client, "m35a_rapor", pid)
    c = _istemci("m35a_rapor")
    r = c.get("/api/ara", params={"q": "PO"})
    assert r.status_code == 200, r.text
    assert not {g.get("tur") for g in r.json().get("gruplar", [])} & {"siparis", "tedarikci", "urun"}


# ── 4) eski PUT /veri-yetkisi kaldırıldı ───────────────────────────────────────────────────────────────────────────

def test_eski_veri_yetkisi_put_ucu_kaldirildi(admin_client, db_path):
    from app.main import app
    D._seed(db_path)
    uid = D._izleyici_ac(admin_client, "eski_uc_35a", [D.A])
    r = admin_client.put(f"/api/auth/users/{uid}/veri-yetkisi", json={"kurallar": []})
    assert r.status_code in (404, 405), r.status_code
    yollar = {(m, r.path) for r in app.routes if isinstance(r, APIRoute) for m in r.methods}
    assert ("PUT", "/api/auth/users/{uid}/veri-yetkisi") not in yollar
    assert "PUT /api/auth/users/{uid}/veri-yetkisi" not in YP.ESLEME


def test_kural_profil_duzenlemesiyle_yazilir_bilinmeyen_kural_korunur(admin_client, db_path):
    """Yerine geçen yol: özel profil PUT'u — göçten kalan (bugün doğrulanamayan) alan korunarak kayıt yapılabilir."""
    import sqlite3
    D._seed(db_path)
    uid = D._izleyici_ac(admin_client, "kural_35a", [D.A])
    assert _kural_ver(admin_client, uid, [{"field": "evrak_tipi", "values": ["PO001"]}]).status_code == 200
    u = next(x for x in admin_client.get("/api/auth/users").json() if x["id"] == uid)
    pid = u["profil"]["id"]
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO access_profile_rules(profile_id, field, value) VALUES(?,?,?)", (pid, "alan:silinmis_35a", "x"))
    c.commit()
    c.close()
    r = _kural_ver(admin_client, uid, [{"field": "evrak_tipi", "values": ["PO001"]},
                                       {"field": "alan:silinmis_35a", "values": ["x"]}])
    assert r.status_code == 200, r.text
    beklenen = {"evrak_tipi": ["PO001"], "alan:silinmis_35a": ["x"]}
    # yanıt ve yeniden okuma: bilinmeyen eski kural KORUNDU (sessizce düşmedi), bilinen kural yazıldı
    for kurallar in (r.json()["kurallar"], admin_client.get(f"/api/auth/profiller/{pid}").json()["kurallar"]):
        assert {k["field"]: sorted(v["value"] if isinstance(v, dict) else v for v in k["values"])
                for k in kurallar} == beklenen, kurallar
    c = sqlite3.connect(db_path)
    satirlar = sorted(c.execute("SELECT field, value FROM access_profile_rules WHERE profile_id=?", (pid,)).fetchall())
    c.close()
    assert satirlar == [("alan:silinmis_35a", "x"), ("evrak_tipi", "PO001")]
    # yeni değer eklenemez (yalnız korunur/daralır) — kural listesi değişmez
    _kural_ver(admin_client, uid, [{"field": "alan:silinmis_35a", "values": ["x", "y"]}], beklenen=400)
    assert {k["field"] for k in admin_client.get(f"/api/auth/profiller/{pid}").json()["kurallar"]} == set(beklenen)


# Kullanıcı başına eski uç: şablonlu (`{uid}`), şablon dizesi (`${u.id}`), sabit kimlik (`/7/`) — alt yollar
# (`/veri-yetkisi/onizleme`) ve `/api/auth/veri-yetkisi/alanlar` (kullanıcısız) hariç.
_ESKI_UC = re.compile(r"users/(?:\{[^}]*\}|\$\{[^}]*\}|[^/'\"`\s]+)/veri-yetkisi(?![/\w-])")


def test_arayuzde_eski_tek_kullanici_veri_yetkisi_cagrisi_yok():
    """Kod VE test (sahte sunucu yanıtı dahil) eski `PUT /users/{uid}/veri-yetkisi` ucunu anmaz; ayrıca aynı satırda
    'PUT' + 'veri-yetkisi' yok (yol başka biçimde kurulsa da yakalanır)."""
    hatalar = []
    for kok, _d, dosyalar in os.walk(WEB):
        for ad in dosyalar:
            if not ad.endswith((".ts", ".tsx")) or ad == "schema.d.ts":
                continue
            yol = os.path.relpath(os.path.join(kok, ad), WEB)
            for no, satir in enumerate(open(os.path.join(kok, ad), encoding="utf-8"), 1):
                if _ESKI_UC.search(satir) or ("veri-yetkisi" in satir and re.search(r"['\"]PUT['\"]", satir)):
                    hatalar.append(f"{yol}:{no}")
    assert hatalar == []


def test_eski_cagri_detektoru_kendi_sinamasi():
    for s in ("send('PUT', '/api/auth/users/{uid}/veri-yetkisi', {})", "fetch(`/api/auth/users/${u.id}/veri-yetkisi`)",
              "if (p === '/api/auth/users/7/veri-yetkisi') return"):
        assert _ESKI_UC.search(s), s
    for s in ("'/api/auth/users/{uid}/veri-yetkisi/onizleme'", "'/api/auth/veri-yetkisi/alanlar'", "?bolum=veri-yetkisi"):
        assert not _ESKI_UC.search(s), s


# ── 5) ölü kod ve anlamsız alan ────────────────────────────────────────────────────────────────────────────────────

def test_veri_yetkisi_eski_bolumu_yok():
    m = _oku("pages", "ayarlar", "VeriYetkisi.tsx")
    assert not re.search(r"function (VeriYetkisiBolumu|KuralPaneli|GorurSayisi|useOnizleme)", m)
    assert "/veri-yetkisi/onizleme" not in m and "'PUT'" not in m


def test_ekip_ayar_yanitinda_roller_alani_yok(admin_client):
    g = admin_client.get("/api/ekip/ayar")
    assert g.status_code == 200 and "roller" not in g.json(), g.json()
    p = admin_client.post("/api/ekip/ayar", json={})
    assert p.status_code == 200 and "roller" not in p.json(), p.text
    sema = _oku("api", "schema.d.ts")
    blok = re.search(r"AyarYaniti: \{(.*?)\n        \};", sema, re.S)
    assert blok and "roller" not in blok.group(1)
