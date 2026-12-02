"""Tur 65-B — (1) hazır raporlarda satır çıkarma envanteri: tablosu olan HER hazır raporda satır menüsünün bilgisi
(`haric_yetki`) gelir — sessiz eksik yok. Üç durum: motor eşdeğeri bağlı (çıkarılır, kopya) · satır tek kayıtta ama motor
aynı satırları veremiyor (kilitli + neden; ürün / kalemde kalıcı kural) · satır tek kayda inmiyor (toplu: kilitli + neden,
kalıcı kural yolu Ayarlar). Motorsuz ürün / kalem raporu listesi BELGELİ: bağlanan rapor listeden çıkar ve
test_t63f_hazir_esdeger.ESDEGER'e girer. (2) Ayarlar › Hariç tutma › Ekle önizlemesi: kaydetmeden önce → sonra; oracle =
kural GERÇEKTEN kurulunca sonraki önizlemenin `once`'u ve listedeki Etki sütunu. Veriler uydurma."""
import pytest

from app.routers import raporlar as RR
from app.services import hazir_raporlar as H
from app.services import haric_tutma as HT
from tests.test_hazir_raporlar import _tohum
from tests.test_t63f_haric_tutma import kur  # noqa: F401  (fixture)

# Tur 65-B envanteri: motor tanımı olmayan, satırı ürün / kalem olan hazır raporlar — motor aynı satır kümesini
# veremiyor (gerekçe her raporun `motor_yok` alanında; RAPOR-65B.md tablosu). Çıkarma kilitli + neden, kalıcı kural açık.
MOTORSUZ_URUN_KALEM = {"tek-kaynak", "fiyat-artis", "farkli-fiyat", "uzun-suredir", "donem-ozeti", "geciken-acik",
                       "acik-yaklasan", "fatura-fiyat-sapmasi", "siparis-aliskanligi", "siparis-aliskanligi-tedarikci",
                       "parcali-alim", "teslim-sozu"}
BAGLI = {"tedarikci-harcama", "urun-aralik", "en-cok-urun", "otif", "karne"}     # motor eşdeğeri (kopya ile çıkarılır)
KAPSAMLAR = [{"year": 2025}, {}]


@pytest.fixture
def veri(admin_client, db_path):
    _tohum(db_path)
    return admin_client


def test_envanter_motorsuz_urun_kalem_listesi_belgeli():
    bulunan = {r.id for r in H.RAPORLAR if not r.motor and r.tablo and r.tablo.kayit
               and r.tablo.kayit[0] in ("urun", "kalem", "*")}
    assert bulunan == MOTORSUZ_URUN_KALEM, sorted(bulunan ^ MOTORSUZ_URUN_KALEM)
    for hid in MOTORSUZ_URUN_KALEM:
        assert H.RAPOR[hid].motor_yok, hid               # bağlanmama gerekçesi yazılı
    assert {r.id for r in H.RAPORLAR if r.motor and HT.TABAN_DUZEYI.get(r.motor["taban"])} == BAGLI


def test_tablolu_her_hazir_raporda_menu_bilgisi_var_sessiz_eksik_yok(veri):
    gorulen = 0
    for r in H.RAPORLAR:
        if not r.tablo:
            continue
        for kap in KAPSAMLAR:
            x = veri.get(f"/api/raporlar/hazir/{r.id}", params=kap)
            if x.status_code != 200:
                continue
            b = x.json()
            sat = (b.get("tablo") or {}).get("satirlar") or []
            if not sat or b.get("kilit"):
                continue
            gorulen += 1
            y = b.get("haric_yetki")
            assert y, (r.id, kap)
            assert all("haric_hedef" in s for s in sat), r.id
            if r.id in BAGLI:
                assert y["cikarabilir"] is True and y["yalniz_kural"] is False, (r.id, y)
            else:
                assert y["cikarabilir"] is False and y["neden"], (r.id, y)
                assert y["yalniz_kural"] is True, r.id
            if y.get("toplu"):
                assert y["duzey"] is None and all(s["haric_hedef"] is None for s in sat), r.id
                assert y["neden"] in (RR.HAZIR_TOPLU, RR.HAZIR_TOPLU_ETKISIZ), r.id
                assert y["neden"] == (RR.HAZIR_TOPLU if y["kural_etkili"] else RR.HAZIR_TOPLU_ETKISIZ), r.id
                assert y["kural_kurabilir"] is True, r.id        # yönetici: Ayarlar yolu açık
    assert gorulen >= 20, gorulen                                # tarama boş geçmesin


def test_firma_tabanli_motor_raporu_toplu(veri):
    b = veri.get("/api/raporlar/hazir/aylik-harcama", params={"year": 2025}).json()
    y = b["haric_yetki"]
    assert y["toplu"] is True and y["duzey"] is None and y["cikarabilir"] is False
    assert y["neden"] == RR.HAZIR_TOPLU_ETKISIZ and y["kural_etkili"] is False
    # kopya ucu yine kapalı (sunucu kapısı değişmedi: firma tabanında çıkarma yok)
    g = {"duzey": "urun", "hedefler": [1], "neden": "diger", "aciklama": "Uydurma aciklama metni.", "kapsam": "rapor"}
    assert veri.post("/api/raporlar/hazir/aylik-harcama/haric/onizleme", json=g).status_code == 400


