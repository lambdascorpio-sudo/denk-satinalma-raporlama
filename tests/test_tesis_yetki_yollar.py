"""Tur 77 yetki ikinci yarısı A paketi: tesis kısıtı firma kısıtının geçtiği yan yollardan da geçer (tasarım satır 224-233).
Paylaşılan rapor kesişimi, profil önizlemesi, arama, hazır rapor ölçümü, önbellek anahtarı, /me kapsam dışı, gelen kutusu izi
ve tanım/gövde süzgeçleri. Tüm veri uydurma (tohum `tests/test_tesis_yetki_cekirdek.py`)."""
import json

import pytest
from fastapi import HTTPException

from app import yetki_profili as YP
from app.auth import KAPSAM_DISI_NEDEN, KAPSAM_DISI_TESIS_NEDEN, TESIS_YETKISIZ
from app.database import TesisKapsami, aktif_tesis, gecici_kapsam, get_db
from app.services import arama as ARA
from app.services import hazir_raporlar as H
from app.services import rapor_motoru as R
from app.services import rapor_paylasim as P
from app.services.analytics import icgoru as I
from tests.test_firma_yetki_detektor import A, _gizli_ekranlari_ac
from tests.test_tesis_yetki_cekirdek import A1, A1_ATANMAMIS, A2, SADECE_A1, _kisitli, api  # noqa: F401 (api: fikstür)

SADECE_A2 = TesisKapsami(frozenset({A2}), frozenset())
IKISI = TesisKapsami(frozenset({A1, A2}), frozenset())
BOS = TesisKapsami(frozenset(), frozenset())
HAZIR = "tedarikci-harcama"
YOK_KIMLIK = 999999


def _etkin(tesisler=None, firmalar=None, yonetici=False, acik=None, kurallar=(), kendi=False):
    return YP.Etkin(None, None, "ozel", yonetici, firmalar, kurallar, frozenset(acik if acik is not None else YP.TUM_ANAHTARLAR),
                    tesisler=tesisler, siparis_kendi=kendi)


# ── Kesişim ──────────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("bakan, hedef, beklenen", [
    (None, None, None), (None, SADECE_A1, SADECE_A1), (SADECE_A1, None, SADECE_A1), (IKISI, SADECE_A2, SADECE_A2),
    (SADECE_A1, SADECE_A2, BOS), (A1_ATANMAMIS, IKISI, SADECE_A1), (A1_ATANMAMIS, A1_ATANMAMIS, A1_ATANMAMIS),
])
def test_kesisim_tesis_kapsami(bakan, hedef, beklenen):
    """Kısıtlı alıcı paylaşılan raporda kısıtsız kalmaz; sonuç iki taraftan da geniş değil (firma kuralı)."""
    assert P.kesisim(_etkin(bakan), _etkin(hedef)).tesisler == beklenen


def test_kesisim_yonetici_bakan_hedefin_tesisiyle_sinirli():
    e = P.kesisim(_etkin(yonetici=True), _etkin(SADECE_A1))
    assert not e.yonetici and e.tesisler == SADECE_A1


def test_ayni_kapsam_tesis_farkini_gorur():
    assert P.ayni_kapsam(_etkin(SADECE_A1), _etkin(SADECE_A1))
    assert not P.ayni_kapsam(_etkin(SADECE_A1), _etkin(SADECE_A2))
    assert not P.ayni_kapsam(_etkin(None), _etkin(SADECE_A1))


def test_tesis_kapsami_istegin_kapsamini_asmaz():
    with gecici_kapsam(None, (), tesis=SADECE_A1):
        assert P._tesis_kapsami(_etkin(IKISI)) == SADECE_A1
        assert P._tesis_kapsami(_etkin(None)) == SADECE_A1
        assert P._tesis_kapsami(_etkin(SADECE_A2)) == BOS
    with gecici_kapsam(None, (), tesis=None):
        assert P._tesis_kapsami(_etkin(SADECE_A2)) == SADECE_A2


def _hazir_metni(e):
    conn = get_db()
    try:
        kul = P.kullanici_sozlugu(conn, 1, e)
    finally:
        conn.close()
    return json.dumps(P.hesapla({"hazir_id": HAZIR}, e, kul, None, None, [], yil_ez=False)["out"], ensure_ascii=False, default=str)


def test_paylasilan_rapor_kesisimle_uretilir(api):  # noqa: F811
    """Paylaşan iki tesisi, alıcı yalnız A1'i görür: A2'ye özgü tedarikçi yok. Karşıt: alıcı A2 ise var (test kör değil)."""
    assert "TEDA2" not in _hazir_metni(P.kesisim(_etkin(IKISI), _etkin(SADECE_A1)))
    assert "TEDA2" in _hazir_metni(P.kesisim(_etkin(IKISI), _etkin(SADECE_A2)))
    assert "TEDORTAK" in _hazir_metni(P.kesisim(_etkin(IKISI), _etkin(SADECE_A1)))


def test_kesisim_bos_rapor_alici_gitmez(api):  # noqa: F811
    e = P.kesisim(_etkin(SADECE_A1), _etkin(SADECE_A2))
    with pytest.raises(P.BosYetki):
        P.hesapla({"hazir_id": HAZIR}, e, {"id": 1}, None, None, [], yil_ez=False)


def test_alici_gorunumu_tesis_kesisimi_api(api):  # noqa: F811
    """"Onun gözüyle": yönetici bakan, A1 kısıtlı hedef: rapor A1'le sınırlı, kapsam metni kısıtı söyler, "aynı" denmez."""
    _, uid, _ = _kisitli(api, "hedef_a1", [A], tesisler=[A1])
    _gizli_ekranlari_ac(api, uid)
    j = api.get("/api/raporlar/alici-gorunumu", params={"hedef_tur": "kullanici", "hedef_id": uid, "hazir_id": HAZIR,
                                                        "tam": 1}).json()
    assert j["bos"] is None and j["ayni"] is False
    assert "1 tesis" in j["kapsam"]
    metin = json.dumps(j["rapor"], ensure_ascii=False)
    assert "TEDORTAK" in metin and "TEDA2" not in metin


# ── Profil önizleme ──────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("govde, siparis, kalem", [
    ({"tum_tesisler": True}, 4, 4),
    ({"tum_tesisler": False, "tesisler": [A1], "tesis_firmalari": []}, 1, 1),
    ({"tum_tesisler": False, "tesisler": [A2], "tesis_firmalari": []}, 2, 2),
    ({"tum_tesisler": False, "tesisler": [A1], "tesis_firmalari": [{"company_id": A, "tum": False, "atanmamis": True}]}, 3, 2),
    ({"tum_tesisler": False, "tesisler": [], "tesis_firmalari": [{"company_id": A, "tum": True, "atanmamis": True}]}, 4, 4),
    ({"tum_tesisler": False, "tesisler": [], "tesis_firmalari": []}, 0, 0),
])
def test_onizleme_siparis_ve_kalem_sayisi_tesisle(api, govde, siparis, kalem):  # noqa: F811
    r = api.post("/api/auth/profiller/kapsam-onizleme",
                 json={"tum_firmalar": False, "firmalar": [A], "kurallar": [], **govde})
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["siparis_sayisi"], j["kalem_sayisi"]) == (siparis, kalem)
    assert sum(t["count"] for t in j["tip_sayilari"]) == siparis


# ── Arama ────────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_arama_baska_tesis_sonucu_yok_dizin_kapsamlar_arasi_sizmaz(api):  # noqa: F811
    """A2'li kullanıcı dizini önce kurar; A1'li kullanıcı aynı veri sürümünde onun dizinini almaz."""
    a2, _, _ = _kisitli(api, "ara_a2", [A], tesisler=[A2])
    a1, _, _ = _kisitli(api, "ara_a1", [A], tesisler=[A1])
    ara = lambda c, q: c.get("/api/ara", params={"q": q})
    assert ara(a2, "URUN-A2-KOD").status_code == 200
    assert "URUNA2ADI" in ara(a2, "URUN-A2-KOD").text
    assert "URUNA2ADI" not in ara(a1, "URUN-A2-KOD").text
    assert "URUNA1ADI" in ara(a1, "URUN-A1-KOD").text


def test_arama_isitma_kapsami_tesis_tasir(api):  # noqa: F811
    a1, _, _ = _kisitli(api, "isit_a1", [A], tesisler=[A1])
    conn = get_db()
    try:
        kapsamlar = ARA.kullanici_kapsamlari(conn, 6)
    finally:
        conn.close()
    assert any(k[0] == frozenset({A}) and k[2] == SADECE_A1 for k in kapsamlar)
    ARA.dizin_isit()
    assert aktif_tesis() is None
    assert "URUNA2ADI" not in a1.get("/api/ara", params={"q": "URUN-A2-KOD"}).text


# ── Hazır rapor ölçümü ───────────────────────────────────────────────────────────────────────────────────────────────

def test_hazir_kilit_kapsamsiz_olcum_tesisi_acar_ve_geri_doner(api, monkeypatch):  # noqa: F811
    """Sütun tesis kapsamında boş ama yüklü: "şu sütunu yükle" denmez. Ölçüm bilerek kısıtsız, blok bitince kısıt döner."""
    goruldu = []

    def eksik(conn, r, std):
        goruldu.append(aktif_tesis())
        return ["ornek"] if aktif_tesis() is not None else []

    monkeypatch.setattr(H, "_eksik_sutunlar", eksik)
    with gecici_kapsam(None, (), tesis=SADECE_A1):
        assert H.kilit(None, H.RAPOR[HAZIR], {}) == H.KAPSAMDA_VERI_YOK
        assert aktif_tesis() == SADECE_A1
    assert goruldu == [SADECE_A1, None]