def test_toplu_raporda_izleyici_nedeni_once(kur):
    r = kur["can"].get("/api/raporlar/hazir/aylik-harcama")
    assert r.status_code == 200, r.text  # izleyici raporu görür; alan yoksa sahte yeşil olmasın
    y = r.json().get("haric_yetki")
    assert y is not None, "toplu raporda haric_yetki alanı yok"
    assert y["cikarabilir"] is False and y["neden"] not in (RR.HAZIR_TOPLU, RR.HAZIR_TOPLU_ETKISIZ)
    assert y["kural_kurabilir"] is False


# ── (2) Ayarlar › Ekle önizlemesi ───────────────────────────────────────────────────────────────────────────────────
def _on(c, duzey, hedefler, firma=None, kod=200):
    g = {"duzey": duzey, "hedefler": hedefler, **({"firma_id": firma} if firma is not None else {})}
    r = c.post("/api/ayarlar/haric-tutma/onizleme", json=g)
    assert r.status_code == kod, r.text
    return r.json()


def _kur_kurali(c, duzey, hedef, firma=None):
    g = {"duzey": duzey, "hedefler": [hedef], "neden": "yillik_anlasma", "aciklama": "Uydurma: yıllık anlaşmalı palet.",
         **({"firma_id": firma} if firma is not None else {})}
    r = c.post("/api/ayarlar/haric-tutma", json=g)
    assert r.status_code == 200, r.text
    return r.json()["kural_id"]


def test_onizleme_yazmaz_ve_kurulan_kuralla_birebir(kur):
    a = kur["admin"]
    liste0 = a.get("/api/ayarlar/haric-tutma").json()
    p = _on(a, "urun", [1])
    assert a.get("/api/ayarlar/haric-tutma").json()["kurallar"] == liste0["kurallar"]     # yazmadı
    assert p["zaten_kural"] is False and p["fark"]["kalem"] > 0 and p["fark"]["tutar"] > 0
    assert p["fark"]["kalem"] == p["once"]["kalem"] - p["sonra"]["kalem"]
    assert p["fark"]["tutar"] == pytest.approx(p["once"]["tutar"] - p["sonra"]["tutar"])
    kid = _kur_kurali(a, "urun", 1)
    kid = kid[0] if isinstance(kid, list) else kid
    etki = next(k for k in a.get("/api/ayarlar/haric-tutma").json()["kurallar"] if k["id"] == kid)["etki"]
    assert etki["kalem"] == p["fark"]["kalem"] and etki["tutar"] == pytest.approx(p["fark"]["tutar"])
    # kural kurulduktan sonra: yeni önizlemenin "önce"si eski önizlemenin "sonra"sı (etkin kural iki tarafta dışarıda)
    q = _on(a, "urun", [2])
    assert q["once"]["kalem"] == p["sonra"]["kalem"] and q["once"]["tutar"] == pytest.approx(p["sonra"]["tutar"])
    z = _on(a, "urun", [1])
    assert z["zaten_kural"] is True and z["fark"]["kalem"] == 0 and z["fark"]["tutar"] == pytest.approx(0)


def test_onizleme_firma_daraltir_kalemde_firma_yok_sayilir(kur):
    a = kur["admin"]
    tum = _on(a, "urun", [1])
    j = a.get("/api/analytics/companies").json()
    firmalar = sorted({f["id"] for f in (j["data"] if isinstance(j, dict) else j)})
    dar = [_on(a, "urun", [1], f)["fark"]["kalem"] for f in firmalar]
    assert sum(dar) == tum["fark"]["kalem"]                      # firmalara bölünen etki toplamı tüm firmalar
    kalem = _on(a, "kalem", [1])
    assert _on(a, "kalem", [1], firmalar[0])["fark"] == kalem["fark"]


def test_onizleme_yetki_ve_dogrulama(kur):
    assert kur["murat"].post("/api/ayarlar/haric-tutma/onizleme", json={"duzey": "urun", "hedefler": [1]}).status_code == 403
    _on(kur["admin"], "tedarikci", [1], kod=400)
    _on(kur["admin"], "urun", [], kod=400)
    _on(kur["admin"], "urun", ["x"], kod=400)


def test_onizleme_var_olan_kalem_kurali_zaten_kural(kur):
    # denetim 65-B: kalem kuralı kalemin firmasıyla yazılır; önizleme firmasız bakınca "zaten kural" görmüyordu (Ekle 409)
    a = kur["admin"]
    _kur_kurali(a, "kalem", 1)
    z = _on(a, "kalem", [1])
    assert z["zaten_kural"] is True and z["fark"]["kalem"] == 0