# ── Önbellek ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_onbellek_anahtari_kisit_yokken_birebir_eski(api):  # noqa: F811
    with gecici_kapsam(None, (), tesis=None):
        assert I.buyuk_anahtar("t", ("e",)) == ("t", I.veri_surumu(), None, (), ("e",), False, None)
    with gecici_kapsam(None, (), tesis=SADECE_A1):
        assert I.buyuk_anahtar("t", ("e",))[-1] == SADECE_A1
    with gecici_kapsam(None, (), tesis=BOS):
        assert I.buyuk_anahtar("t", ("e",))[-1] == BOS


def test_onbellek_kapsamlar_arasi_sizmaz(api):  # noqa: F811
    I.onbellek_temizle()
    kurulan = []

    def kur():
        kurulan.append(aktif_tesis())
        return {"t": aktif_tesis()}

    for kapsam in (SADECE_A1, SADECE_A2, None, BOS, SADECE_A1, None):
        with gecici_kapsam(None, (), tesis=kapsam):
            assert I.onbellekli("p2ba_deneme", None, kur, kopya=lambda v: v)["t"] == kapsam
    assert kurulan == [SADECE_A1, SADECE_A2, None, BOS], "aynı kapsam önbellekten, farklı kapsam kendi hesabı"


# ── /me ve kapsam dışı metni ─────────────────────────────────────────────────────────────────────────────────────────

def test_me_tesis_kisitinda_kapsam_disi_der(api):  # noqa: F811
    iz, _, _ = _kisitli(api, "me_a1", [A], tesisler=[A1])
    assert iz.get("/api/auth/me").json()["veri_yetkisi_kapsam_disi"] == ["cari"]
    assert api.get("/api/auth/me").json()["veri_yetkisi_kapsam_disi"] == []


def test_icgoru_kapsam_disi_nedeni_gercek_sebep(api):  # noqa: F811
    with gecici_kapsam(None, (), tesis=SADECE_A1):
        satir = str(I._kapsam_disi("k", "Başlık", "cari"))
    assert KAPSAM_DISI_TESIS_NEDEN["cari"] in satir and "sütun kuralı" not in satir
    with gecici_kapsam(None, (("tedarikci", ("x",)),), tesis=None):
        assert KAPSAM_DISI_NEDEN["cari"] in str(I._kapsam_disi("k", "Başlık", "cari"))
    with gecici_kapsam(None, (), tesis=None):
        assert I._kapsam_disi("k", "Başlık", "cari") is None


# ── Gelen kutusu izi ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_yetki_izi_kisit_yokken_birebir_eski():
    assert P.yetki_izi(_etkin(None)) == {"firmalar": None, "kurallar": {}}
    assert P.yetki_izi(_etkin(A1_ATANMAMIS))["tesis"] == {"ids": [A1], "atanmamis": [A]}


@pytest.mark.parametrize("uretilen, guncel, daraldi", [
    (IKISI, SADECE_A1, True), (SADECE_A1, IKISI, False), (SADECE_A1, SADECE_A1, False), (None, SADECE_A1, True),
    (SADECE_A1, None, False), (A1_ATANMAMIS, SADECE_A1, True), (SADECE_A1, BOS, True),
])
def test_gelen_kaydi_tesis_daralinca_acilmaz(uretilen, guncel, daraldi):
    assert P.yetki_daraldi(P.yetki_izi(_etkin(uretilen)), _etkin(guncel)) is daraldi


def test_izsiz_eski_kayit_kisitliya_kapali_kisitsiza_acik():
    assert P.yetki_daraldi(None, _etkin(SADECE_A1)) is True
    assert P.yetki_daraldi(None, _etkin(BOS)) is True
    assert P.yetki_daraldi(None, _etkin(firmalar=frozenset({A}))) is True
    assert P.yetki_daraldi(None, _etkin(kurallar=(("uydurma_alan", frozenset({"X"})),))) is True     # eski kayıt + sütun kuralı
    assert P.yetki_daraldi(None, _etkin(kendi=True)) is True      # eski kayıt + yalnız kendi
    assert P.yetki_daraldi(P.yetki_izi(_etkin()), _etkin(kendi=True)) is True     # "tümü" üretildi, kendine daraldı
    assert P.yetki_daraldi(P.yetki_izi(_etkin(kendi=True)), _etkin(kendi=True)) is False
    assert P.yetki_daraldi(None, _etkin()) is False
    assert P.yetki_daraldi(None, _etkin(yonetici=True)) is False


# ── Tanım ve gövde süzgeçleri ────────────────────────────────────────────────────────────────────────────────────────

def _motor_filtre(f):
    conn = get_db()
    try:
        return R._filtre(conn, {"suzgec": {"firma": None, "yil": None, "f": f}, "donem": None})
    finally:
        conn.close()


def test_rapor_motoru_gorunmeyen_tesis_firma_kuraliyla_ayni_400(api):  # noqa: F811
    with gecici_kapsam({A}, (), tesis=SADECE_A1):
        assert _motor_filtre([f"tesis:{A1}"])
        with pytest.raises(HTTPException) as baska:
            _motor_filtre([f"tesis:{A2}"])
        with pytest.raises(HTTPException) as olmayan:
            _motor_filtre([f"tesis:{YOK_KIMLIK}"])
    assert baska.value.status_code == olmayan.value.status_code == 400
    assert baska.value.detail == olmayan.value.detail
    with gecici_kapsam(None, (), tesis=None):
        assert _motor_filtre([f"tesis:{A2}"])


def test_paylasim_alan_baglami_gorunmeyen_tesiste_gitmez(api):  # noqa: F811
    with gecici_kapsam({A}, (), tesis=SADECE_A1):
        with P._alan_baglami([f"tesis:{A1}"]):
            pass
        for kimlik in (A2, YOK_KIMLIK):
            with pytest.raises(P.BosYetki):
                with P._alan_baglami([f"tesis:{kimlik}"]):
                    pass


def test_zamanlama_govdesi_gorunmeyen_tesis_403(api):  # noqa: F811
    iz, uid, _ = _kisitli(api, "zam_a1", [A], tesisler=[A1])
    _gizli_ekranlari_ac(api, uid)
    govde = {"hazir_id": HAZIR, "siklik": "gunluk", "saat": "08:00", "alicilar": [{"tur": "kullanici", "id": uid}]}
    yanit = lambda kimlik: iz.post("/api/raporlar/zamanlamalar", json={**govde, "kapsam": {"f": [f"tesis:{kimlik}"]}})
    baska, olmayan = yanit(A2), yanit(YOK_KIMLIK)
    assert baska.status_code == 403 and baska.json()["detail"] == TESIS_YETKISIZ, baska.text
    assert (olmayan.status_code, olmayan.text) == (403, baska.text)
    gorunen = yanit(A1)
    assert gorunen.status_code == 200, gorunen.text


def test_zamanlama_yeni_kural_sayisi_alici_kapsamina_sinirli(api, db_path):  # noqa: F811
    """Üretim yolu: arka plan gönderimi `yeni_kural_ozeti`ni alıcının firma ve tesis kapsamında sayar (A-02 kuralı sayılmaz)."""
    from datetime import datetime
    import sqlite3
    iz, uid, _ = _kisitli(api, "zam_kural", [A], tesisler=[A1])
    _gizli_ekranlari_ac(api, uid)
    r = iz.post("/api/raporlar/zamanlamalar", json={
        "hazir_id": HAZIR, "siklik": "gunluk", "saat": "08:00", "alicilar": [{"tur": "kullanici", "id": uid}],
        "kapsam": {"f": [f"tesis:{A1}"]}})
    assert r.status_code < 300, r.text
    c = sqlite3.connect(db_path)
    zid = c.execute("SELECT MAX(id) FROM rapor_zamanlama").fetchone()[0]
    c.execute("INSERT INTO gelen_raporlar(kullanici_id, zamanlama_id, olusma, baslik, ozet_json) "
              "VALUES (?, ?, '2000-01-01 08:00:00', 'x', '{}')", (uid, zid))
    kalemler = {u: c.execute("SELECT id FROM order_items WHERE order_id = 1 AND product_id = ?", (u,)).fetchone()[0] for u in (1, 2)}
    for urun, ad in ((1, "KURALA1"), (2, "KURALA2")):
        c.execute("INSERT INTO hesap_haric_kurallari(firma_id, duzey, hedef_id, hedef_ad, neden, aciklama) "
                  "VALUES(?, 'kalem', ?, ?, 'diger', 'uydurma aciklama')", (A, kalemler[urun], ad))
    c.commit()
    c.close()
    conn = get_db()
    try:
        z = conn.execute("SELECT * FROM rapor_zamanlama WHERE id = ?", (zid,)).fetchone()
        P.calistir_zamanlama(conn, z, datetime(2026, 3, 2, 8, 0))
        s = conn.execute("SELECT ozet_json FROM gelen_raporlar WHERE kullanici_id = ? AND zamanlama_id = ? ORDER BY id DESC LIMIT 1",
                         (uid, zid)).fetchone()[0]
    finally:
        conn.close()
    y = json.loads(s)["yeni_kural"]
    assert y["eklenen"] == 1 and y["metin"] == "Son gönderimden beri 1 kural eklendi", y
